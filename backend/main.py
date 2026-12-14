"""FastAPI application entrypoint serving REST APIs and static Web UI."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api import accounts, analytics, auth, import_export, snapshots, yearly
from backend.config import BASE_DIR, Settings, settings
from backend.db import create_document_store
from backend.db.base import DocumentStore
from backend.services.analytics_engine import AnalyticsEngine
from backend.services.auth_service import AuthService
from backend.services.portfolio_service import PortfolioService
from backend.services.user_service import UserService


FRONTEND_DIR = BASE_DIR / "frontend"


def create_app(
    cfg: Settings | None = None,
    store: DocumentStore | None = None,
) -> FastAPI:
    active_cfg = cfg or settings

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.analytics.ensure_all_users_materialized()
        yield

    app = FastAPI(
        title=active_cfg.app_name,
        version="1.1.0",
        description="Aplicação web multi-usuário de gestão patrimonial mensal e anual com NoSQL (Firestore) e rotinas analíticas pós-gravação.",
        lifespan=lifespan,
    )

    doc_store = store or create_document_store(active_cfg)
    user_service = UserService(doc_store, active_cfg)
    analytics_engine = AnalyticsEngine(doc_store, birth_year=active_cfg.birth_year)
    portfolio_service = PortfolioService(doc_store, analytics_engine)
    auth_service = AuthService(active_cfg)

    app.state.settings = active_cfg
    app.state.store = doc_store
    app.state.users = user_service
    app.state.analytics = analytics_engine
    app.state.portfolio = portfolio_service
    app.state.auth = auth_service

    # API Routers
    app.include_router(auth.router)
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

    if FRONTEND_DIR.exists():
        app.mount(
            "/static",
            StaticFiles(directory=str(FRONTEND_DIR)),
            name="static",
        )

        @app.get("/", include_in_schema=False)
        def serve_index():
            return FileResponse(str(FRONTEND_DIR / "index.html"))

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa_fallback(full_path: str):
            candidate = FRONTEND_DIR / full_path
            if candidate.is_file() and FRONTEND_DIR in candidate.resolve().parents:
                return FileResponse(str(candidate))
            return FileResponse(str(FRONTEND_DIR / "index.html"))

    return app


app = create_app()
