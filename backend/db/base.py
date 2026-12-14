"""Abstract NoSQL DocumentStore protocol modeled directly on Google Cloud Firestore."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class DocumentStore(ABC):
    """Firestore-compatible collection/document NoSQL interface."""

    backend_name: str = "unknown"

    @abstractmethod
    def get_doc(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        """Fetch a single document by collection and document ID."""

    @abstractmethod
    def set_doc(self, collection: str, doc_id: str, data: dict[str, Any]) -> None:
        """Create or overwrite a document."""

    @abstractmethod
    def delete_doc(self, collection: str, doc_id: str) -> bool:
        """Delete a document. Returns True if it existed."""

    @abstractmethod
    def list_docs(self, collection: str) -> list[dict[str, Any]]:
        """Return all documents in a collection."""

    @abstractmethod
    def batch_set(self, collection: str, docs: dict[str, dict[str, Any]]) -> None:
        """Atomically write multiple documents into a collection."""

    @abstractmethod
    def clear_collection(self, collection: str) -> int:
        """Delete all documents in a collection. Returns count deleted."""

    @abstractmethod
    def info(self) -> dict[str, Any]:
        """Return metadata about the active NoSQL backend."""

    @abstractmethod
    def for_workspace(self, workspace_id: str) -> "DocumentStore":
        """Return a tenant-isolated DocumentStore scoped to a specific workspace."""
