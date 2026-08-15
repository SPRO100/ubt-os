"""Owner-only, append-only inputs backed by canonical economics sources."""

from __future__ import annotations

from typing import Annotated, Any, Awaitable, Callable, Literal
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, Header, Request

from ubt_os.api.dependencies import require_dashboard_session, require_trusted_origin
from ubt_os.api.economics_input_contracts import (
    EconomicsInputResponse,
    ManualContentCostInput,
    ManualConversionInput,
    ManualCostInput,
    ManualPayoutInput,
)
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.supabase_auth import AuthenticatedUser

router = APIRouter(dependencies=[Depends(require_trusted_origin)])
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=8, max_length=200, pattern=r"^[A-Za-z0-9._:-]+$")
]
_NAMESPACE = UUID("ea8f9f88-7e92-4b85-8f38-f6d0aeb50c54")


async def _owner_scope(request: Request, user: AuthenticatedUser, workspace_id: UUID, project_id: UUID) -> None:
    role = await request.app.state.domain_store.require_workspace_role(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
        write=True,
    )
    if role != "owner":
        raise ApiProblem(403, "owner_required", "Only the workspace owner may enter financial events")
    checker = getattr(request.app.state.domain_store, "require_project_scope", None)
    if checker is None:
        raise ApiProblem(503, "project_scope_unavailable", "Project scope verification is unavailable")
    await checker(workspace_id=workspace_id, project_id=project_id, trace_id=trace_id_for(request))


async def _write(
    request: Request,
    user: AuthenticatedUser,
    workspace_id: UUID,
    project_id: UUID,
    key: str,
    operation_name: str,
    resource_id: UUID,
    payload: dict[str, Any],
    operation: Callable[[], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    result = await execute_audited_idempotent(
        writer=request.app.state.security_audit_writer,
        idempotency_store=request.app.state.idempotency_store,
        route=f"/api/v1/economics-inputs/{operation_name}/workspaces/{workspace_id}/projects/{project_id}/users/{user.id}/resources/{resource_id}",
        key=key,
        payload=payload,
        operation=operation,
        event_type=f"economics_input.{operation_name}",
        actor_id=user.id,
        trace_id=trace_id_for(request),
        resource_type=f"economics-{operation_name}",
        resource_id=str(resource_id),
    )
    return result


async def _response(
    request: Request,
    workspace_id: UUID,
    project_id: UUID,
    operation: Literal["conversion", "payout", "cost", "content_cost"],
    record: dict[str, Any],
    body: Any,
) -> EconomicsInputResponse:
    profit_center = await request.app.state.profit_center_store.project_profit_center(
        workspace_id=workspace_id,
        project_id=project_id,
        period_start=body.period_start,
        period_end=body.period_end,
        trace_id=trace_id_for(request),
    )
    return EconomicsInputResponse(operation=operation, record=record, profit_center=profit_center)


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/economics/inputs/conversions",
    response_model=EconomicsInputResponse,
)
async def create_conversion(
    workspace_id: UUID,
    project_id: UUID,
    body: ManualConversionInput,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> EconomicsInputResponse:
    await _owner_scope(request, user, workspace_id, project_id)
    resource_id = uuid5(_NAMESPACE, f"conversion\0{workspace_id}\0{project_id}\0{key}")
    payload = body.model_dump(
        mode="json", exclude={"period_start", "period_end", "correction_reason", "source_reference"}
    )
    payload["ingestion_method"] = "manual"
    payload["event_data"] = {
        **body.event_data,
        "source_kind": "manual",
        "source_reference": body.source_reference,
        "correction_reason": body.correction_reason,
        "amount_scale": body.amount_scale,
    }

    async def operation() -> dict[str, Any]:
        return await request.app.state.attribution_store.ingest_conversion(
            conversion_id=resource_id,
            attribution_id=uuid4(),
            payout_id=uuid4(),
            workspace_id=workspace_id,
            project_id=project_id,
            actor_type="user",
            actor_id=user.id,
            idempotency_key=key,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    record = await _write(request, user, workspace_id, project_id, key, "conversion", resource_id, payload, operation)
    return await _response(request, workspace_id, project_id, "conversion", record, body)


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/economics/inputs/payouts", response_model=EconomicsInputResponse
)
async def create_payout(
    workspace_id: UUID,
    project_id: UUID,
    body: ManualPayoutInput,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> EconomicsInputResponse:
    await _owner_scope(request, user, workspace_id, project_id)
    resource_id = uuid5(_NAMESPACE, f"payout\0{workspace_id}\0{project_id}\0{key}")
    payload = body.model_dump(mode="json", exclude={"period_start", "period_end"})

    async def operation() -> dict[str, Any]:
        return await request.app.state.economics_input_store.record_payout(
            payout_id=resource_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            idempotency_key=key,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    record = await _write(request, user, workspace_id, project_id, key, "payout", resource_id, payload, operation)
    return await _response(request, workspace_id, project_id, "payout", record, body)


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/economics/inputs/costs", response_model=EconomicsInputResponse
)
async def create_cost(
    workspace_id: UUID,
    project_id: UUID,
    body: ManualCostInput,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> EconomicsInputResponse:
    await _owner_scope(request, user, workspace_id, project_id)
    resource_id = uuid5(_NAMESPACE, f"cost\0{workspace_id}\0{project_id}\0{key}")
    metadata = {
        **body.metadata,
        "source_kind": "manual",
        "source_reference": body.source_reference,
        "correction_reason": body.correction_reason,
        "amount_scale": body.amount_scale,
    }
    payload = body.model_dump(
        mode="json", exclude={"period_start", "period_end", "source_reference", "correction_reason", "metadata"}
    )
    payload["exchange_rate_snapshot"] = {}
    payload["base_amount"] = None
    payload["base_currency"] = None
    payload["metadata"] = metadata

    async def operation() -> dict[str, Any]:
        return await request.app.state.economics_input_store.record_cost(
            cost_id=resource_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            idempotency_key=key,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    record = await _write(request, user, workspace_id, project_id, key, "cost", resource_id, payload, operation)
    return await _response(request, workspace_id, project_id, "cost", record, body)


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/economics/inputs/content-costs",
    response_model=EconomicsInputResponse,
)
async def create_content_cost(
    workspace_id: UUID,
    project_id: UUID,
    body: ManualContentCostInput,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> EconomicsInputResponse:
    await _owner_scope(request, user, workspace_id, project_id)
    resource_id = uuid5(_NAMESPACE, f"content-cost\0{workspace_id}\0{project_id}\0{key}")
    metadata = {
        **body.metadata,
        "source_kind": "manual",
        "source_reference": body.source_reference,
        "correction_reason": body.correction_reason,
        "amount_scale": body.amount_scale,
    }
    payload = body.model_dump(
        mode="json", exclude={"period_start", "period_end", "source_reference", "correction_reason", "metadata"}
    )
    payload["idempotency_key"] = str(resource_id)
    payload["metadata"] = metadata

    async def operation() -> dict[str, Any]:
        return await request.app.state.economics_input_store.record_content_cost(
            event_id=resource_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    record = await _write(request, user, workspace_id, project_id, key, "content-cost", resource_id, payload, operation)
    return await _response(request, workspace_id, project_id, "content_cost", record, body)
