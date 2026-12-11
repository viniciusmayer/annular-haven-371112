"""Database factory selecting Google Cloud Firestore or LocalDocumentStore."""

from __future__ import annotations

import logging
import os

from backend.config import Settings, settings
from backend.db.base import DocumentStore
from backend.db.local_store import LocalDocumentStore

logger = logging.getLogger(__name__)


def create_document_store(cfg: Settings | None = None) -> DocumentStore:
    cfg = cfg or settings
    mode = cfg.db_backend

    if mode == "local":
        return LocalDocumentStore(cfg.local_data_dir)

    if mode == "firestore":
        from backend.db.firestore_store import FirestoreStore

        return FirestoreStore(project_id=cfg.gcp_project, database=cfg.firestore_database)

    # Auto mode: use Firestore when google-cloud-firestore is installed AND either
    # FIRESTORE_EMULATOR_HOST, GOOGLE_APPLICATION_CREDENTIALS, or Cloud Run (K_SERVICE) is present.
    has_gcp_signal = bool(
        os.getenv("FIRESTORE_EMULATOR_HOST")
        or os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        or os.getenv("K_SERVICE")
    )
    if has_gcp_signal:
        try:
            from backend.db.firestore_store import FirestoreStore

            store = FirestoreStore(
                project_id=cfg.gcp_project, database=cfg.firestore_database
            )
            logger.info("Using Google Cloud Firestore backend (%s)", cfg.gcp_project)
            return store
        except Exception as exc:
            logger.warning(
                "Firestore unavailable (%s); falling back to LocalDocumentStore.", exc
            )

    logger.info("Using LocalDocumentStore at %s", cfg.local_data_dir)
    return LocalDocumentStore(cfg.local_data_dir)
