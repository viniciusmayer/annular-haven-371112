"""FastAPI shared dependencies with per-request workspace isolation."""

from __future__ import annotations

from typing import Any

from fastapi import Depends, Request

from backend.db.base import DocumentStore
from backend.models import UserInfo
from backend.services.analytics_engine import AnalyticsEngine
from backend.services.auth_service import AuthService
from backend.services.portfolio_service import PortfolioService
from backend.services.workspace_service import WorkspaceService


def get_root_store(request: Request) -> DocumentStore:
    return request.app.state.store


def get_workspace_service(request: Request) -> WorkspaceService:
    return request.app.state.workspaces


def get_auth(request: Request) -> AuthService:
    return request.app.state.auth


def require_auth(request: Request) -> UserInfo:
    auth: AuthService = request.app.state.auth
    return auth.require_user(request)


def get_active_workspace(
    user: UserInfo = Depends(require_auth),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> dict[str, Any]:
    return ws_service.get_active_workspace(user)


def get_store(
    workspace: dict[str, Any] = Depends(get_active_workspace),
    root_store: DocumentStore = Depends(get_root_store),
) -> DocumentStore:
    return root_store.for_workspace(workspace["id"])


def get_analytics(
    store: DocumentStore = Depends(get_store),
    workspace: dict[str, Any] = Depends(get_active_workspace),
) -> AnalyticsEngine:
    return AnalyticsEngine(store, birth_year=workspace.get("birth_year"))


def get_portfolio(
    store: DocumentStore = Depends(get_store),
    analytics: AnalyticsEngine = Depends(get_analytics),
) -> PortfolioService:
    return PortfolioService(store, analytics)
