"""Atomic file-backed NoSQL DocumentStore mirroring Firestore collections & documents."""

from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

from backend.db.base import DocumentStore, normalize_email


class LocalDocumentStore(DocumentStore):
    """
    Persistent, thread-safe NoSQL document store stored as one JSON collection
    file per Firestore collection (`<data_dir>/<collection>.json`).
    Provides exact API parity with `FirestoreStore` including owner_email filtering.
    """

    backend_name = "local_nosql_firestore_compat"

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._cache: dict[str, dict[str, dict[str, Any]]] = {}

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

    def list_docs(
        self, collection: str, owner_email: str | None = None
    ) -> list[dict[str, Any]]:
        with self._lock:
            col = self._load_collection(collection)
            if owner_email is None:
                return [copy.deepcopy(doc) for doc in col.values()]
            target = normalize_email(owner_email)
            return [
                copy.deepcopy(doc)
                for doc in col.values()
                if normalize_email(str(doc.get("owner_email", ""))) == target
            ]

    def batch_set(self, collection: str, docs: dict[str, dict[str, Any]]) -> None:
        with self._lock:
            col = self._load_collection(collection)
            for doc_id, payload in docs.items():
                col[doc_id] = copy.deepcopy(payload)
            self._save_collection(collection, col)

    def clear_collection(
        self, collection: str, owner_email: str | None = None
    ) -> int:
        with self._lock:
            col = self._load_collection(collection)
            if owner_email is None:
                count = len(col)
                self._save_collection(collection, {})
                return count
            target = normalize_email(owner_email)
            remaining = {
                k: v
                for k, v in col.items()
                if normalize_email(str(v.get("owner_email", ""))) != target
            }
            deleted = len(col) - len(remaining)
            self._save_collection(collection, remaining)
            return deleted

    def info(self) -> dict[str, Any]:
        return {
            "backend": self.backend_name,
            "mode": "local",
            "data_dir": str(self.data_dir),
            "firestore_compatible": True,
        }
