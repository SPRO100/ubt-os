"""Cookie-authenticated dashboard BFF compatibility routes."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response

from ubt_os.api.contracts import (
    DashboardAction,
    DashboardActionRequest,
    DashboardActionResponse,
    DashboardEnvironmentResponse,
    ReadinessResponse,
)
from ubt_os.api.dependencies import (
    require_dashboard_bff_enabled,
    require_dashboard_session,
    require_trusted_origin,
)
from ubt_os.api.errors import trace_id_for
from ubt_os.services.supabase_auth import AuthenticatedUser

router = APIRouter(
    dependencies=[
        Depends(require_dashboard_bff_enabled),
        Depends(require_trusted_origin),
    ],
)
read_router = APIRouter(
    dependencies=[Depends(require_dashboard_bff_enabled)],
)


@read_router.get(
    "/health",
    response_model=ReadinessResponse,
    summary="Read sanitized dashboard dependency health",
)
def dashboard_health(
    request: Request,
    response: Response,
    _user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ReadinessResponse:
    health = request.app.state.dependency_checker()
    if not health.ready:
        response.status_code = 503
    return ReadinessResponse(
        status="ready" if health.ready else "degraded",
        dependencies=health.as_dict(),
        trace_id=trace_id_for(request),
    )


@read_router.get(
    "/environment",
    response_model=DashboardEnvironmentResponse,
    summary="Read allowlisted legacy environment presence",
)
async def dashboard_environment(
    request: Request,
    _user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DashboardEnvironmentResponse:
    configured = await request.app.state.legacy_client.dashboard_environment(
        trace_id=trace_id_for(request),
    )
    return DashboardEnvironmentResponse(configured=configured)


@router.post(
    "/actions/{action}",
    response_model=DashboardActionResponse,
    summary="Execute an allowlisted legacy dashboard action",
)
async def execute_dashboard_action(
    action: DashboardAction,
    body: DashboardActionRequest,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=8,
            max_length=200,
            pattern=r"^[A-Za-z0-9._:-]+$",
        ),
    ],
) -> DashboardActionResponse:
    async def execute() -> dict:
        result = await request.app.state.legacy_client.dashboard_action(
            action,
            body.payload,
            trace_id=trace_id_for(request),
        )
        return DashboardActionResponse(result=result).model_dump(mode="json")

    data = await request.app.state.idempotency_store.execute(
        route=(
            f"/api/v1/dashboard/actions/{action.value}"
            f"/users/{user.id}"
        ),
        key=idempotency_key,
        payload=body.model_dump(mode="json"),
        operation=execute,
    )
    return DashboardActionResponse.model_validate(data)
