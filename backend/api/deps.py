"""FastAPI shared dependencies accessing app.state services."""

from __future__ import annotations

from fastapi import Request

from backend.db.base import DocumentStore
from backend.models import UserInfo
from backend.services.analytics_engine import AnalyticsEngine
from backend.services.auth_service import AuthService
from backend.services.portfolio_service import PortfolioService
from backend.services.user_service import UserService


def get_store(request: Request) -> DocumentStore:
    return request.app.state.store


def get_users(request: Request) -> UserService:
    return request.app.state.users


def get_analytics(request: Request) -> AnalyticsEngine:
    return request.app.state.analytics


def get_portfolio(request: Request) -> PortfolioService:
    return request.app.state.portfolio


def get_auth(request: Request) -> AuthService:
    return request.app.state.auth


def require_auth(request: Request) -> UserInfo:
    auth: AuthService = request.app.state.auth
    users: UserService = request.app.state.users
    session_user = auth.require_user(request)
    # Ensure user record exists in `users` collection and hydrate profile metadata
    user_doc, created = users.get_or_create_user(
        email=session_user.email,
        name=session_user.name,
        picture=session_user.picture,
        auth_provider=session_user.auth_provider,
    )
    return users.to_user_info(user_doc, is_new_user=created)
