"""Append-only, sanitized security audit events."""
from __future__ import annotations

import hashlib
import logging
import math
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypeAlias

from ubt_os.api.errors import ApiProblem

logger = logging.getLogger("ubt_os.services.security_audit")

ActorType = Literal[
    "dashboard_user",
    "telegram_user",
    "service",
    "anonymous",
]
AuditOutcome = Literal["requested", "succeeded", "denied", "failed"]
MetadataValue: TypeAlias = str | int | float | bool | None

_EVENT_TYPE_PATTERN = re.compile(r"^[a-z][a-z0-9_.-]{2,99}$")
_RESOURCE_TYPE_PATTERN = re.compile(r"^[a-z][a-z0-9_.-]{0,99}$")
_METADATA_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_FORBIDDEN_METADATA_FRAGMENTS = (
    "authorization",
    "cookie",
    "credential",
    "key",
    "password",
    "secret",
    "session",
    "token",
)


class SecurityAuditUnavailable(RuntimeError):
    """A required durable audit event could not be persisted."""


class SecurityAuditWriter(Protocol):
    async def record(self, event: SecurityAuditEvent) -> None: ...


def _bounded_optional(value: str | None, *, name: str) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    if not normalized or len(normalized) > 200:
        raise ValueError(f"{name} must contain 1-200 characters")
    return normalized


def _safe_metadata(
    metadata: Mapping[str, MetadataValue] | None,
) -> dict[str, MetadataValue]:
    safe: dict[str, MetadataValue] = {}
    for key, value in (metadata or {}).items():
        normalized_key = key.strip().lower()
        if (
            _METADATA_KEY_PATTERN.fullmatch(normalized_key) is None
            or any(
                fragment in normalized_key
                for fragment in _FORBIDDEN_METADATA_FRAGMENTS
            )
        ):
            raise ValueError("Audit metadata key is not allowed")
        if isinstance(value, str):
            if len(value) > 200 or "\x00" in value:
                raise ValueError("Audit metadata string is invalid")
        elif isinstance(value, float) and not math.isfinite(value):
            raise ValueError("Audit metadata number is invalid")
        elif value is not None and not isinstance(value, (int, float, bool)):
            raise ValueError("Audit metadata value is not scalar")
        safe[normalized_key] = value
    if len(safe) > 20:
        raise ValueError("Audit metadata has too many fields")
    return safe


@dataclass(frozen=True, slots=True)
class SecurityAuditEvent:
    event_key: str
    event_type: str
    actor_type: ActorType
    actor_id: str | None
    trace_id: str
    outcome: AuditOutcome
    resource_type: str | None
    resource_id: str | None
    metadata: dict[str, MetadataValue]

    @classmethod
    def create(
        cls,
        *,
        event_type: str,
        actor_type: ActorType,
        actor_id: str | None,
        trace_id: str,
        outcome: AuditOutcome,
        correlation_key: str,
        resource_type: str | None = None,
        resource_id: str | None = None,
        metadata: Mapping[str, MetadataValue] | None = None,
    ) -> SecurityAuditEvent:
        normalized_event_type = event_type.strip().lower()
        normalized_resource_type = (
            resource_type.strip().lower() if resource_type is not None else None
        )
        normalized_actor_id = _bounded_optional(actor_id, name="actor_id")
        normalized_trace_id = _bounded_optional(trace_id, name="trace_id")
        normalized_resource_id = _bounded_optional(
            resource_id,
            name="resource_id",
        )
        if _EVENT_TYPE_PATTERN.fullmatch(normalized_event_type) is None:
            raise ValueError("Audit event type is invalid")
        if (
            normalized_resource_type is not None
            and _RESOURCE_TYPE_PATTERN.fullmatch(normalized_resource_type) is None
        ):
            raise ValueError("Audit resource type is invalid")
        if normalized_trace_id is None:
            raise ValueError("trace_id is required")
        if not correlation_key or len(correlation_key) > 1024:
            raise ValueError("Audit correlation key is invalid")
        event_key = hashlib.sha256(
            "\0".join(
                (
                    normalized_event_type,
                    actor_type,
                    normalized_actor_id or "",
                    correlation_key,
                    outcome,
                )
            ).encode("utf-8")
        ).hexdigest()
        pseudonymous_resource_id = (
            "sha256:"
            + hashlib.sha256(normalized_resource_id.encode("utf-8")).hexdigest()
            if normalized_resource_id is not None
            else None
        )
        return cls(
            event_key=event_key,
            event_type=normalized_event_type,
            actor_type=actor_type,
            actor_id=normalized_actor_id,
            trace_id=normalized_trace_id,
            outcome=outcome,
            resource_type=normalized_resource_type,
            resource_id=pseudonymous_resource_id,
            metadata=_safe_metadata(metadata),
        )

    def as_row(self) -> dict[str, Any]:
        return {
            "event_key": self.event_key,
            "event_type": self.event_type,
            "actor_type": self.actor_type,
            "actor_id": self.actor_id,
            "trace_id": self.trace_id,
            "outcome": self.outcome,
            "resource_type": self.resource_type,
            "resource_id": self.resource_id,
            "metadata": self.metadata,
        }


class LoggingSecurityAuditWriter:
    """Compatibility sink used until the durable audit flag is enabled."""

    async def record(self, event: SecurityAuditEvent) -> None:
        logger.info(
            "security_audit_event",
            extra={
                "event_key": event.event_key,
                "event_type": event.event_type,
                "actor_type": event.actor_type,
                "actor_id": event.actor_id,
                "trace_id": event.trace_id,
                "outcome": event.outcome,
                "resource_type": event.resource_type,
                "resource_id": event.resource_id,
                "metadata": event.metadata,
            },
        )


class SupabaseSecurityAuditWriter:
    """Durable service-role writer for the append-only audit table."""

    def __init__(self, data_client: Any) -> None:
        self._data_client = data_client

    async def record(self, event: SecurityAuditEvent) -> None:
        try:
            await self._data_client.insert_rows(
                "security_audit_events",
                event.as_row(),
                trace_id=event.trace_id,
                ignore_duplicates=True,
                on_conflict="event_key",
            )
        except ApiProblem:
            logger.error(
                "security_audit_persist_failed",
                extra={
                    "event_type": event.event_type,
                    "trace_id": event.trace_id,
                    "outcome": event.outcome,
                },
            )
            raise SecurityAuditUnavailable(
                "Security audit service is unavailable"
            ) from None


async def require_security_audit(
    writer: SecurityAuditWriter,
    event: SecurityAuditEvent,
) -> None:
    try:
        await writer.record(event)
    except SecurityAuditUnavailable:
        raise ApiProblem(
            503,
            "security_audit_unavailable",
            "Security audit service is unavailable",
        ) from None


async def execute_audited_idempotent(
    *,
    writer: SecurityAuditWriter,
    idempotency_store: Any,
    route: str,
    key: str,
    payload: dict[str, Any],
    operation: Callable[[], Awaitable[dict[str, Any]]],
    event_type: str,
    actor_id: str,
    trace_id: str,
    resource_type: str,
    resource_id: str | None = None,
) -> dict[str, Any]:
    """Require an audit intent before one idempotent privileged operation."""

    def event(
        outcome: AuditOutcome,
        metadata: Mapping[str, MetadataValue] | None = None,
    ) -> SecurityAuditEvent:
        return SecurityAuditEvent.create(
            event_type=event_type,
            actor_type="dashboard_user",
            actor_id=actor_id,
            trace_id=trace_id,
            outcome=outcome,
            correlation_key=key,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata=metadata,
        )

    async def audited_operation() -> dict[str, Any]:
        await require_security_audit(writer, event("requested"))
        try:
            return await operation()
        except Exception as exc:
            error_code = exc.code if isinstance(exc, ApiProblem) else "internal_error"
            try:
                await require_security_audit(
                    writer,
                    event("failed", {"error_code": error_code}),
                )
            except ApiProblem:
                logger.error(
                    "security_audit_failure_event_persist_failed",
                    extra={"event_type": event_type, "trace_id": trace_id},
                )
            raise

    result = await idempotency_store.execute(
        route=route,
        key=key,
        payload=payload,
        operation=audited_operation,
    )
    submitted = result.get("submitted")
    metadata: dict[str, MetadataValue] = {}
    if isinstance(submitted, int) and not isinstance(submitted, bool):
        metadata["submitted"] = submitted
    await require_security_audit(
        writer,
        event("succeeded", metadata),
    )
    return result
