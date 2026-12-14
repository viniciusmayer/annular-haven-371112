"""Google Cloud Firestore DocumentStore implementation (GCP Native & Emulator)."""

from __future__ import annotations

import os
from typing import Any

from backend.db.base import DocumentStore, normalize_email


class FirestoreStore(DocumentStore):
    """
    Native Google Cloud Firestore adapter with owner_email query scoping.
    Works seamlessly with:
      - Google Cloud Run / GCP Application Default Credentials (project `annular-haven-371112`)
      - Local Firebase/Firestore Emulator when `FIRESTORE_EMULATOR_HOST` is set
    """

    backend_name = "google_cloud_firestore"

    def __init__(self, project_id: str, database: str = "(default)") -> None:
        from google.cloud import firestore  # type: ignore[import-untyped]

        self.project_id = project_id
        self.database = database
        self.emulator_host = os.getenv("FIRESTORE_EMULATOR_HOST", "")
        self.client = firestore.Client(project=project_id, database=database)

    def get_doc(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        snap = self.client.collection(collection).document(doc_id).get()
        if not snap.exists:
            return None
        return snap.to_dict()

    def set_doc(self, collection: str, doc_id: str, data: dict[str, Any]) -> None:
        self.client.collection(collection).document(doc_id).set(data)

    def delete_doc(self, collection: str, doc_id: str) -> bool:
        ref = self.client.collection(collection).document(doc_id)
        snap = ref.get()
        if not snap.exists:
            return False
        ref.delete()
        return True

    def list_docs(
        self, collection: str, owner_email: str | None = None
    ) -> list[dict[str, Any]]:
        col_ref = self.client.collection(collection)
        if owner_email is not None:
            from google.cloud.firestore_v1.base_query import FieldFilter  # type: ignore[import-untyped]

            query = col_ref.where(
                filter=FieldFilter("owner_email", "==", normalize_email(owner_email))
            )
            return [doc.to_dict() for doc in query.stream()]
        return [doc.to_dict() for doc in col_ref.stream()]

    def batch_set(self, collection: str, docs: dict[str, dict[str, Any]]) -> None:
        items = list(docs.items())
        col_ref = self.client.collection(collection)
        for i in range(0, len(items), 450):
            batch = self.client.batch()
            for doc_id, payload in items[i : i + 450]:
                batch.set(col_ref.document(doc_id), payload)
            batch.commit()

    def clear_collection(
        self, collection: str, owner_email: str | None = None
    ) -> int:
        col_ref = self.client.collection(collection)
        if owner_email is not None:
            from google.cloud.firestore_v1.base_query import FieldFilter  # type: ignore[import-untyped]

            docs = list(
                col_ref.where(
                    filter=FieldFilter("owner_email", "==", normalize_email(owner_email))
                ).stream()
            )
        else:
            docs = list(col_ref.stream())
        count = len(docs)
        for i in range(0, count, 450):
            batch = self.client.batch()
            for doc in docs[i : i + 450]:
                batch.delete(doc.reference)
            batch.commit()
        return count

    def info(self) -> dict[str, Any]:
        return {
            "backend": self.backend_name,
            "mode": "emulator" if self.emulator_host else "gcp_cloud",
            "project_id": self.project_id,
            "database": self.database,
            "emulator_host": self.emulator_host or None,
            "firestore_compatible": True,
        }
