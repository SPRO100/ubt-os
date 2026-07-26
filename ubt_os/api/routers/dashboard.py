"""Cookie-authenticated dashboard BFF compatibility routes."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Request, Response

from ubt_os.api.contracts import (
    DashboardAction,
    DashboardActionRequest,
    DashboardActionResponse,
    DashboardEnvironmentResponse,
    N8nWorkflow,
    N8nWorkflowMutationResponse,
    N8nWorkflowOperation,
    N8nWorkflowsResponse,
    ReadinessResponse,
)
from ubt_os.api.dependencies import (
    require_dashboard_bff_enabled,
    require_dashboard_session,
    require_trusted_origin,
)
from ubt_os.api.errors import trace_id_for
from ubt_os.services.security_audit import execute_audited_idempotent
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


@read_router.get(
    "/n8n/workflows",
    response_model=N8nWorkflowsResponse,
    summary="List sanitized n8n workflows",
)
async def list_n8n_workflows(
    request: Request,
    _user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> N8nWorkflowsResponse:
    workflows = await request.app.state.n8n_client.list_workflows(
        trace_id=trace_id_for(request),
    )
    return N8nWorkflowsResponse(
        workflows=[N8nWorkflow.model_validate(item) for item in workflows],
    )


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

    data = await execute_audited_idempotent(
        writer=request.app.state.security_audit_writer,
        idempotency_store=request.app.state.idempotency_store,
        route=(
            f"/api/v1/dashboard/actions/{action.value}"
            f"/users/{user.id}"
        ),
        key=idempotency_key,
        payload=body.model_dump(mode="json"),
        operation=execute,
        event_type=f"dashboard.action.{action.value}",
        actor_id=user.id,
        trace_id=trace_id_for(request),
        resource_type="legacy-action",
        resource_id=action.value,
    )
    return DashboardActionResponse.model_validate(data)


@router.post(
    "/n8n/workflows/{workflow_id}/{operation}",
    response_model=N8nWorkflowMutationResponse,
    summary="Activate or deactivate an n8n workflow",
)
async def set_n8n_workflow_active(
    workflow_id: Annotated[
        str,
        Path(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_-]+$"),
    ],
    operation: N8nWorkflowOperation,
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
) -> N8nWorkflowMutationResponse:
    async def execute() -> dict:
        await request.app.state.n8n_client.set_workflow_active(
            workflow_id,
            active=operation is N8nWorkflowOperation.ACTIVATE,
            trace_id=trace_id_for(request),
        )
        return N8nWorkflowMutationResponse().model_dump(mode="json")

    payload = {
        "workflow_id": workflow_id,
        "operation": operation.value,
    }
    data = await execute_audited_idempotent(
        writer=request.app.state.security_audit_writer,
        idempotency_store=request.app.state.idempotency_store,
        route=(
            f"/api/v1/dashboard/n8n/workflows/{workflow_id}/{operation.value}"
            f"/users/{user.id}"
        ),
        key=idempotency_key,
        payload=payload,
        operation=execute,
        event_type=f"dashboard.n8n.{operation.value}",
        actor_id=user.id,
        trace_id=trace_id_for(request),
        resource_type="n8n-workflow",
        resource_id=workflow_id,
    )
    return N8nWorkflowMutationResponse.model_validate(data)
