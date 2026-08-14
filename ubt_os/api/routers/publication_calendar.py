"""Project-scoped publication calendar Core routes (no provider execution)."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request

from ubt_os.api.dependencies import require_dashboard_session, require_publication_v6_enabled, require_trusted_origin
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.api.publication_calendar_contracts import (
    CalendarEditionOverrideCreate,
    CalendarMasterCreate,
    CalendarReadResponse,
    CalendarTransition,
)
from ubt_os.services.supabase_auth import AuthenticatedUser

router = APIRouter(dependencies=[Depends(require_publication_v6_enabled)])
mutation_router = APIRouter(dependencies=[Depends(require_publication_v6_enabled), Depends(require_trusted_origin)])
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=200, pattern=r"^[A-Za-z0-9._:-]+$")]


async def _scope(request: Request, user: AuthenticatedUser, workspace_id: UUID, project_id: UUID, *, write: bool) -> None:
    await request.app.state.domain_store.require_workspace_role(
        workspace_id=workspace_id, auth_user_id=user.id, trace_id=trace_id_for(request), write=write,
    )
    await request.app.state.domain_store.require_project_scope(
        workspace_id=workspace_id, project_id=project_id, trace_id=trace_id_for(request),
    )


@router.get("/workspaces/{workspace_id}/projects/{project_id}/publication-calendar", response_model=CalendarReadResponse)
async def list_calendar(workspace_id: UUID, project_id: UUID, request: Request, limit: int = 100,
                        from_at: Annotated[datetime | None, Query(alias="from")] = None,
                        to_at: Annotated[datetime | None, Query(alias="to")] = None,
                        subproject_id: str | None = None, account_id: UUID | None = None,
                        user: AuthenticatedUser = Depends(require_dashboard_session)) -> dict:
    await _scope(request, user, workspace_id, project_id, write=False)
    return await request.app.state.publication_calendar_store.read(
        workspace_id=str(workspace_id), project_id=str(project_id), entry_id=None, limit=limit,
        from_at=from_at, to_at=to_at, subproject_id=subproject_id,
        account_id=str(account_id) if account_id else None,
        trace_id=trace_id_for(request),
    )


@router.get("/workspaces/{workspace_id}/projects/{project_id}/publication-calendar/{entry_id}", response_model=CalendarReadResponse)
async def get_calendar_entry(workspace_id: UUID, project_id: UUID, entry_id: UUID, request: Request,
                             from_at: Annotated[datetime | None, Query(alias="from")] = None,
                             to_at: Annotated[datetime | None, Query(alias="to")] = None,
                             user: AuthenticatedUser = Depends(require_dashboard_session)) -> dict:
    await _scope(request, user, workspace_id, project_id, write=False)
    return await request.app.state.publication_calendar_store.read(
        workspace_id=str(workspace_id), project_id=str(project_id), entry_id=str(entry_id), limit=1,
        from_at=from_at, to_at=to_at,
        trace_id=trace_id_for(request),
    )


@mutation_router.post("/workspaces/{workspace_id}/projects/{project_id}/publication-calendar/masters")
async def create_master(workspace_id: UUID, project_id: UUID, body: CalendarMasterCreate, request: Request,
                        key: IdempotencyKey, user: AuthenticatedUser = Depends(require_dashboard_session)) -> dict:
    await _scope(request, user, workspace_id, project_id, write=True)
    payload = body.model_dump(mode="json")
    payload["master_id"] = str(body.master_id)
    return await request.app.state.publication_calendar_store.create_master(
        workspace_id=str(workspace_id), project_id=str(project_id), actor_id=user.id, idempotency_key=key,
        payload=payload, trace_id=trace_id_for(request),
    )


@mutation_router.post("/workspaces/{workspace_id}/projects/{project_id}/publication-calendar/masters/{master_id}/editions")
async def create_override(workspace_id: UUID, project_id: UUID, master_id: UUID, body: CalendarEditionOverrideCreate,
                          request: Request, key: IdempotencyKey,
                          user: AuthenticatedUser = Depends(require_dashboard_session)) -> dict:
    await _scope(request, user, workspace_id, project_id, write=True)
    if body.master_id != master_id:
        raise ApiProblem(409, "calendar_scope_conflict", "Master path and body do not match")
    payload = body.model_dump(mode="json")
    payload.update(master_id=str(master_id), edition_schedule_id=str(body.edition_schedule_id), account_id=str(body.account_id), account_edition_id=str(body.account_edition_id))
    return await request.app.state.publication_calendar_store.create_override(
        workspace_id=str(workspace_id), project_id=str(project_id), actor_id=user.id, idempotency_key=key,
        payload=payload, trace_id=trace_id_for(request),
    )


@mutation_router.post("/workspaces/{workspace_id}/projects/{project_id}/publication-calendar/{entry_id}/transition")
async def transition_calendar(workspace_id: UUID, project_id: UUID, entry_id: UUID, body: CalendarTransition,
                             request: Request, key: IdempotencyKey,
                             user: AuthenticatedUser = Depends(require_dashboard_session)) -> dict:
    await _scope(request, user, workspace_id, project_id, write=True)
    if body.target_state == "published":
        raise ApiProblem(
            422,
            "calendar_platform_receipt_required",
            "Publishing requires a trusted platform receipt",
        )
    return await request.app.state.publication_calendar_store.transition(
        workspace_id=str(workspace_id), project_id=str(project_id), actor_id=user.id, entry_id=str(entry_id),
        entry_kind=body.entry_kind, target_state=body.target_state, expected_version=body.expected_version, approval_id=str(body.approval_id) if body.approval_id else None,
        confirmed_platform_post_id=body.confirmed_platform_post_id, error_code=body.error_code, idempotency_key=key, trace_id=trace_id_for(request),
    )
