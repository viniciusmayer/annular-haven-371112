"""Google Cloud Firestore DocumentStore implementation (GCP Native & Emulator)."""

from __future__ import annotations

import os
from typing import Any

from backend.db.base import DocumentStore


class FirestoreStore(DocumentStore):
    """
    Native Google Cloud Firestore adapter.
    Works seamlessly with:
      - Google Cloud Run / GCP Application Default Credentials (project `annular-haven-371112`)
      - Local Firebase/Firestore Emulator when `FIRESTORE_EMULATOR_HOST` is set
    """

    backend_name = "google_cloud_firestore"

    def __init__(
        self,
        project_id: str,
        database: str = "(default)",
        *,
        client: Any = None,
        workspace_id: str | None = None,
    ) -> None:
        self.project_id = project_id
        self.database = database
        self.workspace_id = workspace_id
        self.emulator_host = os.getenv("FIRESTORE_EMULATOR_HOST", "")
        if client is not None:
            self.client = client
        else:
            from google.cloud import firestore  # type: ignore[import-untyped]

            self.client = firestore.Client(project=project_id, database=database)

    def _col(self, collection: str):
        if self.workspace_id:
            return (
                self.client.collection("workspaces")
                .document(self.workspace_id)
                .collection(collection)
            )
        return self.client.collection(collection)

    def for_workspace(self, workspace_id: str) -> "FirestoreStore":
        safe = "".join(c for c in workspace_id if c.isalnum() or c in ("_", "-"))
        if not safe:
            raise ValueError("workspace_id inválido")
        return FirestoreStore(
            project_id=self.project_id,
            database=self.database,
            client=self.client,
            workspace_id=safe,
        )

    def get_doc(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        snap = self._col(collection).document(doc_id).get()
        if not snap.exists:
            return None
        return snap.to_dict()

    def set_doc(self, collection: str, doc_id: str, data: dict[str, Any]) -> None:
        self._col(collection).document(doc_id).set(data)

    def delete_doc(self, collection: str, doc_id: str) -> bool:
        ref = self._col(collection).document(doc_id)
        snap = ref.get()
        if not snap.exists:
            return False
        ref.delete()
        return True

    def list_docs(self, collection: str) -> list[dict[str, Any]]:
        return [doc.to_dict() for doc in self._col(collection).stream()]

    def batch_set(self, collection: str, docs: dict[str, dict[str, Any]]) -> None:
        # Firestore batch limit is 500 writes per batch
        items = list(docs.items())
        col_ref = self._col(collection)
        for i in range(0, len(items), 450):
            batch = self.client.batch()
            for doc_id, payload in items[i : i + 450]:
                batch.set(col_ref.document(doc_id), payload)
            batch.commit()

    def clear_collection(self, collection: str) -> int:
        col_ref = self._col(collection)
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
            "workspace_id": self.workspace_id,
            "emulator_host": self.emulator_host or None,
            "firestore_compatible": True,
        }
