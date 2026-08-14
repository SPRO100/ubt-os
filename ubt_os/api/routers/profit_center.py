"""Project-scoped, read-only Profit Center HTTP boundary."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from ubt_os.api.dependencies import require_dashboard_session, require_dashboard_v3_enabled
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.api.profit_center_contracts import ProjectProfitCenterResponse
from ubt_os.services.supabase_auth import AuthenticatedUser

router = APIRouter(dependencies=[Depends(require_dashboard_v3_enabled)])


async def _scope(
    request: Request,
    user: AuthenticatedUser,
    workspace_id: UUID,
    project_id: UUID,
) -> None:
    await request.app.state.domain_store.require_workspace_role(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
        write=False,
    )
    checker = getattr(request.app.state.domain_store, "require_project_scope", None)
    if checker is None:
        raise ApiProblem(503, "project_scope_unavailable", "Project scope verification is unavailable")
    await checker(
        workspace_id=workspace_id,
        project_id=project_id,
        trace_id=trace_id_for(request),
    )


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/profit-center",
    response_model=ProjectProfitCenterResponse,
    summary="Read the canonical project Profit Center",
)
async def get_project_profit_center(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    period_start: Annotated[datetime, Query(alias="period_start")],
    period_end: Annotated[datetime, Query(alias="period_end")],
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ProjectProfitCenterResponse:
    if period_start.tzinfo is None or period_end.tzinfo is None:
        raise ApiProblem(422, "profit_period_timezone_required", "Profit Center period requires timezone-aware timestamps")
    await _scope(request, user, workspace_id, project_id)
    payload = await request.app.state.profit_center_store.project_profit_center(
        workspace_id=workspace_id,
        project_id=project_id,
        period_start=period_start,
        period_end=period_end,
        trace_id=trace_id_for(request),
    )
    return ProjectProfitCenterResponse.model_validate(payload)
