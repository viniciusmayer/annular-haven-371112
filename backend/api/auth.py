"""Google Authentication, automatic user provisioning, and session management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from backend.api.deps import get_analytics, get_auth, get_store, get_users
from backend.db.base import DocumentStore
from backend.models import DevLoginRequest, GoogleAuthRequest
from backend.services.analytics_engine import AnalyticsEngine
from backend.services.auth_service import AuthService, SESSION_COOKIE_NAME
from backend.services.user_service import UserService


router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_session_cookie(response: Response, token: str, auth: AuthService) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=auth.cfg.cookie_secure,
        max_age=auth.cfg.session_ttl_hours * 3600,
        path="/",
    )


@router.get("/config")
def auth_config(
    request: Request,
    auth: AuthService = Depends(get_auth),
    users: UserService = Depends(get_users),
    store: DocumentStore = Depends(get_store),
):
    session_user = auth.get_current_user(request)
    hydrated_user = None
    if session_user is not None:
        doc, _ = users.get_or_create_user(
            email=session_user.email,
            name=session_user.name,
            picture=session_user.picture,
            auth_provider=session_user.auth_provider,
        )
        hydrated_user = users.to_user_info(doc, is_new_user=False).model_dump()

    default_dev_email = (
        auth.cfg.allowed_emails[0]
        if auth.cfg.allowed_emails
        else auth.cfg.default_owner_email
    )
    return {
        "google_client_id": auth.cfg.google_client_id,
        "google_enabled": bool(auth.cfg.google_client_id),
        "dev_auth_bypass": auth.cfg.dev_auth_bypass,
        "allowlist_enforced": bool(auth.cfg.allowed_emails),
        "allowed_emails_count": len(auth.cfg.allowed_emails),
        "default_dev_email": default_dev_email,
        "authenticated": hydrated_user is not None,
        "user": hydrated_user,
        "database": store.info(),
        "gcp_project": auth.cfg.gcp_project,
    }


@router.get("/me")
def me(
    request: Request,
    auth: AuthService = Depends(get_auth),
    users: UserService = Depends(get_users),
):
    session_user = auth.require_user(request)
    doc, _ = users.get_or_create_user(
        email=session_user.email,
        name=session_user.name,
        picture=session_user.picture,
        auth_provider=session_user.auth_provider,
    )
    return {"user": users.to_user_info(doc, is_new_user=False).model_dump()}


@router.post("/google")
def login_with_google(
    payload: GoogleAuthRequest,
    response: Response,
    auth: AuthService = Depends(get_auth),
    users: UserService = Depends(get_users),
    analytics: AnalyticsEngine = Depends(get_analytics),
):
    verified = auth.verify_google_id_token(payload.credential)
    user_doc, created = users.get_or_create_user(
        email=verified.email,
        name=verified.name,
        picture=verified.picture,
        auth_provider="google",
    )
    user_info = users.to_user_info(user_doc, is_new_user=created)
    analytics.ensure_materialized(user_info.email)

    token = auth.create_session_token(user_info)
    _set_session_cookie(response, token, auth)
    return {
        "ok": True,
        "user_created": created,
        "user": user_info.model_dump(),
    }


@router.post("/dev-login")
def dev_login(
    payload: DevLoginRequest,
    response: Response,
    auth: AuthService = Depends(get_auth),
    users: UserService = Depends(get_users),
    analytics: AnalyticsEngine = Depends(get_analytics),
):
    dev_user = auth.create_dev_user(email=payload.email, name=payload.name)
    user_doc, created = users.get_or_create_user(
        email=dev_user.email,
        name=dev_user.name,
        picture="",
        auth_provider="dev",
    )
    user_info = users.to_user_info(user_doc, is_new_user=created)
    analytics.ensure_materialized(user_info.email)

    token = auth.create_session_token(user_info)
    _set_session_cookie(response, token, auth)
    return {
        "ok": True,
        "user_created": created,
        "user": user_info.model_dump(),
    }


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"ok": True}
