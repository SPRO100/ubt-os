"""Аутентифицированные маршруты Project Brain и обучения Phase 4."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Header, Query, Request

from ubt_os.api.dependencies import (
    require_dashboard_session,
    require_project_brain_v4_enabled,
    require_trusted_origin,
)
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.api.project_brain_contracts import (
    ExperimentLearningRequest,
    ExperimentLearningResponse,
    KnowledgeItemCreateRequest,
    KnowledgeItemResponse,
    KnowledgeContextResponse,
    KnowledgeLessonPromotionRequest,
    KnowledgeLessonPromotionResponse,
    KnowledgeSearchResponse,
    KnowledgeSnapshotResponse,
    KnowledgeVerificationRequest,
    LearningRunRequest,
    LearningRunResponse,
    LearningSettingsRequest,
    LearningSettingsResponse,
)
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.supabase_auth import AuthenticatedUser

_BRAIN_NAMESPACE = UUID("6df77a44-4160-4d3d-a39c-ec1ddd576f11")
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
    dependencies=[Depends(require_project_brain_v4_enabled)],
)
mutation_router = APIRouter(
    dependencies=[
        Depends(require_project_brain_v4_enabled),
        Depends(require_trusted_origin),
    ],
)


def _resource_id(kind: str, parent: UUID, actor: str, key: str) -> UUID:
    return uuid5(_BRAIN_NAMESPACE, f"{kind}\0{parent}\0{actor}\0{key}")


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
            f"/api/v1/project-brain/{operation_name}"
            f"/workspaces/{workspace_id}/users/{user.id}"
            f"/resources/{resource_id}"
        ),
        key=key,
        payload=payload,
        operation=operation,
        event_type=f"project_brain.{operation_name}",
        actor_id=user.id,
        trace_id=trace_id_for(request),
        resource_type=resource_type,
        resource_id=str(resource_id),
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/knowledge",
    response_model=KnowledgeItemResponse,
)
async def record_knowledge(
    workspace_id: UUID,
    body: KnowledgeItemCreateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> KnowledgeItemResponse:
    role = await _role(request, user, workspace_id, write=True)
    if body.scope.value in {"GLOBAL", "NICHE"} and role != "owner":
        raise ApiProblem(
            403,
            "knowledge_reusable_scope_denied",
            "Reusable knowledge requires owner-approved promotion",
        )
    item_id = _resource_id("knowledge-item", workspace_id, user.id, key)
    source_id = _resource_id("knowledge-source", workspace_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.project_brain_store.record_item(
            item_id=item_id,
            source_id=source_id,
            workspace_id=workspace_id,
            project_id=body.project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json", exclude_none=True),
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="knowledge-record",
        payload=body.model_dump(mode="json"),
        resource_type="knowledge-item",
        resource_id=item_id,
        operation=execute,
    )
    return KnowledgeItemResponse.model_validate(result)


@mutation_router.post(
    "/workspaces/{workspace_id}/knowledge/{candidate_id}/verify",
    response_model=KnowledgeItemResponse,
)
async def verify_knowledge(
    workspace_id: UUID,
    candidate_id: UUID,
    body: KnowledgeVerificationRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> KnowledgeItemResponse:
    role = await _role(request, user, workspace_id, write=True)
    if role not in {"owner", "admin"}:
        raise ApiProblem(
            403,
            "knowledge_verification_denied",
            "Knowledge verification requires owner or admin",
        )
    verified_id = _resource_id("verified-knowledge", candidate_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.project_brain_store.verify_item(
            verified_item_id=verified_id,
            candidate_id=candidate_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            reason=body.reason,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="knowledge-verify",
        payload=body.model_dump(mode="json"),
        resource_type="knowledge-item",
        resource_id=verified_id,
        operation=execute,
    )
    return KnowledgeItemResponse.model_validate(result)


@read_router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/knowledge/search",
    response_model=KnowledgeSearchResponse,
)
async def search_knowledge(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    query: Annotated[str, Query(min_length=2, max_length=500)],
    include_stale: bool = False,
    include_sources: bool = True,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> KnowledgeSearchResponse:
    await _role(request, user, workspace_id, write=False)
    rows = await request.app.state.project_brain_store.search(
        workspace_id=workspace_id,
        project_id=project_id,
        auth_user_id=user.id,
        query=query.strip(),
        include_stale=include_stale,
        limit=limit,
        trace_id=trace_id_for(request),
    )
    if not include_sources:
        provenance = {
            "source_type",
            "source_reference",
            "source_title",
            "source_metadata",
        }
        rows = [{key: value for key, value in row.items() if key not in provenance} for row in rows]
    return KnowledgeSearchResponse(
        items=rows,
        sources_included=include_sources,
    )


@read_router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/knowledge/context",
    response_model=KnowledgeContextResponse,
)
async def knowledge_context(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    query: Annotated[str, Query(min_length=2, max_length=500)],
    language: Annotated[str | None, Query(max_length=20)] = None,
    geo: Annotated[str | None, Query(max_length=20)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> KnowledgeContextResponse:
    await _role(request, user, workspace_id, write=False)
    result = await request.app.state.project_brain_store.retrieve_context(
        workspace_id=workspace_id,
        project_id=project_id,
        auth_user_id=user.id,
        query=query.strip(),
        language=language,
        geo=geo,
        limit=limit,
        trace_id=trace_id_for(request),
    )
    return KnowledgeContextResponse.model_validate(result)


@mutation_router.post(
    "/workspaces/{workspace_id}/knowledge/lessons/promote",
    response_model=KnowledgeLessonPromotionResponse,
)
async def promote_lesson(
    workspace_id: UUID,
    body: KnowledgeLessonPromotionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> KnowledgeLessonPromotionResponse:
    role = await _role(request, user, workspace_id, write=True)
    if role != "owner":
        raise ApiProblem(
            403,
            "knowledge_lesson_promotion_denied",
            "Reusable lesson promotion requires owner approval",
        )
    promotion_id = _resource_id("knowledge-lesson-promotion", workspace_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.project_brain_store.promote_lesson(
            promotion_id=promotion_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json"),
            idempotency_key=key,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="knowledge-lesson-promote",
        payload=body.model_dump(mode="json"),
        resource_type="knowledge-lesson-promotion",
        resource_id=promotion_id,
        operation=execute,
    )
    return KnowledgeLessonPromotionResponse.model_validate(result)


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/knowledge/passport",
    response_model=KnowledgeSnapshotResponse,
)
async def create_passport(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> KnowledgeSnapshotResponse:
    await _role(request, user, workspace_id, write=True)
    snapshot_id = _resource_id("niche-passport", project_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.project_brain_store.bootstrap(
            snapshot_id=snapshot_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="passport-create",
        payload={"project_id": str(project_id)},
        resource_type="knowledge-snapshot",
        resource_id=snapshot_id,
        operation=execute,
    )
    return KnowledgeSnapshotResponse.model_validate(result)


@read_router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/knowledge/passport",
    response_model=KnowledgeSnapshotResponse,
)
async def latest_passport(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> KnowledgeSnapshotResponse:
    await _role(request, user, workspace_id, write=False)
    result = await request.app.state.project_brain_store.latest_passport(
        workspace_id=workspace_id,
        project_id=project_id,
        trace_id=trace_id_for(request),
    )
    if result is None:
        raise ApiProblem(404, "niche_passport_not_found", "Niche passport not found")
    return KnowledgeSnapshotResponse.model_validate(result)


@mutation_router.put(
    "/workspaces/{workspace_id}/knowledge/learning-settings",
    response_model=LearningSettingsResponse,
)
async def update_learning_settings(
    workspace_id: UUID,
    body: LearningSettingsRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> LearningSettingsResponse:
    role = await _role(request, user, workspace_id, write=True)
    if role not in {"owner", "admin"}:
        raise ApiProblem(
            403,
            "learning_settings_denied",
            "Learning settings require owner or admin",
        )
    resource_id = _resource_id("learning-settings", workspace_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.project_brain_store.update_learning_settings(
            workspace_id=workspace_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json"),
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="learning-settings-update",
        payload=body.model_dump(mode="json"),
        resource_type="learning-settings",
        resource_id=resource_id,
        operation=execute,
    )
    return LearningSettingsResponse.model_validate(result)


@read_router.get(
    "/workspaces/{workspace_id}/knowledge/learning-settings",
    response_model=LearningSettingsResponse,
)
async def get_learning_settings(
    workspace_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> LearningSettingsResponse:
    await _role(request, user, workspace_id, write=False)
    result = await request.app.state.project_brain_store.get_learning_settings(
        workspace_id=workspace_id,
        trace_id=trace_id_for(request),
    )
    if result is None:
        raise ApiProblem(
            404,
            "learning_settings_not_found",
            "Learning settings are not configured",
        )
    return LearningSettingsResponse.model_validate(result)


@mutation_router.post(
    "/workspaces/{workspace_id}/knowledge/learning-runs",
    response_model=LearningRunResponse,
)
async def schedule_learning_run(
    workspace_id: UUID,
    body: LearningRunRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> LearningRunResponse:
    await _role(request, user, workspace_id, write=True)
    run_id = _resource_id("learning-run", workspace_id, user.id, key)
    job_id = _resource_id("learning-job", run_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.project_brain_store.schedule_run(
            run_id=run_id,
            job_id=job_id,
            workspace_id=workspace_id,
            project_id=body.project_id,
            auth_user_id=user.id,
            idempotency_key=str(run_id),
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="learning-run-schedule",
        payload=body.model_dump(mode="json"),
        resource_type="learning-run",
        resource_id=run_id,
        operation=execute,
    )
    return LearningRunResponse.model_validate(result)


@read_router.get(
    "/workspaces/{workspace_id}/knowledge/learning-runs/{run_id}",
    response_model=LearningRunResponse,
)
async def get_learning_run(
    workspace_id: UUID,
    run_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> LearningRunResponse:
    await _role(request, user, workspace_id, write=False)
    result = await request.app.state.project_brain_store.get_run(
        run_id=run_id,
        workspace_id=workspace_id,
        trace_id=trace_id_for(request),
    )
    if result is None:
        raise ApiProblem(404, "learning_run_not_found", "Learning run not found")
    return LearningRunResponse.model_validate(result)


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/knowledge/experiments",
    response_model=ExperimentLearningResponse,
)
async def record_experiment_learning(
    workspace_id: UUID,
    project_id: UUID,
    body: ExperimentLearningRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ExperimentLearningResponse:
    await _role(request, user, workspace_id, write=True)
    event_id = _resource_id("experiment-learning", project_id, user.id, key)
    source_id = _resource_id("experiment-source", event_id, user.id, key)
    item_id = _resource_id("experiment-item", event_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.project_brain_store.record_experiment_learning(
            event_id=event_id,
            source_id=source_id,
            item_id=item_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=body.model_dump(mode="json"),
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="experiment-record",
        payload=body.model_dump(mode="json"),
        resource_type="experiment-learning",
        resource_id=event_id,
        operation=execute,
    )
    return ExperimentLearningResponse.model_validate(result)
