"""Personal workspace settings endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from backend.api.deps import get_active_workspace, get_workspace_service, require_auth
from backend.models import UserInfo, WorkspaceUpdate
from backend.services.workspace_service import WorkspaceService


router = APIRouter(prefix="/api/workspace", tags=["workspace"])


@router.get("")
def get_workspace(
    workspace: dict[str, Any] = Depends(get_active_workspace),
):
    return {"workspace": workspace}


@router.patch("")
def update_workspace(
    payload: WorkspaceUpdate,
    user: UserInfo = Depends(require_auth),
    ws_service: WorkspaceService = Depends(get_workspace_service),
):
    ws, analytics_run = ws_service.update_workspace(user, payload)
    return {"ok": True, "workspace": ws, "analytics_run": analytics_run}
