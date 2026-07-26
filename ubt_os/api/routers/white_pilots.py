"""Phase 9 white pilot profiles, capture adapters and evidence gates."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Header, Request

from ubt_os.api.attribution_contracts import (
    AttributionResourceResponse,
    LeadIngestRequest,
)
from ubt_os.api.dependencies import (
    AuthContext,
    require_authenticated,
    require_dashboard_session,
    require_trusted_origin,
    require_white_pilots_v9_enabled,
)
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.api.white_pilot_contracts import (
    BackupRestoreRehearsalRequest,
    BackupRestoreRehearsalResponse,
    WhitePilotCanaryRunResponse,
    WhitePilotProfileRequest,
    WhitePilotProfileResponse,
    WhitePilotProgramGateResponse,
)
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.supabase_auth import AuthenticatedUser

_WHITE_PILOT_NAMESPACE = UUID("2f4521b2-6df4-4a6d-b953-e49d23aaf416")
Mutation = Callable[[], Awaitable[dict[str, Any]]]
IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=200,
        pattern=r"^[A-Za-z0-9._:-]+$",
    ),
]
AdapterKey = Annotated[
    str,
    Header(
        alias="X-Attribution-Adapter",
        min_length=2,
        max_length=80,
        pattern=r"^[a-z][a-z0-9_.-]{1,79}$",
    ),
]

read_router = APIRouter(
    dependencies=[Depends(require_white_pilots_v9_enabled)],
)
mutation_router = APIRouter(
    dependencies=[
        Depends(require_white_pilots_v9_enabled),
        Depends(require_trusted_origin),
    ],
)
ingest_router = APIRouter(
    dependencies=[Depends(require_white_pilots_v9_enabled)],
)


def _resource_id(kind: str, parent: UUID, actor_id: str, key: str) -> UUID:
    return uuid5(
        _WHITE_PILOT_NAMESPACE,
        f"{kind}\0{parent}\0{actor_id}\0{key}",
    )


async def _role(
    request: Request,
    user: AuthenticatedUser,
    workspace_id: UUID,
    *,
    write: bool,
) -> None:
    await request.app.state.domain_store.require_workspace_role(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
        write=write,
    )


async def _mutate(
    *,
    request: Request,
    workspace_id: UUID,
    key: str,
    operation_name: str,
    payload: dict[str, Any],
    resource_type: str,
    resource_id: UUID,
    actor_id: str,
    operation: Mutation,
) -> dict[str, Any]:
    return await execute_audited_idempotent(
        writer=request.app.state.security_audit_writer,
        idempotency_store=request.app.state.idempotency_store,
        route=(
            f"/api/v1/white-pilots-v9/{operation_name}"
            f"/workspaces/{workspace_id}/actors/{actor_id}"
            f"/resources/{resource_id}"
        ),
        key=key,
        payload=payload,
        operation=operation,
        event_type=f"white_pilots_v9.{operation_name}",
        actor_id=actor_id,
        trace_id=trace_id_for(request),
        resource_type=resource_type,
        resource_id=str(resource_id),
    )


def _require_adapter(
    request: Request,
    auth: AuthContext,
    adapter_key: str,
) -> None:
    if auth.kind != "hmac":
        raise ApiProblem(
            403,
            "signed_pilot_capture_required",
            "A replay-safe signed pilot capture is required",
        )
    allowed = (
        request.app.state.gateway_settings.attribution_privacy.allowed_source_keys
    )
    if adapter_key not in allowed:
        raise ApiProblem(
            403,
            "pilot_capture_adapter_denied",
            "Pilot capture adapter is not allowed",
        )


def _lead_payload(request: Request, body: LeadIngestRequest) -> dict[str, Any]:
    payload = body.model_dump(
        mode="json",
        exclude={"contact_reference", "keyword"},
        exclude_none=True,
    )
    privacy = request.app.state.attribution_privacy
    if body.contact_reference is not None:
        payload["contact_reference_hash"] = privacy.contact_reference(
            body.contact_reference.get_secret_value()
        )
    if body.keyword is not None:
        payload["keyword_hash"] = privacy.keyword(
            body.keyword.get_secret_value()
        )
    return payload


@mutation_router.put(
    "/workspaces/{workspace_id}/projects/{project_id}/white-pilot/profile",
    response_model=WhitePilotProfileResponse,
)
async def configure_white_pilot(
    workspace_id: UUID,
    project_id: UUID,
    body: WhitePilotProfileRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> WhitePilotProfileResponse:
    await _role(request, user, workspace_id, write=True)
    profile_id = uuid5(
        _WHITE_PILOT_NAMESPACE,
        f"profile\0{workspace_id}\0{project_id}",
    )
    payload = body.model_dump(
        mode="json",
        exclude={"expected_version"},
    )

    async def execute() -> dict[str, Any]:
        return await request.app.state.white_pilot_store.configure_profile(
            profile_id=profile_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            expected_version=body.expected_version,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="profile-configure",
        payload=body.model_dump(mode="json"),
        resource_type="white-pilot-profile",
        resource_id=profile_id,
        actor_id=user.id,
        operation=execute,
    )
    return WhitePilotProfileResponse.model_validate(result)


@read_router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/white-pilot",
    response_model=WhitePilotProfileResponse,
)
async def get_white_pilot(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> WhitePilotProfileResponse:
    await _role(request, user, workspace_id, write=False)
    row = await request.app.state.white_pilot_store.get_profile(
        workspace_id=workspace_id,
        project_id=project_id,
        trace_id=trace_id_for(request),
    )
    return WhitePilotProfileResponse.model_validate(row)


@ingest_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/white-pilot/leads",
    response_model=AttributionResourceResponse,
)
async def ingest_white_pilot_lead(
    workspace_id: UUID,
    project_id: UUID,
    body: LeadIngestRequest,
    request: Request,
    key: IdempotencyKey,
    adapter_key: AdapterKey,
    auth: Annotated[AuthContext, Depends(require_authenticated)],
) -> AttributionResourceResponse:
    _require_adapter(request, auth, adapter_key)
    if body.adapter_type == "manual":
        raise ApiProblem(
            422,
            "signed_pilot_adapter_invalid",
            "Signed pilot capture cannot use the manual adapter",
        )
    lead_id = _resource_id("lead", project_id, adapter_key, key)
    payload = _lead_payload(request, body)

    async def execute() -> dict[str, Any]:
        return await request.app.state.white_pilot_store.ingest_lead(
            lead_id=lead_id,
            workspace_id=workspace_id,
            project_id=project_id,
            actor_type="adapter",
            actor_id=adapter_key,
            idempotency_key=key,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="lead-capture",
        payload=payload,
        resource_type="lead-event",
        resource_id=lead_id,
        actor_id=adapter_key,
        operation=execute,
    )
    return AttributionResourceResponse(
        resource_type="lead-event",
        resource_id=lead_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=result,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/white-pilot/leads/manual",
    response_model=AttributionResourceResponse,
)
async def ingest_manual_white_pilot_lead(
    workspace_id: UUID,
    project_id: UUID,
    body: LeadIngestRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    if body.adapter_type != "manual":
        raise ApiProblem(
            422,
            "manual_pilot_adapter_invalid",
            "Dashboard pilot capture requires the manual adapter",
        )
    lead_id = _resource_id("lead", project_id, user.id, key)
    payload = _lead_payload(request, body)

    async def execute() -> dict[str, Any]:
        return await request.app.state.white_pilot_store.ingest_lead(
            lead_id=lead_id,
            workspace_id=workspace_id,
            project_id=project_id,
            actor_type="user",
            actor_id=user.id,
            idempotency_key=key,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="manual-lead-capture",
        payload=payload,
        resource_type="lead-event",
        resource_id=lead_id,
        actor_id=user.id,
        operation=execute,
    )
    return AttributionResourceResponse(
        resource_type="lead-event",
        resource_id=lead_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=result,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/backup-restore-rehearsals",
    response_model=BackupRestoreRehearsalResponse,
)
async def record_backup_restore_rehearsal(
    workspace_id: UUID,
    body: BackupRestoreRehearsalRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> BackupRestoreRehearsalResponse:
    await _role(request, user, workspace_id, write=True)
    rehearsal_id = _resource_id("backup-rehearsal", workspace_id, user.id, key)
    payload = body.model_dump(mode="json")

    async def execute() -> dict[str, Any]:
        return await request.app.state.white_pilot_store.record_backup_rehearsal(
            rehearsal_id=rehearsal_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            idempotency_key=key,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="backup-rehearsal-record",
        payload=payload,
        resource_type="backup-restore-rehearsal",
        resource_id=rehearsal_id,
        actor_id=user.id,
        operation=execute,
    )
    return BackupRestoreRehearsalResponse.model_validate(result)


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/white-pilot/canary-runs",
    response_model=WhitePilotCanaryRunResponse,
)
async def evaluate_white_pilot(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> WhitePilotCanaryRunResponse:
    await _role(request, user, workspace_id, write=True)
    run_id = _resource_id("canary-run", project_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.white_pilot_store.evaluate_canary(
            run_id=run_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            idempotency_key=key,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="canary-evaluate",
        payload={
            "workspace_id": str(workspace_id),
            "project_id": str(project_id),
        },
        resource_type="white-pilot-canary-run",
        resource_id=run_id,
        actor_id=user.id,
        operation=execute,
    )
    return WhitePilotCanaryRunResponse.model_validate(result)


@read_router.get(
    "/workspaces/{workspace_id}/white-pilots/program-gate",
    response_model=WhitePilotProgramGateResponse,
)
async def get_white_pilot_program_gate(
    workspace_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> WhitePilotProgramGateResponse:
    await _role(request, user, workspace_id, write=False)
    gate = await request.app.state.white_pilot_store.program_gate(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
    )
    return WhitePilotProgramGateResponse.model_validate(gate)
