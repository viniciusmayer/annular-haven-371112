"""
User-scoped Portfolio CRUD Service with automatic post-write AnalyticsEngine triggers.

Every read and write is isolated to `owner_email` using both an explicit
`owner_email` field on every NoSQL document and user-scoped Firestore document IDs.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

from backend.db.base import DocumentStore, normalize_email, scoped_doc_id
from backend.models import (
    AccountCreate,
    AccountUpdate,
    MonthlySnapshotUpsert,
    SingleBalancePatch,
    YearlyRecordUpsert,
)
from backend.services.analytics_engine import (
    AnalyticsEngine,
    COL_ACCOUNTS,
    COL_ANALYTICS,
    COL_SNAPSHOTS,
    COL_YEARLY,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def slugify_account_id(institution: str, account_type: str = "") -> str:
    raw = f"{institution}__{account_type}" if account_type else institution
    normalized = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "_", normalized.lower()).strip("_")
    return slug or "conta"


def build_account_label(institution: str, account_type: str = "") -> str:
    inst = institution.strip()
    atype = account_type.strip()
    return f"{inst} — {atype}" if atype else inst


class PortfolioService:
    """Manages user-owned accounts, monthly balance snapshots, and annual records."""

    def __init__(self, store: DocumentStore, analytics: AnalyticsEngine) -> None:
        self.store = store
        self.analytics = analytics

    # ---- Accounts ----

    def list_accounts(
        self, owner_email: str, include_inactive: bool = True
    ) -> list[dict[str, Any]]:
        owner = normalize_email(owner_email)
        docs = self.store.list_docs(COL_ACCOUNTS, owner_email=owner)
        if not include_inactive:
            docs = [d for d in docs if d.get("is_active", True)]
        docs.sort(key=lambda d: (d.get("display_order", 100), d.get("label", "").lower()))
        return docs

    def get_account(self, owner_email: str, account_id: str) -> dict[str, Any] | None:
        return self.store.get_doc(COL_ACCOUNTS, scoped_doc_id(owner_email, account_id))

    def create_account(
        self, owner_email: str, payload: AccountCreate, actor: str | None = None
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        owner = normalize_email(owner_email)
        base_id = slugify_account_id(payload.institution, payload.account_type)
        account_id = base_id
        suffix = 2
        while self.store.get_doc(COL_ACCOUNTS, scoped_doc_id(owner, account_id)) is not None:
            account_id = f"{base_id}_{suffix}"
            suffix += 1

        now = _utc_now_iso()
        doc = {
            "id": account_id,
            "owner_email": owner,
            "institution": payload.institution.strip(),
            "account_type": payload.account_type.strip(),
            "label": build_account_label(payload.institution, payload.account_type),
            "category": payload.category,
            "is_active": payload.is_active,
            "is_liability": payload.is_liability or payload.category == "Passivos & Dívidas",
            "is_real_estate": payload.is_real_estate or payload.category == "Imóveis",
            "is_liquid": payload.is_liquid or payload.category in ("Caixa & Liquidez", "Benefícios"),
            "currency": payload.currency,
            "notes": payload.notes,
            "display_order": payload.display_order,
            "created_at": now,
            "updated_at": now,
        }
        self.store.set_doc(COL_ACCOUNTS, scoped_doc_id(owner, account_id), doc)
        run = self.analytics.recompute(
            owner_email=owner,
            trigger_event="account_created",
            triggered_by=actor or owner,
            target_ref=account_id,
        )
        return doc, run

    def update_account(
        self,
        owner_email: str,
        account_id: str,
        payload: AccountUpdate,
        actor: str | None = None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        owner = normalize_email(owner_email)
        doc_key = scoped_doc_id(owner, account_id)
        existing = self.store.get_doc(COL_ACCOUNTS, doc_key)
        if not existing:
            return None, None

        updates = payload.model_dump(exclude_none=True)
        existing.update(updates)
        existing["owner_email"] = owner
        existing["label"] = build_account_label(
            existing["institution"], existing.get("account_type", "")
        )
        if "category" in updates:
            if "is_real_estate" not in updates:
                existing["is_real_estate"] = existing["category"] == "Imóveis"
            if "is_liability" not in updates:
                existing["is_liability"] = existing["category"] == "Passivos & Dívidas"
            if "is_liquid" not in updates:
                existing["is_liquid"] = existing["category"] in ("Caixa & Liquidez", "Benefícios")
        existing["updated_at"] = _utc_now_iso()

        self.store.set_doc(COL_ACCOUNTS, doc_key, existing)
        run = self.analytics.recompute(
            owner_email=owner,
            trigger_event="account_updated",
            triggered_by=actor or owner,
            target_ref=account_id,
        )
        return existing, run

    def delete_account(
        self, owner_email: str, account_id: str, actor: str | None = None
    ) -> tuple[bool, dict[str, Any] | None]:
        owner = normalize_email(owner_email)
        existed = self.store.delete_doc(COL_ACCOUNTS, scoped_doc_id(owner, account_id))
        if not existed:
            return False, None
        run = self.analytics.recompute(
            owner_email=owner,
            trigger_event="account_deleted",
            triggered_by=actor or owner,
            target_ref=account_id,
        )
        return True, run

    # ---- Monthly Snapshots ----

    def list_snapshots(self, owner_email: str) -> list[dict[str, Any]]:
        owner = normalize_email(owner_email)
        docs = self.store.list_docs(COL_SNAPSHOTS, owner_email=owner)
        docs.sort(key=lambda d: d.get("month", ""), reverse=True)
        return docs

    def get_snapshot(self, owner_email: str, month: str) -> dict[str, Any] | None:
        return self.store.get_doc(COL_SNAPSHOTS, scoped_doc_id(owner_email, month))

    def get_previous_snapshot(self, owner_email: str, month: str) -> dict[str, Any] | None:
        owner = normalize_email(owner_email)
        docs = sorted(
            [
                d
                for d in self.store.list_docs(COL_SNAPSHOTS, owner_email=owner)
                if d.get("month", "") < month
            ],
            key=lambda d: d["month"],
        )
        return docs[-1] if docs else None

    def upsert_snapshot(
        self,
        owner_email: str,
        payload: MonthlySnapshotUpsert,
        actor: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        owner = normalize_email(owner_email)
        doc_key = scoped_doc_id(owner, payload.month)
        existing = self.store.get_doc(COL_SNAPSHOTS, doc_key)
        now = _utc_now_iso()
        clean_entries = {
            k: round(float(v), 2)
            for k, v in payload.entries.items()
            if v is not None
        }
        doc = {
            "id": payload.month,
            "owner_email": owner,
            "month": payload.month,
            "reference_date": payload.reference_date or f"{payload.month}-01",
            "entries": clean_entries,
            "total": round(sum(clean_entries.values()), 2),
            "notes": payload.notes,
            "source": payload.source,
            "created_at": existing["created_at"] if existing else now,
            "updated_at": now,
            "updated_by": actor or owner,
        }
        self.store.set_doc(COL_SNAPSHOTS, doc_key, doc)
        event = "snapshot_updated" if existing else "snapshot_created"
        run = self.analytics.recompute(
            owner_email=owner,
            trigger_event=event,
            triggered_by=actor or owner,
            target_ref=payload.month,
        )
        return doc, run

    def patch_single_balance(
        self,
        owner_email: str,
        month: str,
        payload: SingleBalancePatch,
        actor: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        owner = normalize_email(owner_email)
        doc_key = scoped_doc_id(owner, month)
        existing = self.store.get_doc(COL_SNAPSHOTS, doc_key)
        now = _utc_now_iso()
        entries = dict(existing.get("entries", {})) if existing else {}
        if payload.value is None:
            entries.pop(payload.account_id, None)
        else:
            entries[payload.account_id] = round(float(payload.value), 2)

        doc = {
            "id": month,
            "owner_email": owner,
            "month": month,
            "reference_date": (existing or {}).get("reference_date") or f"{month}-01",
            "entries": entries,
            "total": round(sum(entries.values()), 2),
            "notes": (existing or {}).get("notes", ""),
            "source": (existing or {}).get("source", "manual"),
            "created_at": (existing or {}).get("created_at", now),
            "updated_at": now,
            "updated_by": actor or owner,
        }
        self.store.set_doc(COL_SNAPSHOTS, doc_key, doc)
        run = self.analytics.recompute(
            owner_email=owner,
            trigger_event="balance_patched",
            triggered_by=actor or owner,
            target_ref=f"{month}:{payload.account_id}",
        )
        return doc, run

    def delete_snapshot(
        self, owner_email: str, month: str, actor: str | None = None
    ) -> tuple[bool, dict[str, Any] | None]:
        owner = normalize_email(owner_email)
        existed = self.store.delete_doc(COL_SNAPSHOTS, scoped_doc_id(owner, month))
        if not existed:
            return False, None
        run = self.analytics.recompute(
            owner_email=owner,
            trigger_event="snapshot_deleted",
            triggered_by=actor or owner,
            target_ref=month,
        )
        return True, run

    # ---- Yearly History (independent Annual Entries) ----

    def list_yearly_records(self, owner_email: str) -> list[dict[str, Any]]:
        owner = normalize_email(owner_email)
        docs = self.store.list_docs(COL_YEARLY, owner_email=owner)
        docs.sort(key=lambda d: int(d.get("year", 0)), reverse=True)
        return docs

    def get_yearly_record(self, owner_email: str, year: int) -> dict[str, Any] | None:
        return self.store.get_doc(COL_YEARLY, scoped_doc_id(owner_email, str(year)))

    def upsert_yearly_record(
        self,
        owner_email: str,
        payload: YearlyRecordUpsert,
        actor: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        owner = normalize_email(owner_email)
        doc_id = str(payload.year)
        doc_key = scoped_doc_id(owner, doc_id)
        existing = self.store.get_doc(COL_YEARLY, doc_key)
        now = _utc_now_iso()
        doc = {
            "id": doc_id,
            "owner_email": owner,
            "year": payload.year,
            "capital": round(float(payload.capital), 2),
            "assets": round(float(payload.assets), 2) if payload.assets is not None else None,
            "liabilities": round(float(payload.liabilities), 2)
            if payload.liabilities is not None
            else None,
            "adjustment": round(float(payload.adjustment), 2),
            "notes": payload.notes,
            "source": "manual",
            "created_at": existing.get("created_at", now) if existing else now,
            "updated_at": now,
            "updated_by": actor or owner,
        }
        self.store.set_doc(COL_YEARLY, doc_key, doc)
        event = "yearly_record_updated" if existing else "yearly_record_created"
        run = self.analytics.recompute(
            owner_email=owner,
            trigger_event=event,
            triggered_by=actor or owner,
            target_ref=doc_id,
        )
        return doc, run

    def delete_yearly_record(
        self, owner_email: str, year: int, actor: str | None = None
    ) -> tuple[bool, dict[str, Any] | None]:
        owner = normalize_email(owner_email)
        doc_id = str(year)
        existed = self.store.delete_doc(COL_YEARLY, scoped_doc_id(owner, doc_id))
        if not existed:
            return False, None
        run = self.analytics.recompute(
            owner_email=owner,
            trigger_event="yearly_record_deleted",
            triggered_by=actor or owner,
            target_ref=doc_id,
        )
        return True, run

    # ---- Analytics Read Helpers (Reads only owner's materialized NoSQL docs!) ----

    def get_materialized(self, owner_email: str, doc_id: str) -> dict[str, Any]:
        owner = normalize_email(owner_email)
        doc_key = scoped_doc_id(owner, doc_id)
        doc = self.store.get_doc(COL_ANALYTICS, doc_key)
        if doc is None:
            self.analytics.recompute(
                owner_email=owner,
                trigger_event="cache_miss_recompute",
                triggered_by="system",
                target_ref=doc_id,
            )
            doc = self.store.get_doc(COL_ANALYTICS, doc_key) or {}
        return doc
