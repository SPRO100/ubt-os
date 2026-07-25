"""FastAPI dependencies for rollout gates and authentication."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Request, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.security import is_authorized

_bearer = HTTPBearer(auto_error=False, scheme_name="BearerAuth")
_webhook_signature = APIKeyHeader(
    name="X-Webhook-Signature",
    auto_error=False,
    scheme_name="WebhookHMAC",
)


@dataclass(frozen=True, slots=True)
class AuthContext:
    kind: Literal["bearer", "hmac", "legacy-open"]


def get_settings(request: Request) -> GatewaySettings:
    return request.app.state.gateway_settings


async def require_new_api_enabled(request: Request) -> None:
    settings = get_settings(request)
    if not settings.security.flags.new_api:
        raise ApiProblem(404, "api_disabled", "API v1 is disabled")


async def require_authenticated(
    request: Request,
    bearer: Annotated[HTTPAuthorizationCredentials | None, Security(_bearer)],
    webhook_signature: Annotated[str | None, Security(_webhook_signature)],
) -> AuthContext:
    settings = get_settings(request).security
    raw_body = await request.body()
    if not is_authorized(request.headers, raw_body, settings):
        raise ApiProblem(
            401,
            "unauthorized",
            "Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if bearer is not None:
        kind: Literal["bearer", "hmac", "legacy-open"] = "bearer"
    elif webhook_signature:
        kind = "hmac"
    else:
        kind = "legacy-open"
    request.state.auth_kind = kind
    return AuthContext(kind=kind)
