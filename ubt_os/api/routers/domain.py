"""Authenticated Phase 2 workspace/project domain API."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Header, Request

from ubt_os.api.dependencies import (
    require_dashboard_session,
    require_domain_v2_enabled,
    require_trusted_origin,
)
from ubt_os.api.domain_contracts import (
    CampaignCreateRequest,
    DomainMutationResponse,
    MarketCreateRequest,
    OfferCreateRequest,
    PolicyVersionCreateRequest,
    ProjectCreateRequest,
    SourceCreateRequest,
    WorkspaceCreateRequest,
    WorkspaceResponse,
)
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.supabase_auth import AuthenticatedUser

_DOMAIN_NAMESPACE = UUID("8f43f0d1-3987-4d32-8f05-c815a5a8e5d0")
IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=200,
        pattern=r"^[A-Za-z0-9._:-]+$",
    ),
]
Mutation = Callable[[], Awaitable[dict[str, Any]]]

read_router = APIRouter(
    dependencies=[Depends(require_domain_v2_enabled)],
)
mutation_router = APIRouter(
    dependencies=[
        Depends(require_domain_v2_enabled),
        Depends(require_trusted_origin),
    ],
)


def _resource_id(
    resource_type: str,
    *,
    actor_id: str,
    idempotency_key: str,
    parent_id: UUID | None = None,
) -> UUID:
    return uuid5(
        _DOMAIN_NAMESPACE,
        "\0".join(
            (
                resource_type,
                str(parent_id or ""),
                actor_id,
                idempotency_key,
            )
        ),
    )


async def _require_write(
    request: Request,
    user: AuthenticatedUser,
    workspace_id: UUID,
) -> None:
    await request.app.state.domain_store.require_workspace_role(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
        write=True,
    )


async def _execute_mutation(
    *,
    request: Request,
    user: AuthenticatedUser,
    key: str,
    operation_name: str,
    payload: dict[str, Any],
    resource_type: str,
    resource_id: UUID,
    workspace_id: UUID,
    operation: Mutation,
) -> DomainMutationResponse:
    result = await execute_audited_idempotent(
        writer=request.app.state.security_audit_writer,
        idempotency_store=request.app.state.idempotency_store,
        route=(
            f"/api/v1/domain/{operation_name}"
            f"/workspaces/{workspace_id}/users/{user.id}"
        ),
        key=key,
        payload=payload,
        operation=operation,
        event_type=f"domain.{operation_name}",
        actor_id=user.id,
        trace_id=trace_id_for(request),
        resource_type=resource_type,
        resource_id=str(resource_id),
    )
    return DomainMutationResponse.model_validate(result)


@mutation_router.post(
    "/workspaces",
    response_model=DomainMutationResponse,
    summary="Create one canonical workspace and owner membership",
)
async def create_workspace(
    body: WorkspaceCreateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DomainMutationResponse:
    workspace_id = _resource_id(
        "workspace",
        actor_id=user.id,
        idempotency_key=key,
    )
    payload = body.model_dump(mode="json")

    async def execute() -> dict[str, Any]:
        await request.app.state.domain_store.create_workspace(
            workspace_id=workspace_id,
            owner_auth_user_id=user.id,
            slug=body.slug,
            name=body.name,
            trace_id=trace_id_for(request),
        )
        return {
            "status": "ok",
            "resource_type": "workspace",
            "resource_id": str(workspace_id),
            "workspace_id": str(workspace_id),
        }

    return await _execute_mutation(
        request=request,
        user=user,
        key=key,
        operation_name="workspace-create",
        payload=payload,
        resource_type="workspace",
        resource_id=workspace_id,
        workspace_id=workspace_id,
        operation=execute,
    )


@read_router.get(
    "/workspaces/{workspace_id}",
    response_model=WorkspaceResponse,
    summary="Read one workspace through the membership boundary",
)
async def get_workspace(
    workspace_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> WorkspaceResponse:
    role = await request.app.state.domain_store.require_workspace_role(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
        write=False,
    )
    row = await request.app.state.domain_store.get_workspace(
        workspace_id=workspace_id,
        trace_id=trace_id_for(request),
    )
    return WorkspaceResponse.model_validate({**row, "role": role})


@mutation_router.post(
    "/workspaces/{workspace_id}/projects",
    response_model=DomainMutationResponse,
    summary="Create a project with immutable initial policy",
)
async def create_project(
    workspace_id: UUID,
    body: ProjectCreateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DomainMutationResponse:
    await _require_write(request, user, workspace_id)
    project_id = _resource_id(
        "project",
        actor_id=user.id,
        idempotency_key=key,
        parent_id=workspace_id,
    )
    policy_id = uuid5(_DOMAIN_NAMESPACE, f"policy\0{project_id}")
    policy_version_id = uuid5(
        _DOMAIN_NAMESPACE,
        f"policy-version\0{project_id}\0version-1",
    )
    payload = body.model_dump(mode="json")

    async def execute() -> dict[str, Any]:
        await request.app.state.domain_store.create_project(
            project_id=project_id,
            workspace_id=workspace_id,
            policy_id=policy_id,
            policy_version_id=policy_version_id,
            auth_user_id=user.id,
            slug=body.slug,
            name=body.name,
            description=body.description,
            policy_content=body.initial_policy.model_dump(mode="json"),
            policy_reason=body.policy_reason,
            trace_id=trace_id_for(request),
        )
        return {
            "status": "ok",
            "resource_type": "project",
            "resource_id": str(project_id),
            "workspace_id": str(workspace_id),
            "version": 1,
        }

    return await _execute_mutation(
        request=request,
        user=user,
        key=key,
        operation_name="project-create",
        payload=payload,
        resource_type="project",
        resource_id=project_id,
        workspace_id=workspace_id,
        operation=execute,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/markets",
    response_model=DomainMutationResponse,
    summary="Create one localized project market",
)
async def create_market(
    workspace_id: UUID,
    project_id: UUID,
    body: MarketCreateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DomainMutationResponse:
    await _require_write(request, user, workspace_id)
    market_id = _resource_id(
        "market",
        actor_id=user.id,
        idempotency_key=key,
        parent_id=project_id,
    )
    payload = body.model_dump(mode="json")

    async def execute() -> dict[str, Any]:
        await request.app.state.domain_store.create_row(
            table="markets",
            row={
                "id": str(market_id),
                "workspace_id": str(workspace_id),
                "project_id": str(project_id),
                **payload,
            },
            trace_id=trace_id_for(request),
        )
        return {
            "status": "ok",
            "resource_type": "market",
            "resource_id": str(market_id),
            "workspace_id": str(workspace_id),
        }

    return await _execute_mutation(
        request=request,
        user=user,
        key=key,
        operation_name="market-create",
        payload={"project_id": str(project_id), **payload},
        resource_type="market",
        resource_id=market_id,
        workspace_id=workspace_id,
        operation=execute,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/sources",
    response_model=DomainMutationResponse,
    summary="Create one result source",
)
async def create_source(
    workspace_id: UUID,
    body: SourceCreateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DomainMutationResponse:
    await _require_write(request, user, workspace_id)
    source_id = _resource_id(
        "source",
        actor_id=user.id,
        idempotency_key=key,
        parent_id=workspace_id,
    )
    payload = body.model_dump(mode="json", exclude_none=True)

    async def execute() -> dict[str, Any]:
        await request.app.state.domain_store.create_row(
            table="sources",
            row={
                "id": str(source_id),
                "workspace_id": str(workspace_id),
                **payload,
            },
            trace_id=trace_id_for(request),
        )
        return {
            "status": "ok",
            "resource_type": "source",
            "resource_id": str(source_id),
            "workspace_id": str(workspace_id),
        }

    return await _execute_mutation(
        request=request,
        user=user,
        key=key,
        operation_name="source-create",
        payload=payload,
        resource_type="source",
        resource_id=source_id,
        workspace_id=workspace_id,
        operation=execute,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/offers",
    response_model=DomainMutationResponse,
    summary="Create one project offer",
)
async def create_offer(
    workspace_id: UUID,
    body: OfferCreateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DomainMutationResponse:
    await _require_write(request, user, workspace_id)
    offer_id = _resource_id(
        "offer",
        actor_id=user.id,
        idempotency_key=key,
        parent_id=body.project_id,
    )
    payload = body.model_dump(mode="json", exclude_none=True)

    async def execute() -> dict[str, Any]:
        await request.app.state.domain_store.create_row(
            table="offers",
            row={
                "id": str(offer_id),
                "workspace_id": str(workspace_id),
                **payload,
            },
            trace_id=trace_id_for(request),
        )
        return {
            "status": "ok",
            "resource_type": "offer",
            "resource_id": str(offer_id),
            "workspace_id": str(workspace_id),
        }

    return await _execute_mutation(
        request=request,
        user=user,
        key=key,
        operation_name="offer-create",
        payload=payload,
        resource_type="offer",
        resource_id=offer_id,
        workspace_id=workspace_id,
        operation=execute,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/campaigns",
    response_model=DomainMutationResponse,
    summary="Create one measurable campaign",
)
async def create_campaign(
    workspace_id: UUID,
    body: CampaignCreateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DomainMutationResponse:
    await _require_write(request, user, workspace_id)
    campaign_id = _resource_id(
        "campaign",
        actor_id=user.id,
        idempotency_key=key,
        parent_id=body.project_id,
    )
    payload = body.model_dump(mode="json", exclude_none=True)

    async def execute() -> dict[str, Any]:
        await request.app.state.domain_store.create_row(
            table="campaigns",
            row={
                "id": str(campaign_id),
                "workspace_id": str(workspace_id),
                **payload,
            },
            trace_id=trace_id_for(request),
        )
        return {
            "status": "ok",
            "resource_type": "campaign",
            "resource_id": str(campaign_id),
            "workspace_id": str(workspace_id),
        }

    return await _execute_mutation(
        request=request,
        user=user,
        key=key,
        operation_name="campaign-create",
        payload=payload,
        resource_type="campaign",
        resource_id=campaign_id,
        workspace_id=workspace_id,
        operation=execute,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/policy/versions",
    response_model=DomainMutationResponse,
    summary="Append an immutable project policy version",
)
async def append_policy_version(
    workspace_id: UUID,
    project_id: UUID,
    body: PolicyVersionCreateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DomainMutationResponse:
    await _require_write(request, user, workspace_id)
    policy_version_id = _resource_id(
        "policy-version",
        actor_id=user.id,
        idempotency_key=key,
        parent_id=project_id,
    )
    payload = body.model_dump(mode="json")

    async def execute() -> dict[str, Any]:
        row = await request.app.state.domain_store.append_policy_version(
            policy_version_id=policy_version_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            content=body.content.model_dump(mode="json"),
            reason=body.reason,
            applies_to_existing_actions=body.applies_to_existing_actions,
            trace_id=trace_id_for(request),
        )
        version = row.get("version")
        if not isinstance(version, int) or version < 1:
            raise ApiProblem(
                502,
                "domain_invalid_response",
                "Domain service returned an invalid response",
            )
        return {
            "status": "ok",
            "resource_type": "policy_version",
            "resource_id": str(policy_version_id),
            "workspace_id": str(workspace_id),
            "version": version,
        }

    return await _execute_mutation(
        request=request,
        user=user,
        key=key,
        operation_name="policy-version-create",
        payload={"project_id": str(project_id), **payload},
        resource_type="policy-version",
        resource_id=policy_version_id,
        workspace_id=workspace_id,
        operation=execute,
    )
