"""Canonical internal HTTP handlers for the provider-neutral media ports.

The handlers only authorize and dispatch to already-defined Core ports.  The
composition root intentionally registers no providers by default, so an
unconfigured runtime returns ``provider_unavailable`` rather than fabricating
success or making an outbound call.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Header, Query, Request

from ubt_os.api.dependencies import (
    require_content_v3_enabled,
    require_dashboard_session,
    require_trusted_origin,
)
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.api.media_contracts import (
    CleanupRequest,
    MediaDispatchResponse,
    MediaOperationAttempt,
    MediaOperationItem,
    MediaOperationsResponse,
    MediaTextRequest,
    SourceArtifactRequest,
    StorageRefRequest,
    UniqualizeRequest,
    VideoStockRequest,
)
from ubt_os.core.content_production_core import (
    ContentArtifact,
    ContentErrorCode,
    ContentProductionError,
    LineageStage,
    ModerationStatus,
    VideoGenerationRequest,
)
from ubt_os.core.media_route_parity import (
    AccountEditionTarget,
    MediaProviders,
    MediaScope,
    ScopedStorageRef,
    derive_account_editions,
    dispatch_caption,
    dispatch_tts,
    dispatch_video_cleanup_expired,
    dispatch_video_delete,
    dispatch_video_stock,
)
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.media_operations import MediaOperationStore
from ubt_os.services.supabase_auth import AuthenticatedUser

IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=200,
        pattern=r"^[A-Za-z0-9._:-]+$",
    ),
]

router = APIRouter(dependencies=[Depends(require_content_v3_enabled)])
_MEDIA_NAMESPACE = UUID("49fd1192-c6ea-4f89-a7d7-d3870b7f6c86")


async def _scope(request: Request, user: AuthenticatedUser, workspace_id: UUID, project_id: UUID, *, write: bool = True) -> None:
    await request.app.state.domain_store.require_workspace_role(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
        write=write,
    )
    checker = getattr(request.app.state.domain_store, "require_project_scope", None)
    if checker is None:
        raise ApiProblem(503, "project_scope_unavailable", "Project scope verification is unavailable")
    await checker(workspace_id=workspace_id, project_id=project_id, trace_id=trace_id_for(request))


def _providers(request: Request) -> MediaProviders:
    return getattr(request.app.state, "media_providers", MediaProviders())


def _operation_store(request: Request) -> MediaOperationStore:
    return request.app.state.media_operation_store


def _safe_content_error(exc: ContentProductionError) -> ApiProblem:
    if exc.code in {ContentErrorCode.UNKNOWN_PROVIDER, ContentErrorCode.PROVIDER_UNAVAILABLE}:
        return ApiProblem(503, "provider_unavailable", "Media provider is unavailable")
    if exc.code == ContentErrorCode.DUPLICATE_JOB:
        return ApiProblem(409, "duplicate_job", "Media request is already recorded")
    return ApiProblem(422, str(exc.code), "Media request is invalid")


async def _dispatch(
    *, request: Request, user: AuthenticatedUser, workspace_id: UUID, project_id: UUID,
    key: str, route: str, subproject_id: str, payload: dict[str, Any], operation_name: str,
    operation: Any,
) -> MediaDispatchResponse:
    http_route = {
        "/caption": "/media/caption",
        "/tts": "/media/tts",
        "/video/stock": "/media/video/stock",
        "/video/uniqualize": "/media/video/uniqualize",
        "/video/delete": "/media/video/delete",
        "/video/cleanup-expired": "/media/video/cleanup-expired",
    }[route]
    resource_id = uuid5(_MEDIA_NAMESPACE, f"{route}\0{workspace_id}\0{project_id}\0{key}")
    store = _operation_store(request)
    try:
        operation_record = await store.create(
            operation_id=resource_id,
            workspace_id=workspace_id,
            project_id=project_id,
            subproject_id=subproject_id,
            operation_type=operation_name,
            idempotency_key=key,
            payload=payload,
            actor_id=user.id,
            trace_id=trace_id_for(request),
        )
    except ApiProblem:
        raise
    except Exception:
        raise ApiProblem(503, "media_registry_unavailable", "Media operation registry is unavailable") from None
    operation_id = UUID(str(operation_record.get("operation_id", resource_id)))
    current_status = str(operation_record.get("status", "queued"))
    if operation_record.get("replayed") and current_status in {"succeeded", "failed", "cancelled", "unavailable"}:
        existing = await store.get(
            workspace_id=workspace_id, project_id=project_id, operation_id=operation_id,
            trace_id=trace_id_for(request),
        )
        if existing is None:
            raise ApiProblem(503, "media_registry_unavailable", "Media operation registry is unavailable")
        return _dispatch_response(existing, route=route, subproject_id=subproject_id, key=key)
    try:
        await store.transition(
            operation_id=operation_id, workspace_id=workspace_id,
            project_id=project_id,
            expected_status=current_status, next_status="running", trace_id=trace_id_for(request),
        )
    except ApiProblem:
        raise
    except Exception:
        raise ApiProblem(503, "media_registry_unavailable", "Media operation registry is unavailable") from None
    try:
        result = await execute_audited_idempotent(
            writer=request.app.state.security_audit_writer,
            idempotency_store=request.app.state.idempotency_store,
            route=f"/api/v1/workspaces/{workspace_id}/projects/{project_id}{http_route}",
            key=key,
            payload=payload,
            operation=operation,
            event_type=f"media.{operation_name}",
            actor_id=user.id,
            trace_id=trace_id_for(request),
            resource_type="media_operation",
            resource_id=str(resource_id),
        )
    except ContentProductionError as exc:
        await _record_terminal(
            store, operation_id, workspace_id, "running", "unavailable", trace_id_for(request),
            project_id=project_id,
            error_code=str(exc.code), error_summary="Media provider is unavailable",
        )
        raise _safe_content_error(exc) from None
    except ApiProblem as exc:
        try:
            await _record_terminal(
                store, operation_id, workspace_id, "running", "unavailable", trace_id_for(request),
                project_id=project_id, error_code=exc.code, error_summary="Media operation could not be completed",
            )
        except ApiProblem:
            pass
        raise
    except Exception:
        await _record_terminal(
            store, operation_id, workspace_id, "running", "unavailable", trace_id_for(request),
            project_id=project_id,
            error_code="provider_unavailable", error_summary="Media provider is unavailable",
        )
        raise ApiProblem(503, "provider_unavailable", "Media provider is unavailable") from None
    await _record_terminal(
        store, operation_id, workspace_id, "running", "succeeded", trace_id_for(request),
        project_id=project_id, result=result,
    )
    return MediaDispatchResponse(
        operation_id=str(operation_id),
        route=route,
        status="completed" if route in {"/video/uniqualize", "/video/delete", "/video/cleanup-expired"} else "accepted",
        workspace_id=str(workspace_id),
        project_id=str(project_id),
        subproject_id=subproject_id,
        idempotency_key=key,
        result=result,
    )


async def _record_terminal(
    store: MediaOperationStore, operation_id: UUID, workspace_id: UUID, expected_status: str,
    next_status: str, trace_id: str, *, project_id: UUID, result: dict[str, Any] | None = None,
    error_code: str | None = None, error_summary: str | None = None,
) -> None:
    try:
        await store.transition(
            operation_id=operation_id, workspace_id=workspace_id,
            project_id=project_id,
            expected_status=expected_status, next_status=next_status, trace_id=trace_id,
            result=result, error_code=error_code, error_summary=error_summary,
        )
    except Exception:
        # A failed terminal write must not turn a provider failure into a false success.
        raise ApiProblem(503, "media_registry_unavailable", "Media operation registry is unavailable") from None


def _dispatch_response(row: dict[str, Any], *, route: str, subproject_id: str, key: str) -> MediaDispatchResponse:
    status = str(row.get("status", "unavailable"))
    if status == "unavailable":
        raise ApiProblem(503, "provider_unavailable", "Media provider is unavailable")
    if status == "failed":
        raise ApiProblem(422, str(row.get("error_code") or "media_operation_failed"), "Media operation previously failed")
    if status == "cancelled":
        raise ApiProblem(409, "media_operation_cancelled", "Media operation was cancelled")
    response_status: Literal["accepted", "completed"] = (
        "completed"
        if route in {"/video/uniqualize", "/video/delete", "/video/cleanup-expired"}
        else "accepted"
    )
    return MediaDispatchResponse(
        operation_id=str(row["id"]), route=route,
        status=response_status,
        workspace_id=str(row["workspace_id"]), project_id=str(row["project_id"]),
        subproject_id=subproject_id, idempotency_key=key, result=row.get("result") or {},
    )


def _operation_item(row: dict[str, Any]) -> MediaOperationItem:
    provider = None
    if row.get("provider_key") or row.get("provider_job_id"):
        provider = {key: str(value) for key, value in (("key", row.get("provider_key")), ("job_id", row.get("provider_job_id"))) if value}
    error = None
    if row.get("error_code"):
        error = {"code": row["error_code"], "summary": row.get("error_summary"), "retryable": row["status"] in {"retry_wait", "unavailable"}}
    attempts = [MediaOperationAttempt(
        attempt_id=str(attempt["id"]), attempt_no=int(attempt["attempt_no"]), status=attempt["status"],
        started_at=str(attempt["started_at"]), ended_at=str(attempt["ended_at"]) if attempt.get("ended_at") else None,
        error_code=attempt.get("error_code"), error_summary=attempt.get("error_summary"),
    ) for attempt in row.get("attempts", [])]
    return MediaOperationItem(
        operation_id=str(row["id"]), operation_type=row["operation_type"], status=row["status"],
        workspace_id=str(row["workspace_id"]), project_id=str(row["project_id"]),
        subproject_id=row["subproject_id"], idempotency_key=row["idempotency_key"], provider=provider,
        result=row.get("result"), error=error, lineage=None,
        audit={
            "actor_id": row.get("created_by_id"),
            "occurred_at": str(row["created_at"]),
            "source": "media_operations.created_by",
            "security_event_linked": False,
        },
        attempts_count=int(row.get("attempts_count", 0)), attempts=attempts,
        created_at=str(row["created_at"]), updated_at=str(row["updated_at"]),
        completed_at=str(row["completed_at"]) if row.get("completed_at") else None,
    )


@router.get("/workspaces/{workspace_id}/projects/{project_id}/media-operations", response_model=MediaOperationsResponse)
async def list_media_operations(
    workspace_id: UUID, project_id: UUID, request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> MediaOperationsResponse:
    await _scope(request, user, workspace_id, project_id, write=False)
    try:
        rows = await _operation_store(request).list(
            workspace_id=workspace_id, project_id=project_id, trace_id=trace_id_for(request), limit=limit,
        )
    except Exception:
        return MediaOperationsResponse(
            status="unavailable", workspace_id=str(workspace_id), project_id=str(project_id),
            unavailable_reason="media_registry_unavailable", freshness={"complete": False},
        )
    items = [_operation_item(row) for row in rows]
    capped = len(items) >= limit
    return MediaOperationsResponse(
        status="partial" if capped else ("ready" if items else "empty"),
        workspace_id=str(workspace_id), project_id=str(project_id), items=items,
        freshness={"complete": not capped, "limit": limit},
    )


@router.get("/workspaces/{workspace_id}/projects/{project_id}/media-operations/{operation_id}", response_model=MediaOperationItem)
async def get_media_operation(
    workspace_id: UUID, project_id: UUID, operation_id: UUID, request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> MediaOperationItem:
    await _scope(request, user, workspace_id, project_id, write=False)
    try:
        row = await _operation_store(request).get(
            workspace_id=workspace_id, project_id=project_id, operation_id=operation_id,
            trace_id=trace_id_for(request),
        )
    except Exception:
        raise ApiProblem(503, "media_registry_unavailable", "Media operation registry is unavailable") from None
    if row is None:
        raise ApiProblem(404, "media_operation_not_found", "Media operation was not found")
    return _operation_item(row)


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/media/caption",
    response_model=MediaDispatchResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def caption(workspace_id: UUID, project_id: UUID, body: MediaTextRequest, request: Request,
                  key: IdempotencyKey, user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)]) -> MediaDispatchResponse:
    await _scope(request, user, workspace_id, project_id)
    scope = MediaScope(str(workspace_id), str(project_id), body.subproject_id)
    return await _dispatch(request=request, user=user, workspace_id=workspace_id, project_id=project_id,
                           key=key, route="/caption", subproject_id=body.subproject_id,
                           payload=body.model_dump(mode="json"), operation_name="caption",
                           operation=lambda: _caption_result(_providers(request), body.text, key, scope))


async def _caption_result(providers: MediaProviders, text: str, key: str, scope: MediaScope) -> dict[str, Any]:
    del scope
    try:
        return {"text_ref": dispatch_caption(providers, text, idempotency_key=key)}
    except ContentProductionError:
        raise
    except Exception as exc:
        raise ContentProductionError(ContentErrorCode.PROVIDER_UNAVAILABLE, "caption provider unavailable", retryable=True) from exc


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/media/tts",
    response_model=MediaDispatchResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def tts(workspace_id: UUID, project_id: UUID, body: MediaTextRequest, request: Request,
              key: IdempotencyKey, user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)]) -> MediaDispatchResponse:
    await _scope(request, user, workspace_id, project_id)
    scope = MediaScope(str(workspace_id), str(project_id), body.subproject_id)
    return await _dispatch(request=request, user=user, workspace_id=workspace_id, project_id=project_id,
                           key=key, route="/tts", subproject_id=body.subproject_id,
                           payload=body.model_dump(mode="json"), operation_name="tts",
                           operation=lambda: _tts_result(_providers(request), body.text, key, scope))


async def _tts_result(providers: MediaProviders, text: str, key: str, scope: MediaScope) -> dict[str, Any]:
    del scope
    try:
        return {"audio_ref": dispatch_tts(providers, text, idempotency_key=key)}
    except ContentProductionError:
        raise
    except Exception as exc:
        raise ContentProductionError(ContentErrorCode.PROVIDER_UNAVAILABLE, "tts provider unavailable", retryable=True) from exc


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/media/video/stock",
    response_model=MediaDispatchResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def video_stock(workspace_id: UUID, project_id: UUID, body: VideoStockRequest, request: Request,
                      key: IdempotencyKey, user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)]) -> MediaDispatchResponse:
    await _scope(request, user, workspace_id, project_id)
    scope = MediaScope(str(workspace_id), str(project_id), body.subproject_id)
    try:
        request_model = VideoGenerationRequest(job_id=str(uuid5(_MEDIA_NAMESPACE, key)), workspace_id=str(workspace_id),
            project_id=str(project_id), blueprint_id=body.blueprint_id, prompt=body.prompt, width=body.width,
            height=body.height, duration_ms=body.duration_ms, output_format=body.output_format,
            model_profile=body.model_profile, operation=body.operation, frame_rate=body.frame_rate,
            input_artifact_refs=body.input_artifact_refs, parameters=body.parameters)
    except ValueError:
        raise ApiProblem(422, "invalid_video_request", "Media request is invalid") from None
    return await _dispatch(request=request, user=user, workspace_id=workspace_id, project_id=project_id,
                           key=key, route="/video/stock", subproject_id=body.subproject_id,
                           payload=body.model_dump(mode="json"), operation_name="video_stock",
                           operation=lambda: _video_result(_providers(request), request_model, key, scope))


async def _video_result(providers: MediaProviders, model: VideoGenerationRequest, key: str, scope: MediaScope) -> dict[str, Any]:
    del scope
    try:
        result = dispatch_video_stock(providers, model, idempotency_key=key)
        return {"provider_job_id": result.provider_job_id, "artifact_payload": result.artifact_payload}
    except ContentProductionError:
        raise
    except Exception as exc:
        raise ContentProductionError(ContentErrorCode.PROVIDER_UNAVAILABLE, "video provider unavailable", retryable=True) from exc


def _artifact(source: SourceArtifactRequest, workspace_id: UUID, project_id: UUID, subproject_id: str) -> ContentArtifact:
    try:
        return ContentArtifact(artifact_id=source.artifact_id, stage=LineageStage(source.stage), parent_id=None,
            workspace_id=str(workspace_id), project_id=str(project_id), subproject_id=subproject_id,
            content_hash=source.content_hash, payload=source.payload, claims=tuple(), provenance=source.provenance,
            moderation=ModerationStatus.NOT_REQUESTED)
    except ValueError:
        raise ApiProblem(422, "invalid_artifact", "Media artifact is invalid") from None


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/media/video/uniqualize",
    response_model=MediaDispatchResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def video_uniqualize(workspace_id: UUID, project_id: UUID, body: UniqualizeRequest, request: Request,
                           key: IdempotencyKey, user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)]) -> MediaDispatchResponse:
    await _scope(request, user, workspace_id, project_id)
    scope = MediaScope(str(workspace_id), str(project_id), body.subproject_id)
    source = _artifact(body.source, workspace_id, project_id, body.subproject_id)
    targets = tuple(AccountEditionTarget(account_id=a, scope=scope) for a in body.account_ids)
    async def execute() -> dict[str, Any]:
        editions = derive_account_editions(source, targets, scope_resolver=_providers(request).scope_resolver)
        return {"artifacts": [edition.artifact_id for edition in editions]}
    return await _dispatch(request=request, user=user, workspace_id=workspace_id, project_id=project_id,
                           key=key, route="/video/uniqualize", subproject_id=body.subproject_id,
                           payload=body.model_dump(mode="json"), operation_name="video_uniqualize", operation=execute)


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/media/video/delete",
    response_model=MediaDispatchResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def video_delete(workspace_id: UUID, project_id: UUID, body: StorageRefRequest, request: Request,
                       key: IdempotencyKey, user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)]) -> MediaDispatchResponse:
    await _scope(request, user, workspace_id, project_id)
    scope = MediaScope(str(workspace_id), str(project_id), body.subproject_id)
    async def execute() -> dict[str, Any]:
        dispatch_video_delete(_providers(request), ScopedStorageRef(body.storage_ref, scope), scope=scope)
        return {"deleted": body.storage_ref}
    return await _dispatch(request=request, user=user, workspace_id=workspace_id, project_id=project_id,
                           key=key, route="/video/delete", subproject_id=body.subproject_id,
                           payload=body.model_dump(mode="json"), operation_name="video_delete", operation=execute)


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/media/video/cleanup-expired",
    response_model=MediaDispatchResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def video_cleanup(workspace_id: UUID, project_id: UUID, body: CleanupRequest, request: Request,
                        key: IdempotencyKey, user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)]) -> MediaDispatchResponse:
    await _scope(request, user, workspace_id, project_id)
    scope = MediaScope(str(workspace_id), str(project_id), body.subproject_id)
    async def execute() -> dict[str, Any]:
        refs = tuple(ScopedStorageRef(ref, scope) for ref in body.storage_refs)
        return {"deleted": list(dispatch_video_cleanup_expired(_providers(request), refs, scope=scope))}
    return await _dispatch(request=request, user=user, workspace_id=workspace_id, project_id=project_id,
                           key=key, route="/video/cleanup-expired", subproject_id=body.subproject_id,
                           payload=body.model_dump(mode="json"), operation_name="video_cleanup_expired", operation=execute)
