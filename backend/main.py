"""FastAPI application entrypoint serving REST APIs and static Web UI."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api import accounts, analytics, auth, import_export, snapshots, workspace, yearly
from backend.config import BASE_DIR, Settings, settings
from backend.db import create_document_store
from backend.db.base import DocumentStore
from backend.services.auth_service import (
    AuthService,
    LEGACY_SESSION_COOKIE_NAME,
    SESSION_COOKIE_NAME,
)
from backend.services.rate_limiter import SlidingWindowRateLimiter
from backend.services.workspace_service import WorkspaceService


FRONTEND_DIR = BASE_DIR / "frontend"

CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' https://accounts.google.com/gsi/client",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://accounts.google.com/gsi/style",
        "font-src 'self' https://fonts.gstatic.com",
        "img-src 'self' data: https://lh3.googleusercontent.com https://*.googleusercontent.com",
        "connect-src 'self' https://accounts.google.com/gsi/",
        "frame-src https://accounts.google.com/gsi/",
        "frame-ancestors 'none'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
    ]
)

_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_RATE_LIMIT_RULES: dict[str, tuple[int, int]] = {
    "/api/auth/google": (20, 60),
    "/api/auth/dev-login": (20, 60),
    "/api/data/import/xlsx": (10, 60),
    "/api/analytics/recompute": (10, 60),
}


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "").strip()
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _allowed_hosts_for_request(request: Request) -> set[str]:
    hosts: set[str] = set()
    for hdr in ("host", "x-forwarded-host", "x-fh-requested-host"):
        val = request.headers.get(hdr, "").strip()
        if val:
            hosts.add(val.split(",")[0].strip().lower())
    return hosts


def create_app(
    cfg: Settings | None = None,
    store: DocumentStore | None = None,
) -> FastAPI:
    active_cfg = cfg or settings
    active_cfg.validate_production()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield

    app = FastAPI(
        title=active_cfg.app_name,
        version="2.0.0",
        description="Aplicação web multiusuário de gestão patrimonial mensal e anual com NoSQL (Firestore) e rotinas analíticas pós-gravação.",
        lifespan=lifespan,
        docs_url="/docs" if active_cfg.enable_api_docs else None,
        redoc_url="/redoc" if active_cfg.enable_api_docs else None,
        openapi_url="/openapi.json" if active_cfg.enable_api_docs else None,
    )

    @app.exception_handler(RequestValidationError)
    async def safe_validation_exception_handler(_request: Request, exc: RequestValidationError):
        sanitized = []
        for err in exc.errors():
            sanitized.append(
                {
                    "loc": err.get("loc"),
                    "msg": err.get("msg"),
                    "type": err.get("type"),
                }
            )
        return JSONResponse(status_code=422, content={"detail": sanitized})

    rate_limiter = SlidingWindowRateLimiter()

    @app.middleware("http")
    async def security_and_protection_middleware(request: Request, call_next):
        path = request.url.path
        method = request.method.upper()

        # 1. Rate limiting on authentication & expensive endpoints
        if active_cfg.rate_limit_enabled and method == "POST" and path in _RATE_LIMIT_RULES:
            limit, window = _RATE_LIMIT_RULES[path]
            allowed, retry_after = rate_limiter.allow(
                f"{path}:{_client_ip(request)}", limit=limit, window_seconds=window
            )
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Muitas requisições. Aguarde alguns instantes e tente novamente."},
                    headers={"Retry-After": str(retry_after)},
                )

        # 2. CSRF defense-in-depth on mutating API endpoints
        if path.startswith("/api/") and method in _MUTATING_METHODS:
            auth_hdr = request.headers.get("authorization", "")
            if not auth_hdr.startswith("Bearer "):
                fetch_site = request.headers.get("sec-fetch-site", "").strip().lower()
                if fetch_site == "cross-site":
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Requisição cross-site bloqueada."},
                    )
                origin = request.headers.get("origin", "").strip()
                if origin:
                    origin_host = urlsplit(origin).netloc.lower()
                    if not origin_host or origin_host not in _allowed_hosts_for_request(request):
                        return JSONResponse(
                            status_code=403,
                            content={"detail": "Origem da requisição não autorizada."},
                        )
                has_session_cookie = bool(
                    request.cookies.get(SESSION_COOKIE_NAME)
                    or request.cookies.get(LEGACY_SESSION_COOKIE_NAME)
                )
                if has_session_cookie:
                    xrw = request.headers.get("x-requested-with", "").strip().lower()
                    if xrw != "fetch":
                        return JSONResponse(
                            status_code=403,
                            content={"detail": "Cabeçalho anti-CSRF ausente."},
                        )

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        if active_cfg.cookie_secure:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "private, no-store"
        elif path == "/" or path.startswith("/static/js/") or path.startswith("/static/css/"):
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    doc_store = store or create_document_store(active_cfg)
    workspace_service = WorkspaceService(doc_store)
    auth_service = AuthService(active_cfg)

    app.state.settings = active_cfg
    app.state.store = doc_store
    app.state.workspaces = workspace_service
    app.state.auth = auth_service

    # API Routers
    app.include_router(auth.router)
    app.include_router(workspace.router)
    app.include_router(accounts.router)
    app.include_router(snapshots.router)
    app.include_router(yearly.router)
    app.include_router(analytics.router)
    app.include_router(import_export.router)

    @app.get("/api/health", tags=["system"])
    def health():
        if active_cfg.is_cloud_run:
            return {"status": "ok"}
        return {
            "status": "ok",
            "app": active_cfg.app_name,
            "database": doc_store.info(),
        }

    # Serve static frontend assets
    if FRONTEND_DIR.exists():
        app.mount(
            "/static",
            StaticFiles(directory=str(FRONTEND_DIR)),
            name="static",
        )

        @app.get("/", include_in_schema=False)
        def serve_index():
            return FileResponse(str(FRONTEND_DIR / "index.html"))

        @app.get("/privacy", include_in_schema=False)
        def serve_privacy():
            return FileResponse(str(FRONTEND_DIR / "privacy.html"))

        @app.get("/terms", include_in_schema=False)
        def serve_terms():
            return FileResponse(str(FRONTEND_DIR / "terms.html"))

        @app.get("/favicon.ico", include_in_schema=False)
        def serve_favicon():
            icon = FRONTEND_DIR / "assets" / "oauth-logo-120x120-white.png"
            if icon.is_file():
                return FileResponse(str(icon), media_type="image/png")
            return FileResponse(str(FRONTEND_DIR / "index.html"))

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa_fallback(full_path: str):
            candidate = FRONTEND_DIR / full_path
            if candidate.is_file() and FRONTEND_DIR in candidate.resolve().parents:
                return FileResponse(str(candidate))
            return FileResponse(str(FRONTEND_DIR / "index.html"))

    return app


app = create_app()
