"""User management and automatic first-login provisioning service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.config import Settings, settings
from backend.db.base import DocumentStore, normalize_email
from backend.models import UserInfo


COL_USERS = "users"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class UserService:
    """Manages persisted application users in the NoSQL `users` collection."""

    def __init__(self, store: DocumentStore, cfg: Settings | None = None) -> None:
        self.store = store
        self.cfg = cfg or settings

    def get_user(self, email: str) -> dict[str, Any] | None:
        return self.store.get_doc(COL_USERS, normalize_email(email))

    def list_users(self) -> list[dict[str, Any]]:
        docs = self.store.list_docs(COL_USERS)
        docs.sort(key=lambda d: d.get("email", ""))
        return docs

    def get_or_create_user(
        self,
        email: str,
        name: str = "",
        picture: str = "",
        auth_provider: str = "google",
        birth_year: int | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """
        Look up user by normalized email.
        - If the user does NOT exist yet in `users`, create automatically and return (doc, True).
        - If the user already exists, update `last_login_at` (and profile photo/name if supplied)
          and return (doc, False).
        """
        norm_email = normalize_email(email)
        now = _utc_now_iso()
        existing = self.store.get_doc(COL_USERS, norm_email)

        if existing is None:
            display_name = name.strip() or norm_email.split("@")[0]
            doc = {
                "id": norm_email,
                "email": norm_email,
                "name": display_name,
                "picture": picture or "",
                "auth_provider": "google" if auth_provider == "google" else "dev",
                "birth_year": birth_year if birth_year is not None else self.cfg.birth_year,
                "currency": self.cfg.currency,
                "is_active": True,
                "created_at": now,
                "updated_at": now,
                "last_login_at": now,
            }
            self.store.set_doc(COL_USERS, norm_email, doc)
            return doc, True

        # Existing user: preserve existing settings and refresh last login metadata
        if name.strip():
            existing["name"] = name.strip()
        if picture:
            existing["picture"] = picture
        existing["auth_provider"] = "google" if auth_provider == "google" else existing.get("auth_provider", "dev")
        existing["last_login_at"] = now
        existing["updated_at"] = now
        self.store.set_doc(COL_USERS, norm_email, existing)
        return existing, False

    def to_user_info(self, doc: dict[str, Any], is_new_user: bool = False) -> UserInfo:
        return UserInfo(
            id=str(doc.get("id") or doc["email"]),
            email=str(doc["email"]),
            name=str(doc.get("name") or doc["email"]),
            picture=str(doc.get("picture") or ""),
            auth_provider="google" if doc.get("auth_provider") == "google" else "dev",
            birth_year=int(doc.get("birth_year", self.cfg.birth_year)),
            is_new_user=is_new_user,
        )
