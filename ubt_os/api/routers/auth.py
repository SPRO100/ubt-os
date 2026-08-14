"""Supabase-backed HttpOnly dashboard session endpoints."""
from __future__ import annotations

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from ubt_os.api.contracts import (
    ActiveContext,
    DashboardLoginRequest,
    DashboardSessionResponse,
    DashboardUser,
)
from ubt_os.api.dependencies import (
    get_settings,
    require_dashboard_bff_enabled,
    require_dashboard_session,
    require_dashboard_user_allowed,
    require_trusted_origin,
)
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.api.settings import DashboardSessionSettings
from ubt_os.services.supabase_auth import AuthenticatedSession, AuthenticatedUser

logger = logging.getLogger("ubt_os.api.auth")

router = APIRouter(
    dependencies=[Depends(require_dashboard_bff_enabled)],
)


async def _resolve_active_context(
    request: Request,
    user: AuthenticatedUser,
) -> ActiveContext | None:
    """The one unambiguous workspace/project the dashboard may default into.

    Never guesses: returns `None` unless the caller has exactly one active
    workspace membership in an active workspace, and that workspace has
    exactly one active project.
    """
    if not get_settings(request).security.flags.domain_v2:
        return None
    domain_store = getattr(request.app.state, "domain_store", None)
    if domain_store is None:
        return None
    trace_id = trace_id_for(request)
    try:
        workspaces = await domain_store.list_workspaces(
            auth_user_id=user.id,
            cursor_created_at=None,
            cursor_workspace_id=None,
            limit=2,
            trace_id=trace_id,
        )
        if len(workspaces) != 1 or workspaces[0].get("status") != "active":
            return None
        workspace_id = workspaces[0]["id"]
        projects = await domain_store.list_active_projects(
            workspace_id=UUID(str(workspace_id)),
            trace_id=trace_id,
            limit=2,
        )
    except Exception:
        # Active context is a best-effort convenience: a transient domain
        # lookup failure must not break identity verification, which is what
        # this endpoint is for.
        logger.warning("active_context_resolution_failed", exc_info=True)
        return None
    if len(projects) != 1:
        return None
    return ActiveContext(workspace_id=workspace_id, project_id=projects[0]["id"])


def _session_response(
    user: AuthenticatedUser,
    *,
    expires_in: int | None = None,
    active_context: ActiveContext | None = None,
) -> DashboardSessionResponse:
    return DashboardSessionResponse(
        user=DashboardUser(id=user.id, email=user.email),
        expires_in=expires_in,
        active_context=active_context,
    )


def _set_session_cookies(
    response: Response,
    session: AuthenticatedSession,
    settings: DashboardSessionSettings,
) -> None:
    response.set_cookie(
        settings.access_cookie_name,
        session.access_token,
        max_age=session.expires_in,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )
    response.set_cookie(
        settings.refresh_cookie_name,
        session.refresh_token,
        max_age=settings.refresh_max_age_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )


def _clear_session_cookies(
    response: Response,
    settings: DashboardSessionSettings,
) -> None:
    response.delete_cookie(
        settings.access_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )
    response.delete_cookie(
        settings.refresh_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )


@router.post(
    "/login",
    response_model=DashboardSessionResponse,
    summary="Create a dashboard session",
    dependencies=[Depends(require_trusted_origin)],
)
async def create_session(
    body: DashboardLoginRequest,
    request: Request,
    response: Response,
) -> DashboardSessionResponse:
    session = await request.app.state.dashboard_auth.sign_in(
        body.email,
        body.password,
    )
    try:
        require_dashboard_user_allowed(request, session.user)
    except ApiProblem:
        await request.app.state.dashboard_auth.sign_out(session.access_token)
        raise
    _set_session_cookies(
        response,
        session,
        request.app.state.gateway_settings.dashboard_session,
    )
    active_context = await _resolve_active_context(request, session.user)
    return _session_response(
        session.user,
        expires_in=session.expires_in,
        active_context=active_context,
    )


@router.get(
    "/session",
    response_model=DashboardSessionResponse,
    summary="Read the verified dashboard session",
)
async def get_session(
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DashboardSessionResponse:
    active_context = await _resolve_active_context(request, user)
    return _session_response(user, active_context=active_context)


@router.post(
    "/refresh",
    response_model=DashboardSessionResponse,
    summary="Rotate the dashboard session",
    dependencies=[Depends(require_trusted_origin)],
)
async def refresh_session(
    request: Request,
    response: Response,
) -> DashboardSessionResponse:
    settings = request.app.state.gateway_settings.dashboard_session
    refresh_token = request.cookies.get(settings.refresh_cookie_name)
    if not refresh_token:
        raise ApiProblem(
            401,
            "refresh_session_required",
            "Dashboard refresh session is required",
        )
    session = await request.app.state.dashboard_auth.refresh(refresh_token)
    try:
        require_dashboard_user_allowed(request, session.user)
    except ApiProblem:
        await request.app.state.dashboard_auth.sign_out(session.access_token)
        raise
    _set_session_cookies(response, session, settings)
    active_context = await _resolve_active_context(request, session.user)
    return _session_response(
        session.user,
        expires_in=session.expires_in,
        active_context=active_context,
    )


@router.delete(
    "/session",
    status_code=204,
    summary="End the dashboard session",
    dependencies=[Depends(require_trusted_origin)],
)
async def delete_session(request: Request, response: Response) -> None:
    settings = request.app.state.gateway_settings.dashboard_session
    access_token = request.cookies.get(settings.access_cookie_name)
    if access_token:
        await request.app.state.dashboard_auth.sign_out(access_token)
    _clear_session_cookies(response, settings)
