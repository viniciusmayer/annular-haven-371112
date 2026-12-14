#!/usr/bin/env python3
"""
CLI seed script to load EleonorVinicius-Capital.xlsx into the configured
NoSQL DocumentStore (Google Cloud Firestore or LocalDocumentStore) and execute
the post-write AnalyticsEngine.

Usage:
    python3 scripts/seed_from_xlsx.py /path/to/EleonorVinicius-Capital.xlsx [--replace]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from datetime import datetime, timezone

from backend.config import settings
from backend.db import create_document_store
from backend.services.analytics_engine import AnalyticsEngine
from backend.services.spreadsheet_importer import import_xlsx_file
from backend.services.workspace_service import COL_WORKSPACES


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Importa dados históricos da planilha .xlsx para um workspace no banco NoSQL."
    )
    parser.add_argument("xlsx_path", help="Caminho para o arquivo .xlsx exportado do Google Sheets")
    parser.add_argument("--workspace-id", default="ws_vinicius_capital", help="ID do workspace destino")
    parser.add_argument("--owner-email", default="viniciusmayer@gmail.com", help="E-mail do dono do workspace")
    parser.add_argument("--name", default="Eleonor & Vinicius", help="Nome exibido do portfólio")
    parser.add_argument("--birth-year", type=int, default=1984, help="Ano de nascimento (opcional)")
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Substitui coleções existentes no workspace antes de importar",
    )
    args = parser.parse_args()

    xlsx_file = Path(args.xlsx_path)
    if not xlsx_file.is_file():
        print(f"Erro: arquivo não encontrado: {xlsx_file}", file=sys.stderr)
        return 1

    root_store = create_document_store(settings)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    email = args.owner_email.strip().lower()
    existing_ws = root_store.get_doc(COL_WORKSPACES, args.workspace_id)
    ws_doc = {
        "id": args.workspace_id,
        "name": args.name,
        "owner_user_id": existing_ws.get("owner_user_id", "") if existing_ws else "",
        "owner_email": email,
        "birth_year": args.birth_year,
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
    root_store.set_doc(COL_WORKSPACES, args.workspace_id, ws_doc)

    scoped_store = root_store.for_workspace(args.workspace_id)
    analytics = AnalyticsEngine(scoped_store, birth_year=args.birth_year)
    summary = import_xlsx_file(
        xlsx_path=xlsx_file,
        store=scoped_store,
        analytics=analytics,
        actor="cli:seed_from_xlsx",
        replace_existing=args.replace,
    )
    print(
        json.dumps(
            {"database": scoped_store.info(), "workspace": ws_doc, "import_summary": summary},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
