"""Fail-closed adapter contract for canonical Phase 6 publishing."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from ubt_os.services.job_errors import (
    sanitize_job_error_summary,
    validate_job_result,
)

DeliveryStatus = Literal["pending", "confirmed", "failed"]
_ERROR_CODE = re.compile(r"^[a-z][a-z0-9_.-]{1,99}$")


@dataclass(frozen=True, slots=True)
class AdapterCapabilities:
    supports_draft: bool
    supports_schedule: bool
    supports_cancel: bool
    supports_metrics: bool
    supports_token_refresh: bool
    idempotent_publish: bool
    asynchronous_confirmation: bool


@dataclass(frozen=True, slots=True)
class PublicationResult:
    status: DeliveryStatus
    response_snapshot: dict[str, Any]
    remote_request_id: str | None = None
    platform_post_id: str | None = None
    post_url: str | None = None
    poll_after_seconds: int = 30

    def __post_init__(self) -> None:
        validate_job_result(self.response_snapshot)
        if not 1 <= self.poll_after_seconds <= 3600:
            raise ValueError("poll_after_seconds is invalid")
        if self.status == "pending":
            if not self.remote_request_id or self.platform_post_id:
                raise ValueError("Pending publication requires only a request ID")
        elif self.status == "confirmed":
            if not self.platform_post_id:
                raise ValueError("Confirmed publication requires a real post ID")
        elif self.status == "failed":
            if self.platform_post_id:
                raise ValueError("Failed publication cannot contain a post ID")


@dataclass(frozen=True, slots=True)
class NormalizedPublicationError:
    code: str
    summary: str
    safe_to_retry: bool
    response_snapshot: dict[str, Any]

    def __post_init__(self) -> None:
        if _ERROR_CODE.fullmatch(self.code) is None:
            raise ValueError("Publication error code is invalid")
        object.__setattr__(
            self,
            "summary",
            sanitize_job_error_summary(self.summary)[:1000],
        )
        validate_job_result(self.response_snapshot)


class PublicationAdapter(Protocol):
    """Unified provider boundary; implementations never mutate database state."""

    adapter_key: str

    async def validate_connection(
        self,
        connection: dict[str, Any],
    ) -> bool: ...

    async def fetch_capabilities(
        self,
        connection: dict[str, Any],
    ) -> AdapterCapabilities: ...

    async def create_draft(
        self,
        delivery: dict[str, Any],
    ) -> PublicationResult: ...

    async def schedule(
        self,
        delivery: dict[str, Any],
    ) -> PublicationResult: ...

    async def publish(
        self,
        delivery: dict[str, Any],
    ) -> PublicationResult: ...

    async def fetch_status(
        self,
        delivery: dict[str, Any],
        remote_request_id: str,
    ) -> PublicationResult: ...

    async def fetch_post_id(
        self,
        delivery: dict[str, Any],
        remote_request_id: str,
    ) -> str | None: ...

    async def cancel(
        self,
        delivery: dict[str, Any],
    ) -> bool: ...

    async def fetch_metrics(
        self,
        delivery: dict[str, Any],
    ) -> dict[str, Any]: ...

    async def refresh_credentials(
        self,
        connection: dict[str, Any],
    ) -> bool: ...

    def normalize_error(self, error: Exception) -> NormalizedPublicationError: ...


class PublicationAdapterRegistry:
    """Explicit registry: an unknown or duplicate adapter fails closed."""

    def __init__(self) -> None:
        self._adapters: dict[str, PublicationAdapter] = {}

    def register(self, adapter: PublicationAdapter) -> None:
        key = adapter.adapter_key.strip().lower()
        if not key or key in self._adapters:
            raise ValueError("Publication adapter key is invalid or duplicated")
        self._adapters[key] = adapter

    def resolve(self, adapter_key: str) -> PublicationAdapter:
        key = adapter_key.strip().lower()
        try:
            return self._adapters[key]
        except KeyError:
            raise LookupError("Publication adapter is not registered") from None
