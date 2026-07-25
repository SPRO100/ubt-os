"""Security policy shared by the legacy HTTP adapter and future API gateway."""
from __future__ import annotations

import hashlib
import hmac
import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ubt_os.core.feature_flags import FeatureFlags

DEFAULT_MAX_REQUEST_BODY_BYTES = 15 * 1024 * 1024
PUBLIC_ENDPOINTS = frozenset({("GET", "/health/live")})


def normalize_path(path: str) -> str:
    """Normalize a request path before route and policy lookup."""
    return path.split("?", 1)[0].rstrip("/") or "/"


def is_public_endpoint(method: str, path: str) -> bool:
    """Return whether an endpoint intentionally bypasses authentication."""
    return (method.upper(), normalize_path(path)) in PUBLIC_ENDPOINTS


def _positive_int(value: str | None, default: int) -> int:
    try:
        parsed = int(value or "")
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def _header(headers: Any, name: str) -> str:
    value = headers.get(name, "")
    if value:
        return str(value)

    # Plain dicts used in tests are case-sensitive; real HTTPMessage is not.
    if isinstance(headers, Mapping):
        target = name.lower()
        for key, candidate in headers.items():
            if str(key).lower() == target:
                return str(candidate)
    return ""


@dataclass(frozen=True, slots=True)
class SecuritySettings:
    webhook_secret: str
    agents_api_token: str
    cors_allowed_origins: tuple[str, ...]
    max_request_body_bytes: int
    flags: FeatureFlags

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> SecuritySettings:
        source = os.environ if environ is None else environ
        origins_raw = source.get("CORS_ALLOW_ORIGINS")
        if not origins_raw:
            origins_raw = source.get("CORS_ALLOW_ORIGIN", "")
        origins = tuple(
            origin.strip().rstrip("/")
            for origin in origins_raw.split(",")
            if origin.strip()
        )
        return cls(
            webhook_secret=source.get("WEBHOOK_SECRET", ""),
            agents_api_token=source.get("AGENTS_API_TOKEN", ""),
            cors_allowed_origins=origins,
            max_request_body_bytes=_positive_int(
                source.get("MAX_REQUEST_BODY_BYTES"),
                DEFAULT_MAX_REQUEST_BODY_BYTES,
            ),
            flags=FeatureFlags.from_env(source),
        )

    @property
    def has_credentials(self) -> bool:
        return bool(self.webhook_secret or self.agents_api_token)

    def allowed_cors_origin(self, request_origin: str | None) -> str | None:
        """Return an origin header only for an explicitly allowed origin."""
        if not request_origin:
            return None
        normalized = request_origin.strip().rstrip("/")
        if normalized in self.cors_allowed_origins:
            return request_origin
        if "*" in self.cors_allowed_origins and not self.flags.security_strict_auth:
            return "*"
        return None


def is_authorized(headers: Any, raw_body: bytes, settings: SecuritySettings) -> bool:
    """Validate either the server HMAC or the legacy dashboard bearer token."""
    if not settings.has_credentials:
        return not settings.flags.security_strict_auth

    if settings.webhook_secret:
        signature = _header(headers, "X-Webhook-Signature")
        if signature:
            expected = hmac.new(
                settings.webhook_secret.encode(),
                raw_body,
                hashlib.sha256,
            ).hexdigest()
            if hmac.compare_digest(signature, expected):
                return True

    if settings.agents_api_token:
        authorization = _header(headers, "Authorization")
        scheme, separator, token = authorization.partition(" ")
        if separator and scheme.lower() == "bearer":
            if hmac.compare_digest(token, settings.agents_api_token):
                return True

    return False
