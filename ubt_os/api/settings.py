"""Gateway settings composed with the shared security policy."""
from __future__ import annotations

import base64
import json
import os
import re
from math import ceil
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field
from ipaddress import IPv4Network, IPv6Network, ip_network
from urllib.parse import urlsplit

from ubt_os.core.feature_flags import env_flag
from ubt_os.core.security import SecuritySettings


def _positive_float(value: str | None, default: float) -> float:
    try:
        parsed = float(value or "")
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def _positive_int(value: str | None, default: int) -> int:
    try:
        parsed = int(value or "")
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def _absolute_http_url(value: str, name: str) -> str:
    normalized = value.rstrip("/")
    parsed = urlsplit(normalized)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{name} must be an absolute HTTP(S) URL")
    return normalized


def _valid_browser_origin(origin: str, *, require_https: bool) -> bool:
    parsed = urlsplit(origin)
    return bool(
        parsed.scheme in ({"https"} if require_https else {"http", "https"})
        and parsed.netloc
        and parsed.path in {"", "/"}
        and not parsed.query
        and not parsed.fragment
        and parsed.username is None
        and parsed.password is None
    )


def _is_service_role_key(value: str) -> bool:
    if value.startswith("sb_secret_"):
        return True
    parts = value.split(".")
    if len(parts) != 3:
        return False
    try:
        padding = "=" * (-len(parts[1]) % 4)
        payload = json.loads(
            base64.urlsafe_b64decode(parts[1] + padding).decode("utf-8")
        )
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    return isinstance(payload, dict) and payload.get("role") == "service_role"


def _dashboard_user_ids(value: str) -> frozenset[str]:
    identifiers = frozenset(
        item.strip()
        for item in value.split(",")
        if item.strip()
    )
    if any(
        len(identifier) > 200
        or re.fullmatch(r"[A-Za-z0-9._:-]+", identifier) is None
        for identifier in identifiers
    ):
        raise ValueError(
            "DASHBOARD_ALLOWED_USER_IDS must contain comma-separated user IDs"
        )
    return identifiers


@dataclass(frozen=True, slots=True)
class DashboardSessionSettings:
    supabase_url: str | None
    publishable_key: str
    auth_timeout_seconds: float
    cookie_secure: bool
    refresh_max_age_seconds: int
    allowed_user_ids: frozenset[str]
    access_cookie_name: str = "ubt_access"
    refresh_cookie_name: str = "ubt_refresh"


@dataclass(frozen=True, slots=True)
class SupabaseDataSettings:
    supabase_url: str | None
    service_key: str
    timeout_seconds: float
    max_response_bytes: int

    @property
    def configured(self) -> bool:
        return bool(self.supabase_url and self.service_key)


@dataclass(frozen=True, slots=True)
class N8nSettings:
    api_base_url: str
    api_key: str
    timeout_seconds: float

    @property
    def configured(self) -> bool:
        return bool(self.api_key)


@dataclass(frozen=True, slots=True)
class AttributionPrivacySettings:
    hash_key: str = field(repr=False)
    trust_proxy_headers: bool
    internal_networks: tuple[IPv4Network | IPv6Network, ...]
    allowed_source_keys: frozenset[str]


@dataclass(frozen=True, slots=True)
class TelegramBotSettings:
    bot_token: str = field(repr=False)
    webhook_secret: str = field(repr=False)
    api_base_url: str
    timeout_seconds: float

    @property
    def configured(self) -> bool:
        return bool(self.bot_token and self.webhook_secret)


@dataclass(frozen=True, slots=True)
class GatewaySettings:
    security: SecuritySettings
    legacy_api_base_url: str
    legacy_timeout_seconds: float
    redis_url: str | None
    idempotency_ttl_seconds: int
    dashboard_session: DashboardSessionSettings
    supabase_data: SupabaseDataSettings
    n8n: N8nSettings
    attribution_privacy: AttributionPrivacySettings
    telegram_bot: TelegramBotSettings

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> GatewaySettings:
        source = os.environ if environ is None else environ
        legacy_url = _absolute_http_url(
            source.get("LEGACY_API_BASE_URL", "http://agents:8080"),
            "LEGACY_API_BASE_URL",
        )
        legacy_timeout = _positive_float(
            source.get("LEGACY_API_TIMEOUT_SECONDS"),
            180.0,
        )
        requested_ttl = _positive_int(
            source.get("IDEMPOTENCY_TTL_SECONDS"),
            86_400,
        )
        security = SecuritySettings.from_env(source)
        supabase_url_raw = source.get("SUPABASE_URL", "")
        supabase_url = (
            _absolute_http_url(supabase_url_raw, "SUPABASE_URL")
            if supabase_url_raw
            else None
        )
        publishable_key = (
            source.get("SUPABASE_PUBLISHABLE_KEY")
            or source.get("SUPABASE_ANON_KEY")
            or ""
        )
        service_key = source.get("SUPABASE_SERVICE_KEY", "").strip()
        n8n_api_base_url = _absolute_http_url(
            source.get("N8N_API_BASE_URL", "http://n8n:5678/api/v1"),
            "N8N_API_BASE_URL",
        )
        if _is_service_role_key(publishable_key):
            raise ValueError("SUPABASE_PUBLISHABLE_KEY must not be a secret key")
        cookie_secure = env_flag(
            "SESSION_COOKIE_SECURE",
            default=True,
            environ=source,
        )
        allowed_user_ids = _dashboard_user_ids(
            source.get("DASHBOARD_ALLOWED_USER_IDS", "")
        )
        attribution_hash_key = source.get("ATTRIBUTION_HASH_KEY", "")
        allowed_source_keys = frozenset(
            item.strip().lower()
            for item in source.get("ATTRIBUTION_SOURCE_KEYS", "").split(",")
            if item.strip()
        )
        if any(
            re.fullmatch(r"[a-z][a-z0-9_.-]{1,79}", item) is None
            for item in allowed_source_keys
        ):
            raise ValueError(
                "ATTRIBUTION_SOURCE_KEYS must contain valid adapter keys"
            )
        internal_networks: list[IPv4Network | IPv6Network] = []
        try:
            for raw_network in source.get(
                "TRACKING_INTERNAL_NETWORKS",
                "",
            ).split(","):
                if raw_network.strip():
                    internal_networks.append(
                        ip_network(raw_network.strip(), strict=False)
                    )
        except ValueError:
            raise ValueError(
                "TRACKING_INTERNAL_NETWORKS must contain valid CIDR ranges"
            ) from None
        if security.flags.attribution_v7 and len(attribution_hash_key) < 32:
            raise ValueError(
                "ATTRIBUTION_V7 requires ATTRIBUTION_HASH_KEY "
                "with at least 32 characters"
            )
        telegram_bot_token = source.get("TELEGRAM_BOT_TOKEN", "").strip()
        telegram_webhook_secret = source.get(
            "TELEGRAM_WEBHOOK_SECRET",
            "",
        ).strip()
        if security.flags.telegram_v2:
            if not telegram_bot_token:
                raise ValueError(
                    "TELEGRAM_V2 requires TELEGRAM_BOT_TOKEN"
                )
            if (
                len(telegram_webhook_secret) < 16
                or len(telegram_webhook_secret) > 256
                or re.fullmatch(
                    r"[A-Za-z0-9_-]+",
                    telegram_webhook_secret,
                ) is None
            ):
                raise ValueError(
                    "TELEGRAM_V2 requires a 16-256 character "
                    "TELEGRAM_WEBHOOK_SECRET"
                )
        if security.flags.dashboard_bff:
            if not supabase_url or not publishable_key:
                raise ValueError(
                    "DASHBOARD_BFF_ENABLED requires SUPABASE_URL and "
                    "SUPABASE_PUBLISHABLE_KEY"
                )
            if not service_key:
                raise ValueError(
                    "DASHBOARD_BFF_ENABLED requires SUPABASE_SERVICE_KEY "
                    "for server-side data access"
                )
            if service_key == publishable_key:
                raise ValueError(
                    "SUPABASE_SERVICE_KEY must differ from the publishable key"
                )
            if (
                security.flags.security_strict_auth
                and urlsplit(supabase_url).scheme != "https"
            ):
                raise ValueError(
                    "DASHBOARD_BFF_ENABLED requires HTTPS SUPABASE_URL "
                    "in strict auth mode"
                )
            if (
                not security.cors_allowed_origins
                or "*" in security.cors_allowed_origins
            ):
                raise ValueError(
                    "DASHBOARD_BFF_ENABLED requires an explicit CORS_ALLOW_ORIGINS"
                )
            if not all(
                _valid_browser_origin(
                    origin,
                    require_https=security.flags.security_strict_auth,
                )
                for origin in security.cors_allowed_origins
            ):
                raise ValueError(
                    "DASHBOARD_BFF_ENABLED requires valid HTTPS browser origins "
                    "in strict auth mode"
                )
            if security.flags.security_strict_auth and not cookie_secure:
                raise ValueError(
                    "SESSION_COOKIE_SECURE cannot be disabled in strict auth mode"
                )
            if security.flags.security_strict_auth and not allowed_user_ids:
                raise ValueError(
                    "DASHBOARD_BFF_ENABLED requires DASHBOARD_ALLOWED_USER_IDS "
                    "in strict auth mode"
                )
            if not security.has_credentials:
                raise ValueError(
                    "DASHBOARD_BFF_ENABLED requires WEBHOOK_SECRET or "
                    "AGENTS_API_TOKEN for the legacy upstream"
                )
        return cls(
            security=security,
            legacy_api_base_url=legacy_url,
            legacy_timeout_seconds=legacy_timeout,
            redis_url=source.get("REDIS_URL") or None,
            idempotency_ttl_seconds=max(requested_ttl, ceil(legacy_timeout) + 60),
            dashboard_session=DashboardSessionSettings(
                supabase_url=supabase_url,
                publishable_key=publishable_key,
                auth_timeout_seconds=_positive_float(
                    source.get("SUPABASE_AUTH_TIMEOUT_SECONDS"),
                    10.0,
                ),
                cookie_secure=cookie_secure,
                refresh_max_age_seconds=_positive_int(
                    source.get("SESSION_REFRESH_MAX_AGE_SECONDS"),
                    30 * 24 * 60 * 60,
                ),
                allowed_user_ids=allowed_user_ids,
            ),
            supabase_data=SupabaseDataSettings(
                supabase_url=supabase_url,
                service_key=service_key,
                timeout_seconds=_positive_float(
                    source.get("SUPABASE_DATA_TIMEOUT_SECONDS"),
                    15.0,
                ),
                max_response_bytes=_positive_int(
                    source.get("SUPABASE_DATA_MAX_RESPONSE_BYTES"),
                    2 * 1024 * 1024,
                ),
            ),
            n8n=N8nSettings(
                api_base_url=n8n_api_base_url,
                api_key=source.get("N8N_API_KEY", "").strip(),
                timeout_seconds=_positive_float(
                    source.get("N8N_API_TIMEOUT_SECONDS"),
                    10.0,
                ),
            ),
            attribution_privacy=AttributionPrivacySettings(
                hash_key=attribution_hash_key,
                trust_proxy_headers=env_flag(
                    "TRACKING_TRUST_PROXY_HEADERS",
                    environ=source,
                ),
                internal_networks=tuple(internal_networks),
                allowed_source_keys=allowed_source_keys,
            ),
            telegram_bot=TelegramBotSettings(
                bot_token=telegram_bot_token,
                webhook_secret=telegram_webhook_secret,
                api_base_url=_absolute_http_url(
                    source.get(
                        "TELEGRAM_API_BASE_URL",
                        "https://api.telegram.org",
                    ),
                    "TELEGRAM_API_BASE_URL",
                ),
                timeout_seconds=_positive_float(
                    source.get("TELEGRAM_API_TIMEOUT_SECONDS"),
                    10.0,
                ),
            ),
        )
