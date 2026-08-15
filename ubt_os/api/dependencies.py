"""FastAPI dependencies for rollout gates and authentication."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Request, Security
from fastapi.security import (
    APIKeyCookie,
    APIKeyHeader,
    HTTPAuthorizationCredentials,
    HTTPBearer,
)

from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.security import verify_authorization
from ubt_os.services.supabase_auth import AuthenticatedUser
from ubt_os.services.webhook_replay import WebhookReplayUnavailable

_bearer = HTTPBearer(auto_error=False, scheme_name="BearerAuth")
_webhook_signature = APIKeyHeader(
    name="X-Webhook-Signature",
    auto_error=False,
    scheme_name="WebhookHMAC",
    description=(
        "Replay-safe v1 HMAC. Also requires X-Webhook-Timestamp and "
        "X-Webhook-Nonce; see ADR 0013."
    ),
)
_dashboard_session = APIKeyCookie(
    name="ubt_access",
    auto_error=False,
    scheme_name="DashboardSession",
)


@dataclass(frozen=True, slots=True)
class AuthContext:
    kind: Literal["bearer", "hmac", "legacy-open"]


def get_settings(request: Request) -> GatewaySettings:
    return request.app.state.gateway_settings


def require_dashboard_user_allowed(
    request: Request,
    user: AuthenticatedUser,
) -> None:
    settings = get_settings(request)
    allowed = settings.dashboard_session.allowed_user_ids
    if user.id in allowed:
        return
    if not allowed and not settings.security.flags.security_strict_auth:
        return
    raise ApiProblem(
        403,
        "dashboard_access_denied",
        "Dashboard access is not allowed",
    )


async def require_new_api_enabled(request: Request) -> None:
    settings = get_settings(request)
    if not settings.security.flags.new_api:
        raise ApiProblem(404, "api_disabled", "API v1 is disabled")


async def require_dashboard_bff_enabled(request: Request) -> None:
    await require_new_api_enabled(request)
    if not get_settings(request).security.flags.dashboard_bff:
        raise ApiProblem(404, "dashboard_bff_disabled", "Dashboard BFF is disabled")


async def require_domain_v2_enabled(request: Request) -> None:
    await require_dashboard_bff_enabled(request)
    if not get_settings(request).security.flags.domain_v2:
        raise ApiProblem(404, "domain_v2_disabled", "Domain API is disabled")


async def require_orchestrator_v3_enabled(request: Request) -> None:
    await require_domain_v2_enabled(request)
    if not get_settings(request).security.flags.orchestrator_v3:
        raise ApiProblem(
            404,
            "orchestrator_v3_disabled",
            "Orchestrator control plane is disabled",
        )


async def require_project_brain_v4_enabled(request: Request) -> None:
    await require_orchestrator_v3_enabled(request)
    if not get_settings(request).security.flags.project_brain_v4:
        raise ApiProblem(
            404,
            "project_brain_v4_disabled",
            "Project Brain is disabled",
        )


async def require_content_v3_enabled(request: Request) -> None:
    await require_project_brain_v4_enabled(request)
    if not get_settings(request).security.flags.content_v3:
        raise ApiProblem(
            404,
            "content_v3_disabled",
            "Content 3.0 is disabled",
        )


async def require_publication_v6_enabled(request: Request) -> None:
    await require_content_v3_enabled(request)
    if not get_settings(request).security.flags.publication_v6:
        raise ApiProblem(
            404,
            "publication_v6_disabled",
            "Publication Service is disabled",
        )


async def require_attribution_v7_enabled(request: Request) -> None:
    await require_publication_v6_enabled(request)
    if not get_settings(request).security.flags.attribution_v7:
        raise ApiProblem(
            404,
            "attribution_v7_disabled",
            "Attribution and economics are disabled",
        )


async def require_telegram_v2_enabled(request: Request) -> None:
    await require_attribution_v7_enabled(request)
    if not get_settings(request).security.flags.telegram_v2:
        raise ApiProblem(
            404,
            "telegram_v2_disabled",
            "Telegram V2 is disabled",
        )


async def require_dashboard_v3_enabled(request: Request) -> None:
    await require_attribution_v7_enabled(request)
    if not get_settings(request).security.flags.dashboard_v3:
        raise ApiProblem(
            404,
            "dashboard_v3_disabled",
            "Dashboard V3 is disabled",
        )


async def require_white_pilots_v9_enabled(request: Request) -> None:
    await require_telegram_v2_enabled(request)
    await require_dashboard_v3_enabled(request)
    if not get_settings(request).security.flags.white_pilots_v9:
        raise ApiProblem(
            404,
            "white_pilots_v9_disabled",
            "White pilots are disabled",
        )


async def require_expansion_v10_enabled(request: Request) -> None:
    await require_white_pilots_v9_enabled(request)
    if not get_settings(request).security.flags.expansion_v10:
        raise ApiProblem(
            404,
            "expansion_v10_disabled",
            "Expansion control plane is disabled",
        )


async def require_trusted_origin(request: Request) -> None:
    origin = request.headers.get("Origin", "").strip().rstrip("/")
    allowed = get_settings(request).security.cors_allowed_origins
    if not origin or origin == "null" or origin not in allowed:
        raise ApiProblem(
            403,
            "untrusted_origin",
            "Request origin is not allowed",
        )


async def require_dashboard_session(
    request: Request,
    access_token: Annotated[str | None, Security(_dashboard_session)],
) -> AuthenticatedUser:
    if not access_token:
        raise ApiProblem(
            401,
            "session_required",
            "Dashboard session is required",
            headers={"WWW-Authenticate": "DashboardSession"},
        )
    user = await request.app.state.dashboard_auth.get_user(access_token)
    require_dashboard_user_allowed(request, user)
    request.state.dashboard_user = user
    return user


async def require_authenticated(
    request: Request,
    bearer: Annotated[HTTPAuthorizationCredentials | None, Security(_bearer)],
    webhook_signature: Annotated[str | None, Security(_webhook_signature)],
) -> AuthContext:
    settings = get_settings(request).security
    raw_body = await request.body()
    target = request.url.path
    if request.url.query:
        target = f"{target}?{request.url.query}"
    verification = verify_authorization(
        request.headers,
        raw_body,
        settings,
        method=request.method,
        target=target,
    )
    if not verification.authorized:
        raise ApiProblem(
            401,
            "unauthorized",
            "Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if verification.kind == "hmac-v1":
        if verification.replay_key is None:
            raise ApiProblem(
                401,
                "unauthorized",
                "Authentication required",
            )
        try:
            claimed = await request.app.state.webhook_replay_store.reserve(
                verification.replay_key,
                settings.webhook_replay_ttl_seconds,
            )
        except WebhookReplayUnavailable:
            raise ApiProblem(
                503,
                "webhook_replay_protection_unavailable",
                "Webhook replay protection is unavailable",
            ) from None
        if not claimed:
            raise ApiProblem(
                409,
                "webhook_replay_detected",
                "Webhook request was already received",
            )

    if verification.kind == "bearer":
        kind: Literal["bearer", "hmac", "legacy-open"] = "bearer"
    elif verification.kind in {"hmac-v1", "hmac-legacy"}:
        kind = "hmac"
    else:
        kind = "legacy-open"
    request.state.auth_kind = kind
    return AuthContext(kind=kind)


async def require_authenticated_or_dashboard_session(
    request: Request,
    bearer: Annotated[HTTPAuthorizationCredentials | None, Security(_bearer)],
    webhook_signature: Annotated[str | None, Security(_webhook_signature)],
    access_token: Annotated[str | None, Security(_dashboard_session)],
) -> AuthContext | AuthenticatedUser:
    """Either the n8n/service HMAC-or-Bearer path, or the dashboard cookie.

    A handful of routes (health/integrations, health/capabilities) predate
    the BFF dashboard session and were only ever reachable with the legacy
    Bearer token -- the browser never holds one (`AuthGate`/`canonicalClient.js`
    use `credentials: 'same-origin'` only), so a signed-in owner could never
    actually load them. This does not touch `require_authenticated`'s own
    behavior or any of its existing callers; it only adds a fallback that
    fires when that check fails and a dashboard session cookie is present.
    """
    try:
        return await require_authenticated(request, bearer, webhook_signature)
    except ApiProblem:
        if not access_token:
            raise
        user = await request.app.state.dashboard_auth.get_user(access_token)
        require_dashboard_user_allowed(request, user)
        request.state.dashboard_user = user
        return user
