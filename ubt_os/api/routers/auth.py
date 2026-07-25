"""Supabase-backed HttpOnly dashboard session endpoints."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from ubt_os.api.contracts import (
    DashboardLoginRequest,
    DashboardSessionResponse,
    DashboardUser,
)
from ubt_os.api.dependencies import (
    require_dashboard_bff_enabled,
    require_dashboard_session,
    require_dashboard_user_allowed,
    require_trusted_origin,
)
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import DashboardSessionSettings
from ubt_os.services.supabase_auth import AuthenticatedSession, AuthenticatedUser

router = APIRouter(
    dependencies=[Depends(require_dashboard_bff_enabled)],
)


def _session_response(
    user: AuthenticatedUser,
    *,
    expires_in: int | None = None,
) -> DashboardSessionResponse:
    return DashboardSessionResponse(
        user=DashboardUser(id=user.id, email=user.email),
        expires_in=expires_in,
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
    return _session_response(session.user, expires_in=session.expires_in)


@router.get(
    "/session",
    response_model=DashboardSessionResponse,
    summary="Read the verified dashboard session",
)
async def get_session(
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DashboardSessionResponse:
    return _session_response(user)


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
    return _session_response(session.user, expires_in=session.expires_in)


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
