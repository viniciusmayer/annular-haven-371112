"""Import (.xlsx spreadsheet) and export (JSON / CSV) endpoints (user-scoped)."""

from __future__ import annotations

import csv
import io
import json

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response

from backend.api.deps import get_analytics, get_portfolio, get_store, require_auth
from backend.db.base import DocumentStore
from backend.models import UserInfo
from backend.services.analytics_engine import (
    AnalyticsEngine,
    COL_ACCOUNTS,
    COL_SNAPSHOTS,
    COL_YEARLY,
)
from backend.services.portfolio_service import PortfolioService
from backend.services.spreadsheet_importer import import_xlsx_bytes


router = APIRouter(prefix="/api/data", tags=["import-export"])


@router.post("/import/xlsx")
async def upload_and_import_xlsx(
    file: UploadFile = File(...),
    replace_existing: bool = Query(False),
    user: UserInfo = Depends(require_auth),
    store: DocumentStore = Depends(get_store),
    analytics: AnalyticsEngine = Depends(get_analytics),
):
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Envie um arquivo .xlsx válido.")
    raw = await file.read()
    if len(raw) < 100:
        raise HTTPException(status_code=400, detail="Arquivo .xlsx vazio ou corrompido.")
    try:
        summary = import_xlsx_bytes(
            file_bytes=raw,
            store=store,
            analytics=analytics,
            owner_email=user.email,
            actor=user.email,
            replace_existing=replace_existing,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail=f"Erro ao processar planilha .xlsx: {exc}"
        ) from exc
    return {"ok": True, "summary": summary}


@router.get("/export/json")
def export_full_json(
    user: UserInfo = Depends(require_auth),
    store: DocumentStore = Depends(get_store),
):
    payload = {
        "owner_email": user.email,
        "accounts": store.list_docs(COL_ACCOUNTS, owner_email=user.email),
        "monthly_snapshots": sorted(
            store.list_docs(COL_SNAPSHOTS, owner_email=user.email),
            key=lambda x: x.get("month", ""),
        ),
        "yearly_history": sorted(
            store.list_docs(COL_YEARLY, owner_email=user.email),
            key=lambda x: int(x.get("year", 0)),
        ),
    }
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="capital-backup.json"'},
    )


@router.get("/export/csv")
def export_monthly_matrix_csv(
    user: UserInfo = Depends(require_auth),
    portfolio: PortfolioService = Depends(get_portfolio),
):
    accounts = portfolio.list_accounts(owner_email=user.email, include_inactive=True)
    snapshots = sorted(portfolio.list_snapshots(owner_email=user.email), key=lambda x: x["month"])
    buf = io.StringIO()
    writer = csv.writer(buf)
    header = ["Instituição", "Tipo", "Categoria"] + [s["month"] for s in snapshots]
    writer.writerow(header)

    writer.writerow(
        ["TOTAL", "", "Patrimônio Líquido"] + [f"{s.get('total', 0):.2f}" for s in snapshots]
    )
    for acct in accounts:
        row = [acct["institution"], acct.get("account_type", ""), acct.get("category", "")]
        for s in snapshots:
            val = (s.get("entries") or {}).get(acct["id"])
            row.append("" if val is None else f"{val:.2f}")
        writer.writerow(row)

    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="capital-mensal.csv"'},
    )
