"""Security policy shared by the legacy HTTP adapter and future API gateway."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from ubt_os.core.feature_flags import FeatureFlags

DEFAULT_MAX_REQUEST_BODY_BYTES = 15 * 1024 * 1024
DEFAULT_WEBHOOK_MAX_CLOCK_SKEW_SECONDS = 300
DEFAULT_WEBHOOK_REPLAY_TTL_SECONDS = 660
PUBLIC_ENDPOINTS = frozenset({("GET", "/health/live")})
_NONCE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
_SIGNATURE_V1_PATTERN = re.compile(r"^v1=([0-9a-f]{64})$")


def normalize_path(path: str) -> str:
    """Normalize a request path before route and policy lookup."""
    return path.split("?", 1)[0].rstrip("/") or "/"


def canonical_request_target(target: str) -> str:
    """Normalize the path while preserving the exact query string, if any."""
    path, separator, query = target.partition("?")
    normalized = normalize_path(path)
    return f"{normalized}?{query}" if separator else normalized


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
    webhook_max_clock_skew_seconds: int
    webhook_replay_ttl_seconds: int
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
        clock_skew = _positive_int(
            source.get("WEBHOOK_MAX_CLOCK_SKEW_SECONDS"),
            DEFAULT_WEBHOOK_MAX_CLOCK_SKEW_SECONDS,
        )
        replay_ttl = max(
            _positive_int(
                source.get("WEBHOOK_REPLAY_TTL_SECONDS"),
                DEFAULT_WEBHOOK_REPLAY_TTL_SECONDS,
            ),
            clock_skew * 2 + 60,
        )
        return cls(
            webhook_secret=source.get("WEBHOOK_SECRET", ""),
            agents_api_token=source.get("AGENTS_API_TOKEN", ""),
            cors_allowed_origins=origins,
            max_request_body_bytes=_positive_int(
                source.get("MAX_REQUEST_BODY_BYTES"),
                DEFAULT_MAX_REQUEST_BODY_BYTES,
            ),
            webhook_max_clock_skew_seconds=clock_skew,
            webhook_replay_ttl_seconds=replay_ttl,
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


class SyncWebhookReplayStore(Protocol):
    def reserve(self, key: str, ttl_seconds: int) -> bool: ...


@dataclass(frozen=True, slots=True)
class AuthVerification:
    kind: Literal[
        "bearer",
        "hmac-v1",
        "hmac-legacy",
        "legacy-open",
        "unauthorized",
    ]
    replay_key: str | None = None

    @property
    def authorized(self) -> bool:
        return self.kind != "unauthorized"


def _webhook_signing_payload(
    *,
    raw_body: bytes,
    timestamp: str,
    nonce: str,
    method: str,
    target: str,
) -> bytes:
    body_digest = hashlib.sha256(raw_body).hexdigest()
    return "\n".join(
        (
            "v1",
            timestamp,
            nonce,
            method.upper(),
            canonical_request_target(target),
            body_digest,
        )
    ).encode("utf-8")


def webhook_signature_v1(
    secret: str,
    raw_body: bytes,
    *,
    timestamp: str,
    nonce: str,
    method: str,
    target: str,
) -> str:
    """Sign one timestamped, nonce-bound HTTP request."""
    digest = hmac.new(
        secret.encode("utf-8"),
        _webhook_signing_payload(
            raw_body=raw_body,
            timestamp=timestamp,
            nonce=nonce,
            method=method,
            target=target,
        ),
        hashlib.sha256,
    ).hexdigest()
    return f"v1={digest}"


def signed_webhook_headers(
    secret: str,
    raw_body: bytes,
    *,
    method: str,
    target: str,
    timestamp: int | None = None,
    nonce: str | None = None,
) -> dict[str, str]:
    """Create all headers required by the v1 webhook signature contract."""
    if not secret:
        raise ValueError("Webhook secret must not be empty")
    timestamp_value = str(int(time.time()) if timestamp is None else timestamp)
    nonce_value = nonce or secrets.token_urlsafe(24)
    if not _NONCE_PATTERN.fullmatch(nonce_value):
        raise ValueError("Webhook nonce must be 16-128 URL-safe characters")
    return {
        "X-Webhook-Timestamp": timestamp_value,
        "X-Webhook-Nonce": nonce_value,
        "X-Webhook-Signature": webhook_signature_v1(
            secret,
            raw_body,
            timestamp=timestamp_value,
            nonce=nonce_value,
            method=method,
            target=target,
        ),
    }


def verify_authorization(
    headers: Any,
    raw_body: bytes,
    settings: SecuritySettings,
    *,
    method: str,
    target: str,
    now: int | None = None,
) -> AuthVerification:
    """Verify credentials without mutating replay state."""
    if not settings.has_credentials:
        return AuthVerification(
            "unauthorized" if settings.flags.security_strict_auth else "legacy-open"
        )

    if settings.agents_api_token:
        authorization = _header(headers, "Authorization")
        scheme, separator, token = authorization.partition(" ")
        if (
            separator
            and scheme.lower() == "bearer"
            and hmac.compare_digest(token, settings.agents_api_token)
        ):
            return AuthVerification("bearer")

    if settings.webhook_secret:
        signature = _header(headers, "X-Webhook-Signature")
        if signature:
            timestamp = _header(headers, "X-Webhook-Timestamp")
            nonce = _header(headers, "X-Webhook-Nonce")
            signature_v1 = _SIGNATURE_V1_PATTERN.fullmatch(signature)
            uses_v1_contract = bool(signature_v1 or timestamp or nonce)
            if uses_v1_contract:
                if (
                    signature_v1 is None
                    or not timestamp.isdigit()
                    or len(timestamp) not in {10, 11}
                    or not _NONCE_PATTERN.fullmatch(nonce)
                ):
                    return AuthVerification("unauthorized")
                current_time = int(time.time()) if now is None else now
                if (
                    abs(current_time - int(timestamp))
                    > settings.webhook_max_clock_skew_seconds
                ):
                    return AuthVerification("unauthorized")
                expected_v1 = webhook_signature_v1(
                    settings.webhook_secret,
                    raw_body,
                    timestamp=timestamp,
                    nonce=nonce,
                    method=method,
                    target=target,
                )
                if not hmac.compare_digest(signature, expected_v1):
                    return AuthVerification("unauthorized")
                replay_digest = hashlib.sha256(
                    f"{timestamp}\0{nonce}\0{signature}".encode("ascii")
                ).hexdigest()
                return AuthVerification(
                    "hmac-v1",
                    replay_key=f"ubt:webhook-replay:v1:{replay_digest}",
                )

            if settings.flags.webhook_signature_v2:
                return AuthVerification("unauthorized")
            expected = hmac.new(
                settings.webhook_secret.encode("utf-8"),
                raw_body,
                hashlib.sha256,
            ).hexdigest()
            if hmac.compare_digest(signature, expected):
                return AuthVerification("hmac-legacy")

    return AuthVerification("unauthorized")


def is_authorized(
    headers: Any,
    raw_body: bytes,
    settings: SecuritySettings,
    *,
    method: str = "POST",
    target: str = "/",
    replay_store: SyncWebhookReplayStore | None = None,
    now: int | None = None,
) -> bool:
    """Validate auth and reserve v1 HMAC nonces before accepting a request."""
    verification = verify_authorization(
        headers,
        raw_body,
        settings,
        method=method,
        target=target,
        now=now,
    )
    if not verification.authorized:
        return False
    if verification.kind != "hmac-v1":
        return True
    if replay_store is None or verification.replay_key is None:
        return False
    try:
        return replay_store.reserve(
            verification.replay_key,
            settings.webhook_replay_ttl_seconds,
        )
    except Exception:
        return False
