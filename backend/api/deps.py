"""FastAPI shared dependencies accessing app.state services."""

from __future__ import annotations

from fastapi import Request

from backend.db.base import DocumentStore
from backend.models import UserInfo
from backend.services.analytics_engine import AnalyticsEngine
from backend.services.auth_service import AuthService
from backend.services.portfolio_service import PortfolioService


def get_store(request: Request) -> DocumentStore:
    return request.app.state.store


def get_analytics(request: Request) -> AnalyticsEngine:
    return request.app.state.analytics


def get_portfolio(request: Request) -> PortfolioService:
    return request.app.state.portfolio


def get_auth(request: Request) -> AuthService:
    return request.app.state.auth


def require_auth(request: Request) -> UserInfo:
    auth: AuthService = request.app.state.auth
    return auth.require_user(request)
