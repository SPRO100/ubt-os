"""Authenticated, typed API boundary for the repository control-surface core."""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from ubt_os.api.control_surface_contracts import (
    ControlSurfaceCalendarResponse,
    ControlSurfaceMutationRequest,
    ControlSurfaceMutationResponse,
    ControlSurfaceFleetResponse,
    ControlSurfacePipelineResponse,
    ControlSurfaceProfitCenterResponse,
    ControlSurfaceProjectionResponse,
    ControlSurfaceReportsResponse,
    ControlSurfaceThreadMessageRequest,
    ControlSurfaceThreadResponse,
)
from ubt_os.api.dependencies import require_dashboard_session, require_new_api_enabled, require_trusted_origin
from ubt_os.api.errors import trace_id_for
from ubt_os.services.supabase_auth import AuthenticatedUser

router = APIRouter(
    prefix="/workspaces/{workspace_id}/control-surfaces",
    dependencies=[Depends(require_new_api_enabled)],
)


@router.get("/projection", response_model=ControlSurfaceProjectionResponse)
async def projection(
    workspace_id: UUID,
    project_id: str,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ControlSurfaceProjectionResponse:
    """Return one project's operator view, or say plainly that it cannot.

    Like the mutation path, authorization is resolved server-side and fails
    closed: with no resolver installed this reports `authorized=False` rather
    than an empty projection, because an empty one reads as "nothing is
    waiting" and would hide a queue the operator cannot see.
    """
    trace = trace_id_for(request)
    resolver = getattr(request.app.state, "control_surface_resolver", None)
    if resolver is None or not hasattr(resolver, "project"):
        return ControlSurfaceProjectionResponse(
            authorized=False,
            trace_id=trace,
            workspace_id=str(workspace_id),
            project_id=project_id,
            error_code="control_surface_resolver_unavailable",
            error_message="server authorization resolver is unavailable",
        )
    return await resolver.project(
        workspace_id=str(workspace_id),
        project_id=project_id,
        auth_user=user,
        trace_id=trace,
    )


@router.get("/reports", response_model=ControlSurfaceReportsResponse)
async def reports(
    workspace_id: UUID,
    project_id: str,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ControlSurfaceReportsResponse:
    """Return one project's reports, or refuse plainly.

    Fails closed exactly like the projection: no resolver means
    `authorized=False`, not an empty report list. An empty list reads as
    "no reports were produced", which is a claim about the system rather
    than about the caller's access.
    """
    trace = trace_id_for(request)
    resolver = getattr(request.app.state, "control_surface_resolver", None)
    if resolver is None or not hasattr(resolver, "reports"):
        return ControlSurfaceReportsResponse(
            authorized=False,
            trace_id=trace,
            workspace_id=str(workspace_id),
            project_id=project_id,
            error_code="control_surface_resolver_unavailable",
            error_message="server authorization resolver is unavailable",
        )
    return await resolver.reports(
        workspace_id=str(workspace_id),
        project_id=project_id,
        auth_user=user,
        trace_id=trace,
    )


@router.get("/fleet", response_model=ControlSurfaceFleetResponse)
async def fleet(
    workspace_id: UUID,
    project_id: str,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    cursor: str | None = None,
    limit: int = 100,
) -> ControlSurfaceFleetResponse:
    """Return one project's account fleet, or refuse plainly.

    Fails closed like the other reads: no resolver, or a resolver that
    cannot serve a fleet, means `authorized=False`, never an empty page.
    """
    trace = trace_id_for(request)
    resolver = getattr(request.app.state, "control_surface_resolver", None)
    if resolver is None or not hasattr(resolver, "fleet"):
        return ControlSurfaceFleetResponse(
            authorized=False,
            trace_id=trace,
            workspace_id=str(workspace_id),
            project_id=project_id,
            error_code="control_surface_resolver_unavailable",
            error_message="server authorization resolver is unavailable",
        )
    return await resolver.fleet(
        workspace_id=str(workspace_id),
        project_id=project_id,
        cursor=cursor,
        limit=limit,
        auth_user=user,
        trace_id=trace,
    )


@router.get("/pipeline", response_model=ControlSurfacePipelineResponse)
async def pipeline(
    workspace_id: UUID,
    project_id: str,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    limit: int = 100,
) -> ControlSurfacePipelineResponse:
    """Return one project's content lineage, or refuse plainly.

    Fails closed like the other reads: no resolver, or a resolver that
    cannot serve a pipeline, means `authorized=False`, never an empty page.
    """
    trace = trace_id_for(request)
    resolver = getattr(request.app.state, "control_surface_resolver", None)
    if resolver is None or not hasattr(resolver, "pipeline"):
        return ControlSurfacePipelineResponse(
            authorized=False,
            trace_id=trace,
            workspace_id=str(workspace_id),
            project_id=project_id,
            error_code="control_surface_resolver_unavailable",
            error_message="server authorization resolver is unavailable",
        )
    return await resolver.pipeline(
        workspace_id=str(workspace_id),
        project_id=project_id,
        limit=limit,
        auth_user=user,
        trace_id=trace,
    )


@router.get("/calendar", response_model=ControlSurfaceCalendarResponse)
async def calendar(
    workspace_id: UUID,
    project_id: str,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    limit: int = 100,
) -> ControlSurfaceCalendarResponse:
    """Return one project's publication calendar, or refuse plainly.

    Fails closed like the other reads: no resolver, or a resolver that
    cannot serve a calendar, means `authorized=False`, never an empty page.
    """
    trace = trace_id_for(request)
    resolver = getattr(request.app.state, "control_surface_resolver", None)
    if resolver is None or not hasattr(resolver, "calendar"):
        return ControlSurfaceCalendarResponse(
            authorized=False,
            trace_id=trace,
            workspace_id=str(workspace_id),
            project_id=project_id,
            error_code="control_surface_resolver_unavailable",
            error_message="server authorization resolver is unavailable",
        )
    return await resolver.calendar(
        workspace_id=str(workspace_id),
        project_id=project_id,
        limit=limit,
        auth_user=user,
        trace_id=trace,
    )


@router.get("/profit-center", response_model=ControlSurfaceProfitCenterResponse)
async def profit_center(
    workspace_id: UUID,
    project_id: str,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ControlSurfaceProfitCenterResponse:
    """Return one project's profit by currency and attribution coverage.

    Fails closed like the other reads: no resolver, or a resolver that
    cannot serve profit data, means `authorized=False`, never an empty page.
    """
    trace = trace_id_for(request)
    resolver = getattr(request.app.state, "control_surface_resolver", None)
    if resolver is None or not hasattr(resolver, "profit_center"):
        return ControlSurfaceProfitCenterResponse(
            authorized=False,
            trace_id=trace,
            workspace_id=str(workspace_id),
            project_id=project_id,
            error_code="control_surface_resolver_unavailable",
            error_message="server authorization resolver is unavailable",
        )
    return await resolver.profit_center(
        workspace_id=str(workspace_id),
        project_id=project_id,
        auth_user=user,
        trace_id=trace,
    )


@router.get("/thread", response_model=ControlSurfaceThreadResponse)
async def thread(
    workspace_id: UUID,
    kind: str,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    project_id: str | None = None,
) -> ControlSurfaceThreadResponse:
    """Return one thread's message log -- Strategy Lab or Project Thread.

    Fails closed like the other reads: no resolver, or a resolver that
    cannot serve a thread, means `authorized=False`, never an empty log.
    """
    trace = trace_id_for(request)
    resolver = getattr(request.app.state, "control_surface_resolver", None)
    if resolver is None or not hasattr(resolver, "thread"):
        return ControlSurfaceThreadResponse(
            authorized=False,
            trace_id=trace,
            workspace_id=str(workspace_id),
            kind=kind,
            project_id=project_id,
            error_code="control_surface_resolver_unavailable",
            error_message="server authorization resolver is unavailable",
        )
    return await resolver.thread(
        workspace_id=str(workspace_id),
        kind=kind,
        project_id=project_id,
        auth_user=user,
        trace_id=trace,
    )


@router.post(
    "/thread/messages",
    response_model=ControlSurfaceThreadResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def post_thread_message(
    workspace_id: UUID,
    body: ControlSurfaceThreadMessageRequest,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ControlSurfaceThreadResponse:
    """Append one user message to a thread; the server assigns sequence."""
    if body.workspace_id != str(workspace_id):
        return ControlSurfaceThreadResponse(
            authorized=False,
            trace_id=body.trace_id,
            workspace_id=str(workspace_id),
            kind=body.kind,
            project_id=body.project_id,
            error_code="context_mismatch",
            error_message="request context does not match server context",
        )
    resolver = getattr(request.app.state, "control_surface_resolver", None)
    if resolver is None or not hasattr(resolver, "post_thread_message"):
        return ControlSurfaceThreadResponse(
            authorized=False,
            trace_id=body.trace_id,
            workspace_id=str(workspace_id),
            kind=body.kind,
            project_id=body.project_id,
            error_code="control_surface_resolver_unavailable",
            error_message="server authorization resolver is unavailable",
        )
    return await resolver.post_thread_message(body=body, auth_user=user, trace_id=body.trace_id)


@router.post(
    "/mutations",
    response_model=ControlSurfaceMutationResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def mutate(
    workspace_id: UUID,
    body: ControlSurfaceMutationRequest,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ControlSurfaceMutationResponse:
    """Accept only server-authenticated requests; no client state is trusted."""
    if body.workspace_id != str(workspace_id):
        return ControlSurfaceMutationResponse(
            state="rejected",
            trace_id=trace_id_for(request),
            idempotent=False,
            error_code="context_mismatch",
            error_message="workspace context does not match route",
        )
    # Role/project membership is resolved by the server-owned domain store in
    # the runtime adapter.  Repository-only mode fails closed when that
    # adapter has not been installed; it never treats a user id as an owner.
    resolver = getattr(request.app.state, "control_surface_resolver", None)
    if resolver is None:
        return ControlSurfaceMutationResponse(
            state="unavailable",
            trace_id=trace_id_for(request),
            idempotent=False,
            error_code="control_surface_resolver_unavailable",
            error_message="server authorization resolver is unavailable",
        )
    return await resolver.mutate(body=body, auth_user=user, trace_id=trace_id_for(request))
