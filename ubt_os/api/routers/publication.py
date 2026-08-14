"""Аутентифицированные маршруты Publication Service Phase 6."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Header, Query, Request

from ubt_os.api.dependencies import (
    require_dashboard_session,
    require_publication_v6_enabled,
    require_trusted_origin,
)
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.api.publication_contracts import (
    AccountFleetDetailResponse,
    AccountFleetListResponse,
    AccountFleetSummary,
    AccountHealthRequest,
    CalendarSlotRequest,
    FleetAccountRequest,
    PlatformConnectionRequest,
    PlatformConnectionUpdateRequest,
    PublicationCancelRequest,
    PublicationDraftRequest,
    PublicationResourceResponse,
    PublicationRetryRequest,
    PublicationVersionRequest,
)
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.supabase_auth import AuthenticatedUser

_PUBLICATION_NAMESPACE = UUID("871b36d3-c495-44da-9475-0e54a24c28ef")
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
    dependencies=[Depends(require_publication_v6_enabled)],
)
mutation_router = APIRouter(
    dependencies=[
        Depends(require_publication_v6_enabled),
        Depends(require_trusted_origin),
    ],
)


def _resource_id(kind: str, parent: UUID, actor: str, key: str) -> UUID:
    return uuid5(
        _PUBLICATION_NAMESPACE,
        f"{kind}\0{parent}\0{actor}\0{key}",
    )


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


async def _read_scope(
    request: Request,
    user: AuthenticatedUser,
    workspace_id: UUID,
    project_id: UUID,
) -> None:
    await _role(request, user, workspace_id, write=False)
    checker = getattr(request.app.state.domain_store, "require_project_scope", None)
    if checker is None:
        raise ApiProblem(503, "project_scope_unavailable", "Project scope verification is unavailable")
    await checker(
        workspace_id=workspace_id,
        project_id=project_id,
        trace_id=trace_id_for(request),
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
            f"/api/v1/publication-v6/{operation_name}"
            f"/workspaces/{workspace_id}/users/{user.id}"
            f"/resources/{resource_id}"
        ),
        key=key,
        payload=payload,
        operation=operation,
        event_type=f"publication_v6.{operation_name}",
        actor_id=user.id,
        trace_id=trace_id_for(request),
        resource_type=resource_type,
        resource_id=str(resource_id),
    )


def _public_data(data: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in data.items()
        if key != "credential_reference"
    }


def _response(
    *,
    resource_type: str,
    resource_id: UUID,
    workspace_id: UUID,
    project_id: UUID,
    data: dict[str, Any],
) -> PublicationResourceResponse:
    return PublicationResourceResponse(
        resource_type=resource_type,
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=_public_data(data),
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/publication/connections",
    response_model=PublicationResourceResponse,
)
async def create_connection(
    workspace_id: UUID,
    project_id: UUID,
    body: PlatformConnectionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> PublicationResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("connection", project_id, user.id, key)
    payload = body.model_dump(mode="json", exclude_none=True)

    async def execute() -> dict[str, Any]:
        return await request.app.state.publication_store.create_connection(
            connection_id=resource_id,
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
        operation_name="connection-create",
        payload=payload,
        resource_type="platform-connection",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="platform-connection",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.patch(
    "/workspaces/{workspace_id}/projects/{project_id}"
    "/publication/connections/{connection_id}",
    response_model=PublicationResourceResponse,
)
async def update_connection(
    workspace_id: UUID,
    project_id: UUID,
    connection_id: UUID,
    body: PlatformConnectionUpdateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> PublicationResourceResponse:
    await _role(request, user, workspace_id, write=True)
    payload = body.model_dump(
        mode="json",
        exclude={"expected_version"},
        exclude_none=True,
    )

    async def execute() -> dict[str, Any]:
        return await request.app.state.publication_store.update_connection(
            connection_id=connection_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            expected_version=body.expected_version,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="connection-update",
        payload=body.model_dump(mode="json"),
        resource_type="platform-connection",
        resource_id=connection_id,
        operation=execute,
    )
    return _response(
        resource_type="platform-connection",
        resource_id=connection_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}"
    "/publication/connections/{connection_id}/accounts",
    response_model=PublicationResourceResponse,
)
async def create_account(
    workspace_id: UUID,
    project_id: UUID,
    connection_id: UUID,
    body: FleetAccountRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> PublicationResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("account", connection_id, user.id, key)
    payload = body.model_dump(mode="json", exclude_none=True)

    async def execute() -> dict[str, Any]:
        return await request.app.state.publication_store.create_account(
            account_id=resource_id,
            connection_id=connection_id,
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
        operation_name="account-create",
        payload=payload,
        resource_type="fleet-account",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="fleet-account",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}"
    "/publication/accounts/{account_id}/health",
    response_model=PublicationResourceResponse,
)
async def record_health(
    workspace_id: UUID,
    project_id: UUID,
    account_id: UUID,
    body: AccountHealthRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> PublicationResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("health", account_id, user.id, key)
    payload = body.model_dump(mode="json", exclude_none=True)

    async def execute() -> dict[str, Any]:
        return await request.app.state.publication_store.record_health(
            event_id=resource_id,
            account_id=account_id,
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
        operation_name="account-health",
        payload=payload,
        resource_type="account-health-event",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="account-health-event",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}"
    "/publication/accounts/{account_id}/calendar",
    response_model=PublicationResourceResponse,
)
async def reserve_slot(
    workspace_id: UUID,
    project_id: UUID,
    account_id: UUID,
    body: CalendarSlotRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> PublicationResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("calendar-slot", account_id, user.id, key)
    payload = body.model_dump(mode="json")

    async def execute() -> dict[str, Any]:
        return await request.app.state.publication_store.reserve_slot(
            slot_id=resource_id,
            account_id=account_id,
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
        operation_name="calendar-reserve",
        payload=payload,
        resource_type="calendar-slot",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="calendar-slot",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/publications",
    response_model=PublicationResourceResponse,
)
async def create_draft(
    workspace_id: UUID,
    project_id: UUID,
    body: PublicationDraftRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> PublicationResourceResponse:
    await _role(request, user, workspace_id, write=True)
    resource_id = _resource_id("publication", project_id, user.id, key)
    payload = body.model_dump(mode="json", exclude_none=True)

    async def execute() -> dict[str, Any]:
        return await request.app.state.publication_store.create_draft(
            publication_id=resource_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            idempotency_key=key,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="draft-create",
        payload=payload,
        resource_type="publication-job",
        resource_id=resource_id,
        operation=execute,
    )
    return _response(
        resource_type="publication-job",
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


async def _publication_command(
    *,
    command: str,
    workspace_id: UUID,
    project_id: UUID,
    publication_id: UUID,
    body: PublicationVersionRequest,
    request: Request,
    key: str,
    user: AuthenticatedUser,
) -> PublicationResourceResponse:
    await _role(request, user, workspace_id, write=True)
    generic_job_id = _resource_id(
        f"publication-{command}-job",
        publication_id,
        user.id,
        key,
    )

    async def execute() -> dict[str, Any]:
        common = {
            "publication_id": publication_id,
            "workspace_id": workspace_id,
            "project_id": project_id,
            "auth_user_id": user.id,
            "expected_version": body.expected_version,
            "trace_id": trace_id_for(request),
        }
        if command == "approve":
            return await request.app.state.publication_store.approve(
                generic_job_id=generic_job_id,
                **common,
            )
        if command == "retry" and isinstance(body, PublicationRetryRequest):
            return await request.app.state.publication_store.retry(
                generic_job_id=generic_job_id,
                reason=body.reason,
                **common,
            )
        if command == "cancel" and isinstance(body, PublicationCancelRequest):
            common.pop("expected_version")
            return await request.app.state.publication_store.cancel(
                expected_version=body.expected_version,
                reason=body.reason,
                **common,
            )
        raise ApiProblem(500, "publication_command_invalid", "Publication command is invalid")

    data = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name=command,
        payload=body.model_dump(mode="json"),
        resource_type="publication-job",
        resource_id=publication_id,
        operation=execute,
    )
    return _response(
        resource_type="publication-job",
        resource_id=publication_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}"
    "/publications/{publication_id}/approve",
    response_model=PublicationResourceResponse,
)
async def approve(
    workspace_id: UUID,
    project_id: UUID,
    publication_id: UUID,
    body: PublicationVersionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> PublicationResourceResponse:
    return await _publication_command(
        command="approve",
        workspace_id=workspace_id,
        project_id=project_id,
        publication_id=publication_id,
        body=body,
        request=request,
        key=key,
        user=user,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}"
    "/publications/{publication_id}/retry",
    response_model=PublicationResourceResponse,
)
async def retry(
    workspace_id: UUID,
    project_id: UUID,
    publication_id: UUID,
    body: PublicationRetryRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> PublicationResourceResponse:
    return await _publication_command(
        command="retry",
        workspace_id=workspace_id,
        project_id=project_id,
        publication_id=publication_id,
        body=body,
        request=request,
        key=key,
        user=user,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}"
    "/publications/{publication_id}/cancel",
    response_model=PublicationResourceResponse,
)
async def cancel(
    workspace_id: UUID,
    project_id: UUID,
    publication_id: UUID,
    body: PublicationCancelRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> PublicationResourceResponse:
    return await _publication_command(
        command="cancel",
        workspace_id=workspace_id,
        project_id=project_id,
        publication_id=publication_id,
        body=body,
        request=request,
        key=key,
        user=user,
    )


@read_router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/accounts",
    response_model=AccountFleetListResponse,
)
async def list_accounts(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> AccountFleetListResponse:
    await _read_scope(request, user, workspace_id, project_id)
    try:
        payload = await request.app.state.publication_store.list_accounts(
            workspace_id=workspace_id,
            project_id=project_id,
            limit=limit,
            trace_id=trace_id_for(request),
        )
    except ApiProblem as exc:
        if exc.status_code < 500:
            raise
        return AccountFleetListResponse(
            status="unavailable",
            workspace_id=workspace_id,
            project_id=project_id,
            summary=AccountFleetSummary(total=0, ready=0, partial=0, unavailable=0),
            freshness={"complete": False, "source": "fleet_accounts+account_health_events"},
            unavailable_reason=exc.code,
        )
    return AccountFleetListResponse.model_validate(payload)


@read_router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/accounts/{account_id}",
    response_model=AccountFleetDetailResponse,
)
async def get_account(
    workspace_id: UUID,
    project_id: UUID,
    account_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AccountFleetDetailResponse:
    await _read_scope(request, user, workspace_id, project_id)
    try:
        payload = await request.app.state.publication_store.get_account(
            account_id=account_id,
            workspace_id=workspace_id,
            project_id=project_id,
            trace_id=trace_id_for(request),
        )
    except ApiProblem as exc:
        if exc.status_code < 500:
            raise
        return AccountFleetDetailResponse(
            status="unavailable",
            workspace_id=workspace_id,
            project_id=project_id,
            freshness={"complete": False, "source": "fleet_accounts+account_health_events"},
            unavailable_reason=exc.code,
        )
    if payload is None:
        raise ApiProblem(404, "account_not_found", "Account was not found")
    return AccountFleetDetailResponse.model_validate(payload)


@read_router.get(
    "/workspaces/{workspace_id}/projects/{project_id}"
    "/publications/{publication_id}",
    response_model=PublicationResourceResponse,
)
async def get_publication(
    workspace_id: UUID,
    project_id: UUID,
    publication_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> PublicationResourceResponse:
    await _role(request, user, workspace_id, write=False)
    data = await request.app.state.publication_store.get_job(
        publication_id=publication_id,
        workspace_id=workspace_id,
        project_id=project_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
    )
    job = data.get("job")
    if not isinstance(job, dict) or str(job.get("project_id")) != str(project_id):
        raise ApiProblem(404, "publication_not_found", "Publication job was not found")
    return _response(
        resource_type="publication-job",
        resource_id=publication_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )
