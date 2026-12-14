"""Atomic file-backed NoSQL DocumentStore mirroring Firestore collections & documents."""

from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

from backend.db.base import DocumentStore


class LocalDocumentStore(DocumentStore):
    """
    Persistent, thread-safe NoSQL document store stored as one JSON collection
    file per Firestore collection (`<data_dir>/<collection>.json`).
    Provides exact API parity with `FirestoreStore` for zero-setup local usage
    and automated testing.
    """

    backend_name = "local_nosql_firestore_compat"

    def __init__(self, data_dir: Path, *, workspace_id: str | None = None) -> None:
        self.data_dir = Path(data_dir)
        self.workspace_id = workspace_id
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._cache: dict[str, dict[str, dict[str, Any]]] = {}
        self._workspace_stores: dict[str, LocalDocumentStore] = {}

    def for_workspace(self, workspace_id: str) -> "LocalDocumentStore":
        safe = "".join(c for c in workspace_id if c.isalnum() or c in ("_", "-"))
        if not safe:
            raise ValueError("workspace_id inválido")
        with self._lock:
            existing = self._workspace_stores.get(safe)
            if existing is not None:
                return existing
            scoped = LocalDocumentStore(self.data_dir / "workspaces" / safe, workspace_id=safe)
            self._workspace_stores[safe] = scoped
            return scoped

    def _collection_path(self, collection: str) -> Path:
        safe = "".join(c for c in collection if c.isalnum() or c in ("_", "-"))
        return self.data_dir / f"{safe}.json"

    def _load_collection(self, collection: str) -> dict[str, dict[str, Any]]:
        if collection in self._cache:
            return self._cache[collection]
        path = self._collection_path(collection)
        if not path.exists():
            self._cache[collection] = {}
            return self._cache[collection]
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
        self._cache[collection] = data
        return data

    def _save_collection(self, collection: str, docs: dict[str, dict[str, Any]]) -> None:
        path = self._collection_path(collection)
        tmp_path = path.with_suffix(".json.tmp")
        with tmp_path.open("w", encoding="utf-8") as f:
            json.dump(docs, f, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(tmp_path, path)
        self._cache[collection] = docs

    def get_doc(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        with self._lock:
            col = self._load_collection(collection)
            doc = col.get(doc_id)
            return copy.deepcopy(doc) if doc is not None else None

    def set_doc(self, collection: str, doc_id: str, data: dict[str, Any]) -> None:
        with self._lock:
            col = self._load_collection(collection)
            col[doc_id] = copy.deepcopy(data)
            self._save_collection(collection, col)

    def delete_doc(self, collection: str, doc_id: str) -> bool:
        with self._lock:
            col = self._load_collection(collection)
            if doc_id not in col:
                return False
            del col[doc_id]
            self._save_collection(collection, col)
            return True

    def list_docs(self, collection: str) -> list[dict[str, Any]]:
        with self._lock:
            col = self._load_collection(collection)
            return [copy.deepcopy(doc) for doc in col.values()]

    def batch_set(self, collection: str, docs: dict[str, dict[str, Any]]) -> None:
        with self._lock:
            col = self._load_collection(collection)
            for doc_id, payload in docs.items():
                col[doc_id] = copy.deepcopy(payload)
            self._save_collection(collection, col)

    def clear_collection(self, collection: str) -> int:
        with self._lock:
            col = self._load_collection(collection)
            count = len(col)
            self._save_collection(collection, {})
            return count

    def info(self) -> dict[str, Any]:
        return {
            "backend": self.backend_name,
            "mode": "local",
            "data_dir": str(self.data_dir),
            "workspace_id": self.workspace_id,
            "firestore_compatible": True,
        }
