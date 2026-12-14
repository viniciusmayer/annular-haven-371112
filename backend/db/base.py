"""Abstract NoSQL DocumentStore protocol modeled directly on Google Cloud Firestore."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Any


def normalize_email(email: str) -> str:
    return email.strip().lower()


def scoped_doc_id(owner_email: str, entity_id: str) -> str:
    """Build a collision-free Firestore document ID scoped to a specific user."""
    owner_key = re.sub(r"[^a-z0-9]+", "_", normalize_email(owner_email)).strip("_")
    return f"{owner_key}__{entity_id}"


class DocumentStore(ABC):
    """Firestore-compatible collection/document NoSQL interface with owner filtering."""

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
    def list_docs(
        self, collection: str, owner_email: str | None = None
    ) -> list[dict[str, Any]]:
        """Return documents in a collection, optionally filtered by owner_email."""

    @abstractmethod
    def batch_set(self, collection: str, docs: dict[str, dict[str, Any]]) -> None:
        """Atomically write multiple documents into a collection."""

    @abstractmethod
    def clear_collection(
        self, collection: str, owner_email: str | None = None
    ) -> int:
        """Delete documents in a collection (all or only for owner_email). Returns count deleted."""

    @abstractmethod
    def info(self) -> dict[str, Any]:
        """Return metadata about the active NoSQL backend."""
