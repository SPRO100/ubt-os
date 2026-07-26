"""Phase 10 expansion, staff, metering and SaaS-hardening routes."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Header, Request

from ubt_os.api.dependencies import (
    AuthContext,
    require_authenticated,
    require_dashboard_session,
    require_expansion_v10_enabled,
    require_trusted_origin,
)
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.api.expansion_contracts import (
    DomainGroupRequest,
    DomainGroupResponse,
    ExpansionOverviewResponse,
    RiskProfileRequest,
    RiskProfileResponse,
    SaaSHardeningAssessmentResponse,
    StaffMemberRequest,
    StaffMemberResponse,
    UsageMeterRequest,
    UsageMeterResponse,
    WorkspacePlatformRequest,
    WorkspacePlatformResponse,
    valid_platform_key,
    valid_usage_source,
)
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.supabase_auth import AuthenticatedUser

_EXPANSION_NAMESPACE = UUID("b228b6d8-e6cc-4b93-87ab-39185a905151")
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
UsageSource = Annotated[
    str,
    Header(
        alias="X-Usage-Source",
        min_length=2,
        max_length=80,
        pattern=r"^[a-z][a-z0-9_.-]{1,79}$",
    ),
]

read_router = APIRouter(
    dependencies=[Depends(require_expansion_v10_enabled)],
)
mutation_router = APIRouter(
    dependencies=[
        Depends(require_expansion_v10_enabled),
        Depends(require_trusted_origin),
    ],
)
ingest_router = APIRouter(
    dependencies=[Depends(require_expansion_v10_enabled)],
)


def _resource_id(kind: str, workspace_id: UUID, key: str) -> UUID:
    return uuid5(
        _EXPANSION_NAMESPACE,
        f"{kind}\0{workspace_id}\0{key}",
    )


async def _manager_role(
    request: Request,
    user: AuthenticatedUser,
    workspace_id: UUID,
) -> str:
    role = await request.app.state.domain_store.require_workspace_role(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
        write=True,
    )
    if role not in {"owner", "admin"}:
        raise ApiProblem(
            403,
            "expansion_manager_required",
            "Workspace owner or admin access is required",
        )
    return role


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
            f"/api/v1/expansion-v10/{operation_name}"
            f"/workspaces/{workspace_id}/actors/{actor_id}"
            f"/resources/{resource_id}"
        ),
        key=key,
        payload=payload,
        operation=operation,
        event_type=f"expansion_v10.{operation_name}",
        actor_id=actor_id,
        trace_id=trace_id_for(request),
        resource_type=resource_type,
        resource_id=str(resource_id),
    )


@read_router.get(
    "/workspaces/{workspace_id}/expansion",
    response_model=ExpansionOverviewResponse,
)
async def get_expansion_overview(
    workspace_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ExpansionOverviewResponse:
    await _manager_role(request, user, workspace_id)
    overview = await request.app.state.expansion_store.overview(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
    )
    return ExpansionOverviewResponse.model_validate(overview)


@mutation_router.put(
    "/workspaces/{workspace_id}/staff/{target_auth_user_id}",
    response_model=StaffMemberResponse,
)
async def manage_staff_member(
    workspace_id: UUID,
    target_auth_user_id: UUID,
    body: StaffMemberRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> StaffMemberResponse:
    await _manager_role(request, user, workspace_id)

    async def execute() -> dict[str, Any]:
        return await request.app.state.expansion_store.manage_staff_member(
            workspace_id=workspace_id,
            actor_auth_user_id=user.id,
            target_auth_user_id=target_auth_user_id,
            role_key=body.role_key,
            status=body.status,
            expected_updated_at=body.expected_updated_at,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="staff-member-manage",
        payload=body.model_dump(mode="json"),
        resource_type="workspace-member",
        resource_id=target_auth_user_id,
        actor_id=user.id,
        operation=execute,
    )
    return StaffMemberResponse.model_validate(result)


@mutation_router.put(
    "/workspaces/{workspace_id}/platforms/{platform_key}",
    response_model=WorkspacePlatformResponse,
)
async def configure_platform_profile(
    workspace_id: UUID,
    platform_key: str,
    body: WorkspacePlatformRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> WorkspacePlatformResponse:
    if not valid_platform_key(platform_key):
        raise ApiProblem(
            422,
            "platform_key_invalid",
            "Platform key is invalid",
        )
    await _manager_role(request, user, workspace_id)
    resource_id = _resource_id("platform-profile", workspace_id, platform_key)
    payload = body.model_dump(mode="json", exclude={"expected_version"})

    async def execute() -> dict[str, Any]:
        return await request.app.state.expansion_store.configure_platform(
            workspace_id=workspace_id,
            auth_user_id=user.id,
            platform_key=platform_key,
            expected_version=body.expected_version,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="platform-profile-configure",
        payload=body.model_dump(mode="json"),
        resource_type="workspace-platform-profile",
        resource_id=resource_id,
        actor_id=user.id,
        operation=execute,
    )
    return WorkspacePlatformResponse.model_validate(result)


@mutation_router.put(
    "/workspaces/{workspace_id}/domain-groups/{group_key}",
    response_model=DomainGroupResponse,
)
async def configure_domain_group(
    workspace_id: UUID,
    group_key: str,
    body: DomainGroupRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DomainGroupResponse:
    if group_key != body.group_key:
        raise ApiProblem(
            409,
            "domain_group_key_mismatch",
            "Path and payload domain group keys do not match",
        )
    await _manager_role(request, user, workspace_id)
    group_id = _resource_id("domain-group", workspace_id, group_key)
    payload = body.model_dump(mode="json", exclude={"expected_version"})

    async def execute() -> dict[str, Any]:
        return await request.app.state.expansion_store.configure_domain_group(
            group_id=group_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            expected_version=body.expected_version,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="domain-group-configure",
        payload=body.model_dump(mode="json"),
        resource_type="domain-group",
        resource_id=group_id,
        actor_id=user.id,
        operation=execute,
    )
    return DomainGroupResponse.model_validate(result)


@mutation_router.put(
    "/workspaces/{workspace_id}/risk-profiles/{profile_key}",
    response_model=RiskProfileResponse,
)
async def configure_risk_profile(
    workspace_id: UUID,
    profile_key: str,
    body: RiskProfileRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> RiskProfileResponse:
    if profile_key != body.profile_key:
        raise ApiProblem(
            409,
            "risk_profile_key_mismatch",
            "Path and payload risk profile keys do not match",
        )
    role = await _manager_role(request, user, workspace_id)
    if body.risk_class in {"high_risk", "custom_tenant"} and role != "owner":
        raise ApiProblem(
            403,
            "risk_profile_owner_required",
            "High-risk and custom-tenant profiles require the owner",
        )
    profile_id = _resource_id("risk-profile", workspace_id, profile_key)
    payload = body.model_dump(
        mode="json",
        exclude={"confirmation", "expected_version"},
    )

    async def execute() -> dict[str, Any]:
        return await request.app.state.expansion_store.configure_risk_profile(
            profile_id=profile_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            expected_version=body.expected_version,
            confirmation=body.confirmation,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    audit_payload = body.model_dump(mode="json")
    audit_payload["confirmation"] = bool(body.confirmation)
    result = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="risk-profile-configure",
        payload=audit_payload,
        resource_type="workspace-risk-profile",
        resource_id=profile_id,
        actor_id=user.id,
        operation=execute,
    )
    return RiskProfileResponse.model_validate(result)


@ingest_router.post(
    "/workspaces/{workspace_id}/usage-events",
    response_model=UsageMeterResponse,
)
async def record_usage_event(
    workspace_id: UUID,
    body: UsageMeterRequest,
    request: Request,
    key: IdempotencyKey,
    usage_source: UsageSource,
    auth: Annotated[AuthContext, Depends(require_authenticated)],
) -> UsageMeterResponse:
    if auth.kind != "hmac":
        raise ApiProblem(
            403,
            "signed_usage_event_required",
            "A replay-safe signed usage event is required",
        )
    allowed_sources = (
        request.app.state.gateway_settings.attribution_privacy.allowed_source_keys
    )
    if usage_source not in allowed_sources:
        raise ApiProblem(
            403,
            "usage_source_denied",
            "Usage source is not allowed",
        )
    if usage_source != body.source_key:
        raise ApiProblem(
            409,
            "usage_source_mismatch",
            "Signed payload and usage source do not match",
        )
    raw_reference = body.source_reference.get_secret_value()
    if not valid_usage_source(raw_reference):
        raise ApiProblem(
            422,
            "usage_source_reference_invalid",
            "Usage source reference is invalid",
        )
    event_id = _resource_id(
        "usage-event",
        workspace_id,
        f"{body.source_key}\0{body.metric_key}\0{key}",
    )
    payload = body.model_dump(
        mode="json",
        exclude={"project_id", "source_key", "source_reference"},
    )
    payload["source_reference_hash"] = (
        request.app.state.attribution_privacy.usage_source_reference(
            raw_reference
        )
    )

    async def execute() -> dict[str, Any]:
        return await request.app.state.expansion_store.record_usage(
            event_id=event_id,
            workspace_id=workspace_id,
            project_id=body.project_id,
            actor_type="service",
            actor_id=body.source_key,
            idempotency_key=key,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="usage-event-record",
        payload=payload,
        resource_type="usage-meter-event",
        resource_id=event_id,
        actor_id=body.source_key,
        operation=execute,
    )
    return UsageMeterResponse.model_validate(result)


@mutation_router.post(
    "/workspaces/{workspace_id}/saas-hardening-assessments",
    response_model=SaaSHardeningAssessmentResponse,
)
async def assess_saas_hardening(
    workspace_id: UUID,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> SaaSHardeningAssessmentResponse:
    await _manager_role(request, user, workspace_id)
    assessment_id = _resource_id(
        "saas-hardening-assessment",
        workspace_id,
        key,
    )

    async def execute() -> dict[str, Any]:
        return await request.app.state.expansion_store.assess_saas_hardening(
            assessment_id=assessment_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            idempotency_key=key,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="saas-hardening-assess",
        payload={"public_launch_requested": False},
        resource_type="saas-hardening-assessment",
        resource_id=assessment_id,
        actor_id=user.id,
        operation=execute,
    )
    return SaaSHardeningAssessmentResponse.model_validate(result)
