"""User & Personal Workspace provisioning and settings service (Multi-Tenant)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from backend.db.base import DocumentStore
from backend.models import UserInfo, WorkspaceUpdate
from backend.services.analytics_engine import AnalyticsEngine


COL_USERS = "users"
COL_WORKSPACES = "workspaces"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _default_workspace_name(user: UserInfo) -> str:
    clean_name = (user.name or "").strip()
    if clean_name:
        first = clean_name.split()[0]
        return f"Portfólio de {first}"
    return "Meu Patrimônio"


class WorkspaceService:
    """Manages per-user personal workspaces on top of root DocumentStore."""

    def __init__(self, root_store: DocumentStore) -> None:
        self.root_store = root_store

    def _find_workspace_by_owner_email(self, email: str) -> dict[str, Any] | None:
        normalized = email.strip().lower()
        for ws in self.root_store.list_docs(COL_WORKSPACES):
            if str(ws.get("owner_email", "")).strip().lower() == normalized:
                return ws
        return None

    def _user_owns_workspace(self, user: UserInfo, ws: dict[str, Any]) -> bool:
        if ws.get("owner_user_id") and ws.get("owner_user_id") == user.id:
            return True
        if str(ws.get("owner_email", "")).strip().lower() == user.email.strip().lower():
            return True
        return False

    def ensure_user_and_workspace(self, user: UserInfo) -> tuple[dict[str, Any], dict[str, Any]]:
        """Ensure user record and personal workspace exist; adopt migrated workspace by email if present."""
        now = _utc_now_iso()
        email = user.email.strip().lower()
        user_doc = self.root_store.get_doc(COL_USERS, user.id)

        ws_doc: dict[str, Any] | None = None
        if user_doc and user_doc.get("default_workspace_id"):
            candidate = self.root_store.get_doc(COL_WORKSPACES, user_doc["default_workspace_id"])
            if candidate and self._user_owns_workspace(user, candidate):
                ws_doc = candidate

        if ws_doc is None:
            # Adopt pre-existing/migrated workspace owned by this email (e.g. legacy migration)
            migrated = self._find_workspace_by_owner_email(email)
            if migrated is not None:
                migrated["owner_user_id"] = user.id
                migrated["owner_email"] = email
                migrated["updated_at"] = now
                self.root_store.set_doc(COL_WORKSPACES, migrated["id"], migrated)
                ws_doc = migrated

        if ws_doc is None:
            ws_id = f"ws_{uuid.uuid4().hex[:12]}"
            ws_doc = {
                "id": ws_id,
                "name": _default_workspace_name(user),
                "owner_user_id": user.id,
                "owner_email": email,
                "birth_year": None,
                "currency": "BRL",
                "members": {
                    email: {
                        "role": "owner",
                        "added_at": now,
                    }
                },
                "created_at": now,
                "updated_at": now,
            }
            self.root_store.set_doc(COL_WORKSPACES, ws_id, ws_doc)
            # Bootstrap empty materialized analytics for instant first load
            scoped = self.root_store.for_workspace(ws_id)
            AnalyticsEngine(scoped, birth_year=None).ensure_materialized()

        new_user_doc = {
            "id": user.id,
            "email": email,
            "name": user.name,
            "picture": user.picture,
            "auth_provider": user.auth_provider,
            "default_workspace_id": ws_doc["id"],
            "workspace_ids": [ws_doc["id"]],
            "created_at": user_doc.get("created_at", now) if user_doc else now,
            "last_login_at": now,
        }
        self.root_store.set_doc(COL_USERS, user.id, new_user_doc)
        return new_user_doc, ws_doc

    def get_active_workspace(self, user: UserInfo) -> dict[str, Any]:
        """Resolve and validate the authenticated user's personal workspace."""
        if user.workspace_id:
            ws = self.root_store.get_doc(COL_WORKSPACES, user.workspace_id)
            if ws and self._user_owns_workspace(user, ws):
                return ws
        _, ws = self.ensure_user_and_workspace(user)
        return ws

    def update_workspace(
        self, user: UserInfo, payload: WorkspaceUpdate
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        ws = self.get_active_workspace(user)
        prev_birth_year = ws.get("birth_year")

        if payload.name is not None:
            ws["name"] = payload.name.strip()
        if payload.clear_birth_year:
            ws["birth_year"] = None
        elif payload.birth_year is not None:
            ws["birth_year"] = int(payload.birth_year)
        if payload.currency is not None:
            ws["currency"] = payload.currency.strip().upper() or "BRL"

        ws["updated_at"] = _utc_now_iso()
        self.root_store.set_doc(COL_WORKSPACES, ws["id"], ws)

        analytics_run: dict[str, Any] | None = None
        if ws.get("birth_year") != prev_birth_year:
            scoped = self.root_store.for_workspace(ws["id"])
            analytics_run = AnalyticsEngine(
                scoped, birth_year=ws.get("birth_year")
            ).recompute(
                trigger_event="workspace_updated",
                triggered_by=user.email,
                target_ref=ws["id"],
            )

        return ws, analytics_run
