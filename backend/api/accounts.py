"""Account management API endpoints (user-scoped)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.api.deps import get_portfolio, require_auth
from backend.models import ACCOUNT_CATEGORIES, AccountCreate, AccountUpdate, UserInfo
from backend.services.portfolio_service import PortfolioService


router = APIRouter(prefix="/api/accounts", tags=["accounts"])


@router.get("")
def list_accounts(
    include_inactive: bool = Query(True),
    user: UserInfo = Depends(require_auth),
    portfolio: PortfolioService = Depends(get_portfolio),
):
    return {
        "categories": list(ACCOUNT_CATEGORIES),
        "items": portfolio.list_accounts(owner_email=user.email, include_inactive=include_inactive),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_account(
    payload: AccountCreate,
    user: UserInfo = Depends(require_auth),
    portfolio: PortfolioService = Depends(get_portfolio),
):
    doc, run = portfolio.create_account(owner_email=user.email, payload=payload, actor=user.email)
    return {"account": doc, "analytics_run": run}


@router.patch("/{account_id}")
def update_account(
    account_id: str,
    payload: AccountUpdate,
    user: UserInfo = Depends(require_auth),
    portfolio: PortfolioService = Depends(get_portfolio),
):
    doc, run = portfolio.update_account(
        owner_email=user.email, account_id=account_id, payload=payload, actor=user.email
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")
    return {"account": doc, "analytics_run": run}


@router.delete("/{account_id}")
def delete_account(
    account_id: str,
    user: UserInfo = Depends(require_auth),
    portfolio: PortfolioService = Depends(get_portfolio),
):
    existed, run = portfolio.delete_account(
        owner_email=user.email, account_id=account_id, actor=user.email
    )
    if not existed:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")
    return {"ok": True, "analytics_run": run}
