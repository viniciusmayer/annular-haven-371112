#!/usr/bin/env python3
"""
Idempotent, non-destructive migration script: moves legacy single-tenant root
collections (`accounts`, `monthly_snapshots`, `yearly_history`, `analytics`)
into a tenant-isolated workspace (`workspaces/<workspace_id>/...`).

Usage:
    python scripts/migrate_to_multiuser.py --owner-email viniciusmayer@gmail.com
    python scripts/migrate_to_multiuser.py --owner-email viniciusmayer@gmail.com --cleanup-legacy
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import settings
from backend.db import create_document_store
from backend.db.base import DocumentStore
from backend.services.analytics_engine import (
    AnalyticsEngine,
    COL_ACCOUNTS,
    COL_ANALYTICS,
    COL_SNAPSHOTS,
    COL_YEARLY,
)
from backend.services.workspace_service import COL_WORKSPACES


DATA_COLLECTIONS = (COL_ACCOUNTS, COL_SNAPSHOTS, COL_YEARLY)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def migrate_legacy_root_to_workspace(
    root_store: DocumentStore,
    *,
    workspace_id: str = "ws_vinicius_capital",
    owner_email: str = "viniciusmayer@gmail.com",
    workspace_name: str = "Eleonor & Vinicius",
    birth_year: int | None = 1984,
    cleanup_legacy: bool = False,
) -> dict[str, Any]:
    now = _utc_now_iso()
    email = owner_email.strip().lower()

    existing_ws = root_store.get_doc(COL_WORKSPACES, workspace_id)
    ws_doc = {
        "id": workspace_id,
        "name": workspace_name,
        "owner_user_id": existing_ws.get("owner_user_id", "") if existing_ws else "",
        "owner_email": email,
        "birth_year": birth_year,
        "currency": "BRL",
        "members": {
            email: {
                "role": "owner",
                "added_at": existing_ws.get("created_at", now) if existing_ws else now,
            }
        },
        "created_at": existing_ws.get("created_at", now) if existing_ws else now,
        "updated_at": now,
    }
    root_store.set_doc(COL_WORKSPACES, workspace_id, ws_doc)

    target_store = root_store.for_workspace(workspace_id)
    copied_counts: dict[str, int] = {}
    verified_counts: dict[str, int] = {}

    for col in DATA_COLLECTIONS:
        legacy_docs = root_store.list_docs(col)
        batch: dict[str, dict[str, Any]] = {}
        for doc in legacy_docs:
            doc_id = str(doc.get("id") or doc.get("month") or doc.get("year") or "").strip()
            if doc_id:
                batch[doc_id] = doc
        if batch:
            target_store.batch_set(col, batch)
        copied_counts[col] = len(batch)
        verified_counts[col] = len(target_store.list_docs(col))

    analytics = AnalyticsEngine(target_store, birth_year=birth_year)
    run = analytics.recompute(
        trigger_event="multiuser_migration",
        triggered_by="cli:migrate_to_multiuser",
        target_ref=workspace_id,
    )
    verified_counts[COL_ANALYTICS] = len(target_store.list_docs(COL_ANALYTICS))

    cleaned: dict[str, int] = {}
    if cleanup_legacy:
        # Only delete legacy collections when target has at least as many docs
        all_ok = all(verified_counts[c] >= copied_counts[c] for c in DATA_COLLECTIONS)
        if not all_ok:
            raise RuntimeError("Falha na verificação de contagem; abortando limpeza dos dados legados.")
        for col in (*DATA_COLLECTIONS, COL_ANALYTICS):
            cleaned[col] = root_store.clear_collection(col)

    overview = target_store.get_doc(COL_ANALYTICS, "overview") or {}
    return {
        "database": root_store.info(),
        "workspace": ws_doc,
        "copied_counts": copied_counts,
        "verified_counts": verified_counts,
        "analytics_run": run,
        "overview_check": {
            "latest_month": overview.get("latest_month"),
            "current_net_worth": overview.get("current_net_worth"),
            "total_months": overview.get("total_months"),
        },
        "legacy_cleaned": cleaned if cleanup_legacy else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migra coleções legadas da raiz para workspaces/<workspace_id>/... de forma não-destrutiva."
    )
    parser.add_argument("--workspace-id", default="ws_vinicius_capital")
    parser.add_argument("--owner-email", default="viniciusmayer@gmail.com")
    parser.add_argument("--name", default="Eleonor & Vinicius")
    parser.add_argument("--birth-year", type=int, default=1984)
    parser.add_argument(
        "--cleanup-legacy",
        action="store_true",
        help="Remove coleções antigas da raiz após confirmar a cópia (use somente após validar em produção).",
    )
    args = parser.parse_args()

    root_store = create_document_store(settings)
    result = migrate_legacy_root_to_workspace(
        root_store,
        workspace_id=args.workspace_id,
        owner_email=args.owner_email,
        workspace_name=args.name,
        birth_year=args.birth_year,
        cleanup_legacy=args.cleanup_legacy,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
