"""Gateway settings composed with the shared security policy."""
from __future__ import annotations

import os
from math import ceil
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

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


@dataclass(frozen=True, slots=True)
class GatewaySettings:
    security: SecuritySettings
    legacy_api_base_url: str
    legacy_timeout_seconds: float
    redis_url: str | None
    idempotency_ttl_seconds: int

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> GatewaySettings:
        source = os.environ if environ is None else environ
        legacy_url = source.get("LEGACY_API_BASE_URL", "http://agents:8080").rstrip("/")
        parsed = urlsplit(legacy_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("LEGACY_API_BASE_URL must be an absolute HTTP(S) URL")
        legacy_timeout = _positive_float(
            source.get("LEGACY_API_TIMEOUT_SECONDS"),
            180.0,
        )
        requested_ttl = _positive_int(
            source.get("IDEMPOTENCY_TTL_SECONDS"),
            86_400,
        )
        return cls(
            security=SecuritySettings.from_env(source),
            legacy_api_base_url=legacy_url,
            legacy_timeout_seconds=legacy_timeout,
            redis_url=source.get("REDIS_URL") or None,
            idempotency_ttl_seconds=max(requested_ttl, ceil(legacy_timeout) + 60),
        )
