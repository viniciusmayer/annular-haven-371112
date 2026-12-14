#!/usr/bin/env python3
"""
CLI seed script to load EleonorVinicius-Capital.xlsx into the configured
NoSQL DocumentStore (Google Cloud Firestore or LocalDocumentStore), associate
all imported records with `owner_email` (default: viniciusmayer@gmail.com),
and execute the post-write AnalyticsEngine.

Usage:
    python3 scripts/seed_from_xlsx.py /path/to/EleonorVinicius-Capital.xlsx \
        [--owner viniciusmayer@gmail.com] [--replace]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import settings
from backend.db import create_document_store
from backend.services.analytics_engine import AnalyticsEngine
from backend.services.spreadsheet_importer import import_xlsx_file


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Importa dados históricos da planilha EleonorVinicius-Capital.xlsx vinculando ao usuário dono."
    )
    parser.add_argument("xlsx_path", help="Caminho para o arquivo .xlsx exportado do Google Sheets")
    parser.add_argument(
        "--owner",
        default="viniciusmayer@gmail.com",
        help="E-mail do usuário dono dos dados importados (padrão: viniciusmayer@gmail.com)",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Substitui dados existentes deste usuário antes de importar",
    )
    args = parser.parse_args()

    xlsx_file = Path(args.xlsx_path)
    if not xlsx_file.is_file():
        print(f"Erro: arquivo não encontrado: {xlsx_file}", file=sys.stderr)
        return 1

    store = create_document_store(settings)
    analytics = AnalyticsEngine(store, birth_year=settings.birth_year)
    summary = import_xlsx_file(
        xlsx_path=xlsx_file,
        store=store,
        analytics=analytics,
        owner_email=args.owner,
        actor=f"cli:seed_from_xlsx({args.owner})",
        replace_existing=args.replace,
    )
    print(json.dumps({"database": store.info(), "import_summary": summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
