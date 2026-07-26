"""Аутентифицированные маршруты канонического Content 3.0 Phase 5."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Header, Request

from ubt_os.api.content_v3_contracts import (
    AccountEditionRequest,
    BrandProfileRequest,
    ClaimEvidenceRequest,
    ClaimRequest,
    ContentBlueprintRequest,
    ContentCostRequest,
    ContentLineageResponse,
    ContentResourceResponse,
    CreativeRevisionRequest,
    ExperimentRequest,
    ExperimentResultRequest,
    ExperimentVariantRequest,
    MasterCreativeRequest,
    PersonaProfileRequest,
    PlatformVariantRequest,
)
from ubt_os.api.dependencies import (
    require_content_v3_enabled,
    require_dashboard_session,
    require_trusted_origin,
)
from ubt_os.api.errors import trace_id_for
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.supabase_auth import AuthenticatedUser

_CONTENT_NAMESPACE = UUID("885e3c19-dcee-46bf-b81d-d08a6a547ddd")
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
    dependencies=[Depends(require_content_v3_enabled)],
)
mutation_router = APIRouter(
    dependencies=[
        Depends(require_content_v3_enabled),
        Depends(require_trusted_origin),
    ],
)


def _resource_id(kind: str, parent: UUID, actor: str, key: str) -> UUID:
    return uuid5(_CONTENT_NAMESPACE, f"{kind}\0{parent}\0{actor}\0{key}")


async def _role(
    request: Request,
    user: AuthenticatedUser,
    workspace_id: UUID,
    *,
    write: bool,
) -> str:
    return await request.app.state.domain_store.require_workspace_role(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
        write=write,
    )


async def _mutate(
    *,
    request: Request,
    user: AuthenticatedUser,
    workspace_id: UUID,
    key: str,
    operation_name: str,
    payload: dict[str, Any],
    resource_type: str,
    resource_id: UUID,
    operation: Mutation,
) -> dict[str, Any]:
    return await execute_audited_idempotent(
        writer=request.app.state.security_audit_writer,
        idempotency_store=request.app.state.idempotency_store,
        route=(
            f"/api/v1/content-v3/{operation_name}"
            f"/workspaces/{workspace_id}/users/{user.id}"
            f"/resources/{resource_id}"
        ),
        key=key,
        payload=payload,
        operation=operation,
        event_type=f"content_v3.{operation_name}",
        actor_id=user.id,
        trace_id=trace_id_for(request),
        resource_type=resource_type,
        resource_id=str(resource_id),
    )


def _response(
    *,
    resource_type: str,
    resource_id: UUID,
    workspace_id: UUID,
    project_id: UUID,
    data: dict[str, Any],
) -> ContentResourceResponse:
    return ContentResourceResponse(
        resource_type=resource_type,
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/brand-profiles",
    response_model=ContentResourceResponse,
)
async def create_brand_profile(
    workspace_id: UUID,
    project_id: UUID,
    body: BrandProfileRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("brand-profile", project_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.create_brand_profile(
            profile_id=resource_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json", exclude_none=True),
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="brand-profile-create",
        payload=body.model_dump(mode="json"),
        resource_type="brand-profile",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="brand-profile",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/persona-profiles",
    response_model=ContentResourceResponse,
)
async def create_persona_profile(
    workspace_id: UUID,
    project_id: UUID,
    body: PersonaProfileRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("persona-profile", project_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.create_persona_profile(
            profile_id=resource_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json", exclude_none=True),
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="persona-profile-create",
        payload=body.model_dump(mode="json"),
        resource_type="persona-profile",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="persona-profile",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/claims",
    response_model=ContentResourceResponse,
)
async def create_claim(
    workspace_id: UUID,
    project_id: UUID,
    body: ClaimRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("claim", project_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.create_claim(
            claim_id=resource_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json", exclude_none=True),
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="claim-create",
        payload=body.model_dump(mode="json"),
        resource_type="claim",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="claim",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/claims/{claim_id}/evidence",
    response_model=ContentResourceResponse,
)
async def add_claim_evidence(
    workspace_id: UUID,
    project_id: UUID,
    claim_id: UUID,
    body: ClaimEvidenceRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("claim-evidence", claim_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.add_claim_evidence(
            evidence_id=resource_id,
            claim_id=claim_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json", exclude_none=True),
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="claim-evidence-add",
        payload=body.model_dump(mode="json"),
        resource_type="claim-evidence",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="claim-evidence",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/blueprints",
    response_model=ContentResourceResponse,
)
async def create_blueprint(
    workspace_id: UUID,
    project_id: UUID,
    body: ContentBlueprintRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("content-blueprint", project_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.create_blueprint(
            blueprint_id=resource_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json", exclude_none=True),
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="blueprint-create",
        payload=body.model_dump(mode="json"),
        resource_type="content-blueprint",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="content-blueprint",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/masters",
    response_model=ContentResourceResponse,
)
async def create_master(
    workspace_id: UUID,
    project_id: UUID,
    body: MasterCreativeRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("master-creative", body.blueprint_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.create_master(
            master_id=resource_id,
            blueprint_id=body.blueprint_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json", exclude={"blueprint_id"}),
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="master-create",
        payload=body.model_dump(mode="json"),
        resource_type="master-creative",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="master-creative",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/masters/{master_id}/revisions",
    response_model=ContentResourceResponse,
)
async def append_revision(
    workspace_id: UUID,
    project_id: UUID,
    master_id: UUID,
    body: CreativeRevisionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("creative-revision", master_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.append_revision(
            revision_id=resource_id,
            master_id=master_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json", exclude_none=True),
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="revision-append",
        payload=body.model_dump(mode="json"),
        resource_type="creative-revision",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="creative-revision",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/revisions/{revision_id}/platform-variants",
    response_model=ContentResourceResponse,
)
async def create_platform_variant(
    workspace_id: UUID,
    project_id: UUID,
    revision_id: UUID,
    body: PlatformVariantRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("platform-variant", revision_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.create_platform_variant(
            variant_id=resource_id,
            revision_id=revision_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json", exclude_none=True),
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="platform-variant-create",
        payload=body.model_dump(mode="json"),
        resource_type="platform-variant",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="platform-variant",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/platform-variants/{variant_id}/account-editions",
    response_model=ContentResourceResponse,
)
async def create_account_edition(
    workspace_id: UUID,
    project_id: UUID,
    variant_id: UUID,
    body: AccountEditionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("account-edition", variant_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.create_account_edition(
            edition_id=resource_id,
            variant_id=variant_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json"),
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="account-edition-create",
        payload=body.model_dump(mode="json"),
        resource_type="account-edition",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="account-edition",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/experiments",
    response_model=ContentResourceResponse,
)
async def create_experiment(
    workspace_id: UUID,
    project_id: UUID,
    body: ExperimentRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id(
        "content-experiment",
        body.master_creative_id,
        user.id,
        key,
    )

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.create_experiment(
            experiment_id=resource_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json", exclude_none=True),
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="experiment-create",
        payload=body.model_dump(mode="json"),
        resource_type="content-experiment",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="content-experiment",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/experiments/{experiment_id}/variants",
    response_model=ContentResourceResponse,
)
async def add_experiment_variant(
    workspace_id: UUID,
    project_id: UUID,
    experiment_id: UUID,
    body: ExperimentVariantRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id(
        "experiment-variant",
        experiment_id,
        user.id,
        key,
    )

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.add_experiment_variant(
            variant_id=resource_id,
            experiment_id=experiment_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json"),
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="experiment-variant-add",
        payload=body.model_dump(mode="json"),
        resource_type="experiment-variant",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="experiment-variant",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/experiments/{experiment_id}/result",
    response_model=ContentResourceResponse,
)
async def record_experiment_result(
    workspace_id: UUID,
    project_id: UUID,
    experiment_id: UUID,
    body: ExperimentResultRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id(
        "experiment-result",
        experiment_id,
        user.id,
        key,
    )

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.record_experiment_result(
            result_id=resource_id,
            experiment_id=experiment_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json"),
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="experiment-result-record",
        payload=body.model_dump(mode="json"),
        resource_type="experiment-result",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="experiment-result",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/content/cost-events",
    response_model=ContentResourceResponse,
)
async def record_content_cost(
    workspace_id: UUID,
    project_id: UUID,
    body: ContentCostRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("content-cost", body.entity_id, user.id, key)
    payload = body.model_dump(mode="json", exclude_none=True)
    payload["idempotency_key"] = str(resource_id)

    async def execute() -> dict[str, Any]:
        return await request.app.state.content_v3_store.record_cost(
            event_id=resource_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="cost-record",
        payload=body.model_dump(mode="json"),
        resource_type="content-cost",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="content-cost",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@read_router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/content/masters/{master_id}/lineage",
    response_model=ContentLineageResponse,
)
async def get_master_lineage(
    workspace_id: UUID,
    project_id: UUID,
    master_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ContentLineageResponse:
    await _role(request, user, workspace_id, write=False)
    data = await request.app.state.content_v3_store.lineage(
        master_id=master_id,
        workspace_id=workspace_id,
        project_id=project_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
    )
    return ContentLineageResponse.model_validate(data)
