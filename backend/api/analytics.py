"""Read-only materialized analytics endpoints + manual recompute trigger."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.api.deps import get_analytics, get_portfolio, require_auth
from backend.models import UserInfo
from backend.services.analytics_engine import AnalyticsEngine
from backend.services.portfolio_service import PortfolioService


router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/overview")
def get_overview(
    _user: UserInfo = Depends(require_auth),
    portfolio: PortfolioService = Depends(get_portfolio),
):
    return portfolio.get_materialized("overview")


@router.get("/monthly")
def get_monthly_series(
    _user: UserInfo = Depends(require_auth),
    portfolio: PortfolioService = Depends(get_portfolio),
):
    return portfolio.get_materialized("monthly_series")


@router.get("/yearly")
def get_yearly_series(
    _user: UserInfo = Depends(require_auth),
    portfolio: PortfolioService = Depends(get_portfolio),
):
    return portfolio.get_materialized("yearly_series")


@router.get("/allocation")
def get_allocation(
    _user: UserInfo = Depends(require_auth),
    portfolio: PortfolioService = Depends(get_portfolio),
):
    return portfolio.get_materialized("allocation")


@router.get("/accounts")
def get_account_stats(
    _user: UserInfo = Depends(require_auth),
    portfolio: PortfolioService = Depends(get_portfolio),
):
    return portfolio.get_materialized("account_stats")


@router.get("/pipeline")
def get_pipeline_meta(
    _user: UserInfo = Depends(require_auth),
    portfolio: PortfolioService = Depends(get_portfolio),
):
    return portfolio.get_materialized("pipeline_meta")


@router.get("/bundle")
def get_full_analytics_bundle(
    _user: UserInfo = Depends(require_auth),
    portfolio: PortfolioService = Depends(get_portfolio),
):
    """Fetch all materialized analytical views in one fast read."""
    return {
        "overview": portfolio.get_materialized("overview"),
        "monthly_series": portfolio.get_materialized("monthly_series"),
        "yearly_series": portfolio.get_materialized("yearly_series"),
        "allocation": portfolio.get_materialized("allocation"),
        "account_stats": portfolio.get_materialized("account_stats"),
        "pipeline_meta": portfolio.get_materialized("pipeline_meta"),
    }


@router.post("/recompute")
def trigger_manual_recompute(
    user: UserInfo = Depends(require_auth),
    analytics: AnalyticsEngine = Depends(get_analytics),
):
    run = analytics.recompute(
        trigger_event="manual_recompute",
        triggered_by=user.email,
        target_ref="all",
    )
    return {"ok": True, "analytics_run": run}
