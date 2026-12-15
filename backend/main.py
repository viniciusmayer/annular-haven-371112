"""FastAPI application entrypoint serving REST APIs and static Web UI."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api import accounts, analytics, auth, import_export, snapshots, workspace, yearly
from backend.config import BASE_DIR, Settings, settings
from backend.db import create_document_store
from backend.db.base import DocumentStore
from backend.services.auth_service import AuthService
from backend.services.workspace_service import WorkspaceService


FRONTEND_DIR = BASE_DIR / "frontend"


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

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if active_cfg.cookie_secure:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "private, no-store"
        elif request.url.path == "/":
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
