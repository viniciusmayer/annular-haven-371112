"""Google Authentication and session management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from backend.api.deps import get_auth, get_store
from backend.db.base import DocumentStore
from backend.models import DevLoginRequest, GoogleAuthRequest
from backend.services.auth_service import AuthService, SESSION_COOKIE_NAME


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
    store: DocumentStore = Depends(get_store),
):
    user = auth.get_current_user(request)
    return {
        "google_client_id": auth.cfg.google_client_id,
        "google_enabled": bool(auth.cfg.google_client_id),
        "dev_auth_bypass": auth.cfg.dev_auth_bypass,
        "allowed_emails_count": len(auth.cfg.allowed_emails),
        "default_dev_email": auth.cfg.allowed_emails[0] if auth.cfg.allowed_emails else "",
        "authenticated": user is not None,
        "user": user.model_dump() if user else None,
        "database": store.info(),
        "gcp_project": auth.cfg.gcp_project,
    }


@router.get("/me")
def me(request: Request, auth: AuthService = Depends(get_auth)):
    user = auth.require_user(request)
    return {"user": user.model_dump()}


@router.post("/google")
def login_with_google(
    payload: GoogleAuthRequest,
    response: Response,
    auth: AuthService = Depends(get_auth),
):
    user = auth.verify_google_id_token(payload.credential)
    token = auth.create_session_token(user)
    _set_session_cookie(response, token, auth)
    return {"ok": True, "user": user.model_dump()}


@router.post("/dev-login")
def dev_login(
    payload: DevLoginRequest,
    response: Response,
    auth: AuthService = Depends(get_auth),
):
    user = auth.create_dev_user(email=payload.email, name=payload.name)
    token = auth.create_session_token(user)
    _set_session_cookie(response, token, auth)
    return {"ok": True, "user": user.model_dump()}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"ok": True}
