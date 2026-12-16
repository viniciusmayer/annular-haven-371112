"""
Pure-Python XLSX ETL Loader for EleonorVinicius-Capital.xlsx.

Parses:
  - `capital-yearly`       (2010–2025 historical annual net worth + adjustments)
  - `capital-monthly-2020` (Apr–Dec 2020 monthly account balances)
  - `capital-monthly-2021` (Jan–Dec 2021 monthly account balances)
  - `capital-monthly`      (Jan 2022–Dec 2026 monthly account balances matrix)

Zero external dependencies (uses Python stdlib zipfile + xml.etree.ElementTree),
normalizes institution typos and account continuity across years, persists into
the NoSQL DocumentStore, and triggers `AnalyticsEngine.recompute(...)`.
"""

from __future__ import annotations

import datetime
import io
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from backend.db.base import DocumentStore
from backend.services.analytics_engine import (
    AnalyticsEngine,
    COL_ACCOUNTS,
    COL_SNAPSHOTS,
    COL_YEARLY,
)
from backend.services.portfolio_service import build_account_label, slugify_account_id


XML_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

# Security limits against Zip Bombs / XML DoS / Firestore write amplification
MAX_ZIP_ENTRIES = 50
MAX_XML_MEMBER_BYTES = 10 * 1024 * 1024  # 10 MB uncompressed per XML member
MAX_TOTAL_UNCOMPRESSED_BYTES = 20 * 1024 * 1024  # 20 MB total uncompressed
MAX_IMPORT_ACCOUNTS = 300
MAX_IMPORT_MONTHS = 600
MAX_IMPORT_YEARLY = 150


def _read_zip_member_limited(
    zf: zipfile.ZipFile,
    name: str,
    remaining_budget: int,
) -> bytes:
    """Safely read a single ZIP entry enforcing strict per-file and total byte caps."""
    max_allowed = min(MAX_XML_MEMBER_BYTES, remaining_budget)
    if max_allowed <= 0:
        raise ValueError("Arquivo .xlsx excede o limite máximo de tamanho descomprimido.")
    chunks: list[bytes] = []
    total = 0
    with zf.open(name, "r") as stream:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_allowed:
                raise ValueError(
                    "Arquivo .xlsx excede o limite de segurança de descompressão."
                )
            chunks.append(chunk)
    raw = b"".join(chunks)
    head_upper = raw[:4096].upper()
    if b"<!DOCTYPE" in head_upper or b"<!ENTITY" in head_upper:
        raise ValueError("Arquivo .xlsx contém declarações XML não permitidas.")
    return raw


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _col_to_index(col: str) -> int:
    n = 0
    for ch in col:
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n


def _parse_excel_date(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s == "%":
        return None
    # Handle Portuguese month/year text like "Out/2023"
    pt_months = {
        "jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6,
        "jul": 7, "ago": 8, "set": 9, "out": 10, "nov": 11, "dez": 12,
    }
    m = re.fullmatch(r"([a-zA-Z]{3})/(\d{4})", s)
    if m:
        mon = pt_months.get(m.group(1).lower())
        if mon:
            return f"{int(m.group(2)):04d}-{mon:02d}-01"
    # ISO date string
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    # Excel serial date number
    try:
        num = float(s)
        if 35000 <= num <= 60000:
            d = datetime.date(1899, 12, 30) + datetime.timedelta(days=int(num))
            return d.isoformat()
    except ValueError:
        pass
    return None


def _normalize_ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower().strip()


def _canonicalize_account(
    raw_inst: str | None,
    raw_tipo: str | None,
    raw_spec: str | None = None,
) -> tuple[str, str, str, dict[str, Any]]:
    """
    Map raw spreadsheet (instituição, tipo, especificação) into a clean canonical
    (account_id, institution, account_type, classification_metadata).
    """
    inst_raw = (raw_inst or "").strip()
    tipo_raw = (raw_tipo or "").strip()
    spec_raw = (raw_spec or "").strip()

    inst_l = _normalize_ascii(inst_raw)
    tipo_l = _normalize_ascii(tipo_raw)
    spec_l = _normalize_ascii(spec_raw)

    # Fix typos and unify institution names across 2020–2026
    inst_map = {
        "itau": "Itaú",
        "btg": "BTG Pactual",
        "btg pactual": "BTG Pactual",
        "nu bank": "Nubank",
        "nu back": "Nubank",
        "nubank": "Nubank",
        "fgts": "FGTS",
        "casa": "Casa",
        "terreno": "Terreno",
        "ticket": "Ticket",
        "paula": "Paula",
        "mercado pago": "Mercado Pago",
        "egali": "Egali",
        "piani": "Piani",
        "cwi": "CWI",
        "magnetis": "Magnetis",
        "bitcointrade": "BitcoinTrade",
        "mercado bitcoin": "Mercado Bitcoin",
        "financimento": "Itaú",  # Dec 2021 financimento/imobiliario continues as Itau/Financiamento in Jan 2022
        "financiamento": "Itaú",
    }
    inst = inst_map.get(inst_l, inst_raw.title() if inst_raw else "Outros")

    # Unify account_type across historical sheets (2020/2021 -> 2022+)
    if inst_l in ("financimento", "financiamento") and "imobiliario" in tipo_l:
        atype = "Financiamento"
    elif inst == "BTG Pactual" and tipo_l == "acoes" and spec_l == "fii":
        atype = "FII"
    elif inst == "BTG Pactual" and tipo_l == "acoes":
        atype = "Ações"
    elif inst == "Itaú" and tipo_l == "previdencia":
        atype = "Previdência"
    elif inst == "Itaú" and tipo_l == "lca":
        atype = "LCA"
    elif inst == "Nubank" and tipo_l == "cc":
        atype = "CC"
    else:
        tipo_pretty = {
            "cc": "CC",
            "ci": "Conta Investimento",
            "cartao": "Cartão",
            "caixinhas": "Caixinhas",
            "cofrinho": "Cofrinho",
            "acoes": "Ações",
            "fii": "FII",
            "tesouro": "Tesouro",
            "previdencia": "Previdência",
            "cripto": "Cripto",
            "bitcoin": "Bitcoin",
            "ethereum": "Ethereum",
            "chainlink": "Chainlink",
            "dolares": "Dólares",
            "pesos ch": "Pesos CH",
            "pesos ar": "Pesos AR",
            "financiamento": "Financiamento",
            "emprestimo": "Empréstimo",
            "intercambio": "Intercâmbio",
            "reembolso": "Reembolso",
            "coe": "COE",
            "fi": "FI",
            "fundo": "Fundo",
            "cdb": "CDB",
            "lca": "LCA",
            "rdb": "RDB",
            "brd": "BDR",
            "robo": "Robô",
            "bandoneon": "Bandoneon",
        }
        atype = tipo_pretty.get(tipo_l, tipo_raw)

    # Category & flags classification
    key_l = f"{_normalize_ascii(inst)} {_normalize_ascii(atype)}"
    is_real_estate = inst in ("Casa", "Terreno") and _normalize_ascii(atype) == ""
    is_liability = any(
        w in key_l for w in ("cartao", "financiamento", "emprestimo", "egali", "bandoneon")
    )
    is_liquid = False

    if is_real_estate:
        category = "Imóveis"
    elif is_liability:
        category = "Passivos & Dívidas"
    elif "previdencia" in key_l or inst == "FGTS":
        category = "Previdência"
    elif any(w in key_l for w in ("acoes", "fii", "bdr", "brd")):
        category = "Renda Variável"
    elif any(w in key_l for w in ("tesouro", "lca", "cdb", "rdb", "coe", "fundo", "fi", "robo", "conta investimento")):
        category = "Renda Fixa & Tesouro"
    elif any(w in key_l for w in ("cripto", "bitcoin", "ethereum", "chainlink", "dolares", "pesos")):
        category = "Cripto & Moedas"
    elif inst == "Ticket":
        category = "Benefícios"
        is_liquid = True
    elif any(w in key_l for w in ("cc", "caixinhas", "cofrinho")):
        category = "Caixa & Liquidez"
        is_liquid = True
    else:
        category = "Outros"

    acct_id = slugify_account_id(inst, atype)
    return (
        acct_id,
        inst,
        atype,
        {
            "category": category,
            "is_liability": is_liability,
            "is_real_estate": is_real_estate,
            "is_liquid": is_liquid,
        },
    )


def _read_xlsx_sheets(file_bytes: bytes) -> dict[str, dict[int, dict[str, str]]]:
    """Parse an .xlsx archive into {sheet_name: {row_num: {col_letter: value_str}}}."""
    with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError("Arquivo .xlsx contém entradas ZIP em excesso.")
        names = {info.filename for info in infos}
        remaining = MAX_TOTAL_UNCOMPRESSED_BYTES

        def read_xml(member_name: str) -> ET.Element:
            nonlocal remaining
            raw = _read_zip_member_limited(zf, member_name, remaining)
            remaining -= len(raw)
            return ET.fromstring(raw)

        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = read_xml("xl/sharedStrings.xml")
            for si in ss_root.findall("m:si", XML_NS):
                text = "".join(
                    t.text or ""
                    for t in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")
                )
                shared_strings.append(text)

        if "xl/workbook.xml" not in names or "xl/_rels/workbook.xml.rels" not in names:
            raise ValueError("Estrutura interna do arquivo .xlsx inválida.")

        wb_root = read_xml("xl/workbook.xml")
        rels_root = read_xml("xl/_rels/workbook.xml.rels")
        rel_map = {el.attrib["Id"]: el.attrib["Target"] for el in rels_root if "Id" in el.attrib and "Target" in el.attrib}

        sheets: dict[str, dict[int, dict[str, str]]] = {}
        for sh in wb_root.findall(".//m:sheet", XML_NS):
            name = sh.attrib["name"]
            rid = sh.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
            target = rel_map.get(rid, "")
            if not target:
                continue
            if not target.startswith("xl/"):
                target = "xl/" + target.lstrip("/")
            if target not in names:
                continue

            ws_root = read_xml(target)
            rows: dict[int, dict[str, str]] = {}
            for row_el in ws_root.findall(".//m:sheetData/m:row", XML_NS):
                rnum = int(row_el.attrib["r"])
                cells: dict[str, str] = {}
                for c_el in row_el.findall("m:c", XML_NS):
                    ref = c_el.attrib.get("r", "")
                    m_col = re.match(r"([A-Z]+)", ref)
                    if not m_col:
                        continue
                    col = m_col.group(1)
                    ctype = c_el.attrib.get("t")
                    v_el = c_el.find("m:v", XML_NS)
                    is_el = c_el.find("m:is", XML_NS)
                    val: str | None = None
                    if ctype == "s" and v_el is not None and v_el.text is not None:
                        idx = int(v_el.text)
                        if 0 <= idx < len(shared_strings):
                            val = shared_strings[idx]
                    elif ctype == "inlineStr" and is_el is not None:
                        val = "".join(
                            t.text or ""
                            for t in is_el.iter(
                                "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"
                            )
                        )
                    elif v_el is not None and v_el.text is not None:
                        val = v_el.text
                    if val is not None:
                        cells[col] = val
                if cells:
                    rows[rnum] = cells
            sheets[name] = rows
    return sheets


def import_xlsx_bytes(
    file_bytes: bytes,
    store: DocumentStore,
    analytics: AnalyticsEngine,
    actor: str = "etl_importer",
    replace_existing: bool = False,
) -> dict[str, Any]:
    """
    Parse EleonorVinicius-Capital.xlsx and load:
      - `accounts`
      - `monthly_snapshots` (2020–2026+)
      - `yearly_history` (2010–2025)
    Then immediately triggers `analytics.recompute(...)`.
    """
    sheets = _read_xlsx_sheets(file_bytes)
    now = _utc_now_iso()

    accounts: dict[str, dict[str, Any]] = {}
    snapshots: dict[str, dict[str, Any]] = {}
    yearly_records: dict[str, dict[str, Any]] = {}
    order_counter = 1

    def register_account(
        raw_inst: str | None,
        raw_tipo: str | None,
        raw_spec: str | None = None,
        preferred_order: int | None = None,
    ) -> str:
        nonlocal order_counter
        acct_id, inst, atype, meta = _canonicalize_account(raw_inst, raw_tipo, raw_spec)
        if acct_id not in accounts:
            accounts[acct_id] = {
                "id": acct_id,
                "institution": inst,
                "account_type": atype,
                "label": build_account_label(inst, atype),
                "category": meta["category"],
                "is_active": False,  # Determined after loading all months
                "is_liability": meta["is_liability"],
                "is_real_estate": meta["is_real_estate"],
                "is_liquid": meta["is_liquid"],
                "currency": "BRL",
                "notes": "",
                "display_order": preferred_order if preferred_order is not None else (50 + order_counter),
                "created_at": now,
                "updated_at": now,
            }
            order_counter += 1
        elif preferred_order is not None:
            accounts[acct_id]["display_order"] = min(
                accounts[acct_id]["display_order"], preferred_order
            )
        return acct_id

    # 1. Load capital-monthly (2022–2026+) FIRST so its row order becomes display_order
    cm_rows = sheets.get("capital-monthly", {})
    if cm_rows:
        header_row = cm_rows.get(3, {})
        all_cols = sorted(
            {col for r in cm_rows.values() for col in r.keys()} - {"A", "B"},
            key=_col_to_index,
        )

        # Build ordered list of data columns with inferred dates when a header is missing (e.g. col BP = 2025-05)
        month_cols: list[tuple[str, str, str]] = []
        raw_candidates: list[tuple[str, str | None]] = []
        for col in all_cols:
            hdr = header_row.get(col)
            if hdr == "%":
                continue
            dt = _parse_excel_date(hdr)
            has_numeric = False
            for rnum in range(4, max(cm_rows.keys()) + 1):
                if rnum not in cm_rows or col not in cm_rows[rnum]:
                    continue
                if "A" not in cm_rows[rnum] and "B" not in cm_rows[rnum]:
                    continue
                try:
                    float(cm_rows[rnum][col])
                    has_numeric = True
                    break
                except ValueError:
                    pass
            if dt or has_numeric:
                raw_candidates.append((col, dt))

        # Infer missing dates between neighbors (e.g. BP between 2025-04-01 and 2025-06-01 -> 2025-05-01)
        for i, (col, dt) in enumerate(raw_candidates):
            if dt is None and i > 0 and raw_candidates[i - 1][1]:
                prev_d = datetime.date.fromisoformat(raw_candidates[i - 1][1])
                ny = prev_d.year + (1 if prev_d.month == 12 else 0)
                nm = 1 if prev_d.month == 12 else prev_d.month + 1
                dt = f"{ny:04d}-{nm:02d}-01"
            if dt:
                month_cols.append((col, dt[:7], dt))

        # Parse each account row (rows 4+)
        row_acct_ids: dict[int, str] = {}
        for rnum in sorted(cm_rows.keys()):
            if rnum < 4:
                continue
            row = cm_rows[rnum]
            raw_a = row.get("A")
            raw_b = row.get("B")
            if not raw_a and not raw_b:
                continue
            acct_id = register_account(raw_a, raw_b, preferred_order=rnum - 3)
            row_acct_ids[rnum] = acct_id

        for col, ym, ref_date in month_cols:
            entries: dict[str, float] = {}
            for rnum, acct_id in row_acct_ids.items():
                raw_v = cm_rows[rnum].get(col)
                if raw_v is None:
                    continue
                try:
                    val = round(float(raw_v), 2)
                except ValueError:
                    continue
                entries[acct_id] = round(entries.get(acct_id, 0.0) + val, 2)
            if entries:
                snapshots[ym] = {
                    "id": ym,
                    "month": ym,
                    "reference_date": ref_date,
                    "entries": entries,
                    "total": round(sum(entries.values()), 2),
                    "notes": "",
                    "source": "xlsx:capital-monthly",
                    "created_at": now,
                    "updated_at": now,
                    "updated_by": actor,
                }

    # 2. Load capital-monthly-2020 and capital-monthly-2021 (long table format)
    for sheet_name in ("capital-monthly-2020", "capital-monthly-2021"):
        rows = sheets.get(sheet_name, {})
        if not rows:
            continue
        monthly_buckets: dict[str, tuple[str, dict[str, float]]] = {}
        for rnum in sorted(rows.keys()):
            if rnum == 1:
                continue
            row = rows[rnum]
            dt = _parse_excel_date(row.get("D"))
            raw_val = row.get("E")
            if not dt or raw_val is None:
                continue
            try:
                val = round(float(raw_val), 2)
            except ValueError:
                continue
            acct_id = register_account(row.get("A"), row.get("B"), row.get("C"))
            ym = dt[:7]
            if ym not in monthly_buckets:
                monthly_buckets[ym] = (dt, {})
            ref_d, entries = monthly_buckets[ym]
            entries[acct_id] = round(entries.get(acct_id, 0.0) + val, 2)

        for ym, (ref_d, entries) in monthly_buckets.items():
            # Don't overwrite if capital-monthly already populated this month
            if ym not in snapshots and entries:
                snapshots[ym] = {
                    "id": ym,
                    "month": ym,
                    "reference_date": ref_d,
                    "entries": entries,
                    "total": round(sum(entries.values()), 2),
                    "notes": "",
                    "source": f"xlsx:{sheet_name}",
                    "created_at": now,
                    "updated_at": now,
                    "updated_by": actor,
                }

    # 3. Mark accounts as active if they appeared in the latest 2 snapshots (or have non-zero balance in latest 3)
    sorted_months = sorted(snapshots.keys())
    recent_2 = sorted_months[-2:] if sorted_months else []
    recent_3 = sorted_months[-3:] if sorted_months else []
    for acct_id, acct in accounts.items():
        in_latest_2 = any(acct_id in snapshots[m]["entries"] for m in recent_2)
        non_zero_recent = any(abs(snapshots[m]["entries"].get(acct_id, 0.0)) > 1e-6 for m in recent_3)
        acct["is_active"] = bool(in_latest_2 or non_zero_recent)

    # 4. Load capital-yearly (2010–2025)
    cy_rows = sheets.get("capital-yearly", {})
    for rnum in sorted(cy_rows.keys()):
        if rnum == 1:
            continue
        row = cy_rows[rnum]
        raw_year = row.get("B")
        raw_cap = row.get("C")
        if raw_year is None or raw_cap is None:
            continue
        try:
            year = int(round(float(raw_year)))
            capital = round(float(raw_cap), 2)
        except ValueError:
            continue
        assets_val = None
        liab_val = None
        try:
            if "J" in row:
                assets_val = round(float(row["J"]), 2)
            if "K" in row:
                liab_val = round(float(row["K"]), 2)
        except ValueError:
            pass
        # Preserve the 2021 spreadsheet adjustment (-200000 in diff formula)
        adjustment = 200000.0 if year == 2021 else 0.0
        notes = "Ajuste de R$ 200.000 na incorporação imobiliária (conforme planilha original)" if year == 2021 else ""
        yearly_records[str(year)] = {
            "id": str(year),
            "year": year,
            "capital": capital,
            "spreadsheet_capital": capital,
            "assets": assets_val,
            "liabilities": liab_val,
            "adjustment": adjustment,
            "notes": notes,
            "source": "xlsx:capital-yearly",
            "updated_at": now,
        }

    # Enforce business caps before writing to NoSQL
    if len(accounts) > MAX_IMPORT_ACCOUNTS:
        raise ValueError(f"Planilha excede o limite de {MAX_IMPORT_ACCOUNTS} contas.")
    if len(snapshots) > MAX_IMPORT_MONTHS:
        raise ValueError(f"Planilha excede o limite de {MAX_IMPORT_MONTHS} meses.")
    if len(yearly_records) > MAX_IMPORT_YEARLY:
        raise ValueError(f"Planilha excede o limite de {MAX_IMPORT_YEARLY} registros anuais.")

    # Persist to NoSQL DocumentStore
    if replace_existing:
        store.clear_collection(COL_ACCOUNTS)
        store.clear_collection(COL_SNAPSHOTS)
        store.clear_collection(COL_YEARLY)

    store.batch_set(COL_ACCOUNTS, accounts)
    store.batch_set(COL_SNAPSHOTS, snapshots)
    store.batch_set(COL_YEARLY, yearly_records)

    # Trigger post-write analytics routine!
    run_record = analytics.recompute(
        trigger_event="spreadsheet_imported",
        triggered_by=actor,
        target_ref=f"{len(snapshots)}_months",
    )

    return {
        "accounts_imported": len(accounts),
        "active_accounts": sum(1 for a in accounts.values() if a["is_active"]),
        "months_imported": len(snapshots),
        "first_month": sorted_months[0] if sorted_months else None,
        "latest_month": sorted_months[-1] if sorted_months else None,
        "yearly_records_imported": len(yearly_records),
        "analytics_run": run_record,
    }


def import_xlsx_file(
    xlsx_path: str | Path,
    store: DocumentStore,
    analytics: AnalyticsEngine,
    actor: str = "cli_seed",
    replace_existing: bool = True,
) -> dict[str, Any]:
    data = Path(xlsx_path).read_bytes()
    return import_xlsx_bytes(
        file_bytes=data,
        store=store,
        analytics=analytics,
        actor=actor,
        replace_existing=replace_existing,
    )
