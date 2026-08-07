"""Repository-only Account Fleet, Calendar and Publication Core.

The module contains provider-neutral contracts and deterministic in-memory
orchestration.  It deliberately has no network, credential, scheduler or
platform SDK dependency; runtime adapters can implement the ports later.
"""
from __future__ import annotations

import hashlib
import json
import asyncio
import inspect
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any, Protocol, cast

from ubt_os.services.publication_adapters import (
    NormalizedPublicationError,
    PublicationAdapter as CanonicalPublicationAdapter,
    PublicationResult as CanonicalPublicationResult,
)


class PublicationCoreError(ValueError):
    """Base error for fail-closed repository publication contracts."""


class BoundaryViolation(PublicationCoreError):
    """An object from another workspace/project/subproject was supplied."""


class CapabilityViolation(PublicationCoreError):
    """The account or adapter cannot perform the requested operation."""


class DuplicatePublicationError(PublicationCoreError):
    """An idempotency key was reused with a different request fingerprint."""


class InvalidPublicationTransition(PublicationCoreError):
    """A lifecycle transition is not valid for the current state."""


class AccountHealth(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    PAUSED = "paused"
    BLOCKED = "blocked"


class AccountSafetyState(StrEnum):
    NORMAL = "normal"
    WARMUP = "warmup"
    RATE_LIMITED = "rate_limited"
    MANUAL_REVIEW = "manual_review"
    PAUSED = "paused"


@dataclass(frozen=True, slots=True)
class AccountRecord:
    account_id: str
    workspace_id: str
    project_id: str
    subproject_id: str | None
    capabilities: frozenset[str]
    health: AccountHealth = AccountHealth.HEALTHY
    safety: AccountSafetyState = AccountSafetyState.NORMAL
    #: Why `health`/`safety` are what they are, from the last assessment.
    #: Stored on the record because a health state with no reason cannot be
    #: argued with — an operator looking at a blocked account later, not at
    #: assessment time, still needs to know which signal blocked it.
    health_reasons: tuple[str, ...] = ()
    daily_quota: int | None = None
    used_today: int = 0

    def __post_init__(self) -> None:
        if not self.account_id.strip() or not self.workspace_id.strip() or not self.project_id.strip():
            raise ValueError("account and project boundaries are required")
        if self.subproject_id is not None and not self.subproject_id.strip():
            raise ValueError("subproject_id must not be blank")
        if not self.capabilities or any(not item.strip() for item in self.capabilities):
            raise ValueError("account capabilities are required")
        if self.daily_quota is not None and self.daily_quota < 0:
            raise ValueError("daily_quota cannot be negative")
        if self.used_today < 0:
            raise ValueError("used_today cannot be negative")

    @property
    def publishable(self) -> bool:
        return (
            self.health in {AccountHealth.HEALTHY, AccountHealth.DEGRADED}
            and self.safety is AccountSafetyState.NORMAL
            and (self.daily_quota is None or self.used_today < self.daily_quota)
        )

    def snapshot(self) -> dict[str, object]:
        return {
            "account_id": self.account_id,
            "workspace_id": self.workspace_id,
            "project_id": self.project_id,
            "subproject_id": self.subproject_id,
            "capabilities": sorted(self.capabilities),
            "health": self.health.value,
            "safety": self.safety.value,
            "daily_quota": self.daily_quota,
            "used_today": self.used_today,
        }

    @classmethod
    def from_snapshot(cls, value: Mapping[str, object]) -> AccountRecord:
        return cls(
            account_id=str(value["account_id"]),
            workspace_id=str(value["workspace_id"]),
            project_id=str(value["project_id"]),
            subproject_id=str(value["subproject_id"]) if value.get("subproject_id") is not None else None,
            capabilities=frozenset(str(item) for item in cast(Iterable[object], value["capabilities"])),
            health=AccountHealth(str(value["health"])),
            safety=AccountSafetyState(str(value["safety"])),
            daily_quota=int(str(value["daily_quota"])) if value.get("daily_quota") is not None else None,
            used_today=int(str(value["used_today"])),
        )


@dataclass(frozen=True, slots=True)
class AccountPage:
    items: tuple[AccountRecord, ...]
    next_cursor: str | None
    total: int


class AccountFleet:
    """Deterministic fleet registry with scope checks and bounded pages."""

    MAX_PAGE_SIZE = 1_000

    def __init__(self) -> None:
        self._accounts: dict[str, AccountRecord] = {}

    def register(self, account: AccountRecord) -> AccountRecord:
        if account.account_id in self._accounts:
            raise DuplicatePublicationError("account_id is already registered")
        self._accounts[account.account_id] = account
        return account

    def get(
        self,
        account_id: str,
        *,
        workspace_id: str,
        project_id: str,
        subproject_id: str | None = None,
    ) -> AccountRecord:
        try:
            account = self._accounts[account_id]
        except KeyError:
            raise BoundaryViolation("account is not registered") from None
        self._check_scope(account, workspace_id, project_id, subproject_id)
        return account

    def update(self, account: AccountRecord) -> AccountRecord:
        existing = self._accounts.get(account.account_id)
        if existing is None:
            raise BoundaryViolation("account is not registered")
        if (existing.workspace_id, existing.project_id, existing.subproject_id) != (
            account.workspace_id,
            account.project_id,
            account.subproject_id,
        ):
            raise BoundaryViolation("account boundary is immutable")
        self._accounts[account.account_id] = account
        return account

    def record_publication(self, account_id: str, *, workspace_id: str, project_id: str, subproject_id: str | None) -> AccountRecord:
        account = self.get(
            account_id,
            workspace_id=workspace_id,
            project_id=project_id,
            subproject_id=subproject_id,
        )
        return self.update(replace(account, used_today=account.used_today + 1))

    def page(
        self,
        *,
        workspace_id: str,
        project_id: str | None = None,
        subproject_id: str | None = None,
        cursor: str | None = None,
        limit: int = 100,
    ) -> AccountPage:
        if not 1 <= limit <= self.MAX_PAGE_SIZE:
            raise ValueError("page size is outside the bounded range")
        if subproject_id is not None and project_id is None:
            raise BoundaryViolation("subproject queries require project_id")
        selected = [
            account
            for account in self._accounts.values()
            if account.workspace_id == workspace_id
            and (project_id is None or account.project_id == project_id)
            and (subproject_id is None or account.subproject_id == subproject_id)
        ]
        selected.sort(key=lambda item: item.account_id)
        offset = self._decode_cursor(cursor, len(selected))
        page = tuple(selected[offset : offset + limit])
        next_cursor = str(offset + limit) if offset + limit < len(selected) else None
        return AccountPage(items=page, next_cursor=next_cursor, total=len(selected))

    def batches(
        self,
        *,
        workspace_id: str,
        project_id: str | None = None,
        subproject_id: str | None = None,
        batch_size: int = 100,
    ) -> Iterator[tuple[AccountRecord, ...]]:
        cursor: str | None = None
        while True:
            page = self.page(
                workspace_id=workspace_id,
                project_id=project_id,
                subproject_id=subproject_id,
                cursor=cursor,
                limit=batch_size,
            )
            if page.items:
                yield page.items
            if page.next_cursor is None:
                return
            cursor = page.next_cursor

    @staticmethod
    def _decode_cursor(cursor: str | None, total: int) -> int:
        if cursor is None:
            return 0
        try:
            offset = int(cursor)
        except (TypeError, ValueError) as exc:
            raise ValueError("cursor is invalid") from exc
        if not 0 <= offset <= total:
            raise ValueError("cursor is outside the result set")
        return offset

    @staticmethod
    def _check_scope(account: AccountRecord, workspace_id: str, project_id: str, subproject_id: str | None) -> None:
        if account.workspace_id != workspace_id or account.project_id != project_id:
            raise BoundaryViolation("account scope mismatch")
        if account.subproject_id != subproject_id:
            raise BoundaryViolation("account subproject mismatch")

    def snapshot(self) -> tuple[dict[str, object], ...]:
        return tuple(account.snapshot() for account in sorted(self._accounts.values(), key=lambda item: item.account_id))

    @classmethod
    def from_snapshot(cls, values: Iterable[Mapping[str, object]]) -> AccountFleet:
        fleet = cls()
        for value in values:
            fleet.register(AccountRecord.from_snapshot(value))
        return fleet


class PublicationState(StrEnum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    QUEUED = "queued"
    PROCESSING = "processing"
    PENDING_CONFIRMATION = "pending_confirmation"
    CONFIRMED = "confirmed"
    CANCELED = "canceled"
    FAILED = "failed"


class ObservationStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class PublicationCapabilities:
    supports_schedule: bool
    supports_cancel: bool
    asynchronous_confirmation: bool
    idempotent_publish: bool


@dataclass(frozen=True, slots=True)
class PublicationObservation:
    status: ObservationStatus
    response: Mapping[str, object]
    remote_request_id: str | None = None
    platform_post_id: str | None = None
    post_url: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False

    def __post_init__(self) -> None:
        if self.status is ObservationStatus.PENDING:
            if not self.remote_request_id or self.platform_post_id:
                raise ValueError("pending observation requires only remote request ID")
        elif self.status is ObservationStatus.CONFIRMED:
            if not self.platform_post_id:
                raise ValueError("confirmed observation requires platform post ID")
        elif self.status is ObservationStatus.FAILED:
            if self.platform_post_id or not self.error_code or not self.error_message:
                raise ValueError("failed observation requires normalized error and no post ID")
        if self.error_message is not None and len(self.error_message) > 1_000:
            raise ValueError("error message is too long")
        if self.remote_request_id is not None and self.platform_post_id is not None and self.remote_request_id == self.platform_post_id:
            raise ValueError("remote request ID and platform post ID must remain distinct")


@dataclass(frozen=True, slots=True)
class PublicationRequest:
    publication_id: str
    workspace_id: str
    project_id: str
    subproject_id: str | None
    account_id: str
    content_ref: str
    adapter_key: str
    idempotency_key: str
    scheduled_for: datetime | None = None

    def __post_init__(self) -> None:
        values = (self.publication_id, self.workspace_id, self.project_id, self.account_id, self.content_ref, self.adapter_key, self.idempotency_key)
        if any(not value.strip() for value in values):
            raise ValueError("publication identifiers are required")
        if self.subproject_id is not None and not self.subproject_id.strip():
            raise ValueError("subproject_id must not be blank")
        if self.scheduled_for is not None and self.scheduled_for.tzinfo is None:
            raise ValueError("scheduled_for must be timezone-aware")


@dataclass(frozen=True, slots=True)
class PublicationRecord:
    request: PublicationRequest
    state: PublicationState = PublicationState.DRAFT
    remote_request_id: str | None = None
    confirmed_platform_post_id: str | None = None
    post_url: str | None = None
    attempts: int = 0
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False
    scheduled_for: datetime | None = None

    def __post_init__(self) -> None:
        if self.attempts < 0:
            raise ValueError("attempts cannot be negative")
        if self.state is PublicationState.CONFIRMED and not self.confirmed_platform_post_id:
            raise ValueError("confirmed publication requires platform post ID")
        if self.state is PublicationState.PENDING_CONFIRMATION and not self.remote_request_id:
            raise ValueError("pending publication requires remote request ID")
        if self.state is PublicationState.FAILED and (not self.error_code or not self.error_message):
            raise ValueError("failed publication requires an error")


class CorePublicationPort(Protocol):
    """Explicit sync bridge port; concrete bridges map the canonical async adapter."""

    adapter_key: str
    capabilities: PublicationCapabilities

    def validate(self, request: PublicationRequest, account: AccountRecord) -> None: ...

    def create(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation: ...

    def create_draft(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation: ...

    def schedule(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation: ...

    def publish(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation: ...

    def poll(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str) -> PublicationObservation: ...

    def cancel(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str | None) -> bool: ...

    def delete(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str | None) -> bool: ...

    def validate_connection(self, connection: Mapping[str, object]) -> bool: ...

    def fetch_capabilities(self, connection: Mapping[str, object]) -> PublicationCapabilities: ...

    def fetch_status(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str) -> PublicationObservation: ...

    def fetch_post_id(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str) -> str | None: ...

    def fetch_metrics(self, request: PublicationRequest, account: AccountRecord) -> Mapping[str, object]: ...

    def refresh_credentials(self, connection: Mapping[str, object]) -> bool: ...

    def normalize_error(self, error: Exception) -> NormalizedPublicationError: ...


class CanonicalAdapterBridge:
    """Concrete sync bridge for the canonical async service adapter contract."""

    def __init__(self, canonical_adapter: CanonicalPublicationAdapter, *, connection: Mapping[str, object] | None = None) -> None:
        self.canonical_adapter = canonical_adapter
        self.connection = dict(connection or {})
        self.adapter_key = canonical_adapter.adapter_key
        self.capabilities = self._capabilities()

    def _run(self, awaitable: Any) -> Any:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(awaitable)
        if inspect.iscoroutine(awaitable):
            awaitable.close()
        raise RuntimeError("CanonicalAdapterBridge cannot block an active event loop")

    def _delivery(self, request: PublicationRequest, account: AccountRecord, *, remote_request_id: str | None = None) -> dict[str, object]:
        return {
            "publication": {"id": request.publication_id, "remote_request_id": remote_request_id},
            "account": {"id": account.account_id, "workspace_id": account.workspace_id, "project_id": account.project_id},
            "connection": self.connection,
            "content_ref": request.content_ref,
        }

    def _capabilities(self) -> PublicationCapabilities:
        capabilities = self._run(self.canonical_adapter.fetch_capabilities(self.connection))
        return PublicationCapabilities(
            supports_schedule=capabilities.supports_schedule,
            supports_cancel=capabilities.supports_cancel,
            asynchronous_confirmation=capabilities.asynchronous_confirmation,
            idempotent_publish=capabilities.idempotent_publish,
        )

    @staticmethod
    def _observation(result: CanonicalPublicationResult) -> PublicationObservation:
        if result.status == "pending":
            return PublicationObservation(status=ObservationStatus.PENDING, remote_request_id=result.remote_request_id, response=result.response_snapshot)
        if result.status == "confirmed":
            return PublicationObservation(status=ObservationStatus.CONFIRMED, platform_post_id=result.platform_post_id, post_url=result.post_url, response=result.response_snapshot)
        return PublicationObservation(status=ObservationStatus.FAILED, error_code="provider_failed", error_message="provider operation failed", retryable=True, response=result.response_snapshot)

    def validate(self, request: PublicationRequest, account: AccountRecord) -> None:
        if not self._run(self.canonical_adapter.validate_connection(self.connection)):
            raise CapabilityViolation("canonical adapter connection validation failed")

    def validate_connection(self, connection: Mapping[str, object]) -> bool:
        return bool(self._run(self.canonical_adapter.validate_connection(dict(connection))))

    def fetch_capabilities(self, connection: Mapping[str, object]) -> PublicationCapabilities:
        capabilities = self._run(self.canonical_adapter.fetch_capabilities(dict(connection)))
        return PublicationCapabilities(capabilities.supports_schedule, capabilities.supports_cancel, capabilities.asynchronous_confirmation, capabilities.idempotent_publish)

    def create(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation:
        return self._observation(self._run(self.canonical_adapter.publish(self._delivery(request, account))))

    def create_draft(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation:
        return self._observation(self._run(self.canonical_adapter.create_draft(self._delivery(request, account))))

    def schedule(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation:
        return self._observation(self._run(self.canonical_adapter.schedule(self._delivery(request, account))))

    def publish(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation:
        return self.create(request, account)

    def poll(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str) -> PublicationObservation:
        return self._observation(self._run(self.canonical_adapter.fetch_status(self._delivery(request, account, remote_request_id=remote_request_id), remote_request_id)))

    def fetch_status(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str) -> PublicationObservation:
        return self.poll(request, account, remote_request_id)

    def fetch_post_id(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str) -> str | None:
        return self._run(self.canonical_adapter.fetch_post_id(self._delivery(request, account, remote_request_id=remote_request_id), remote_request_id))

    def fetch_metrics(self, request: PublicationRequest, account: AccountRecord) -> Mapping[str, object]:
        return self._run(self.canonical_adapter.fetch_metrics(self._delivery(request, account)))

    def refresh_credentials(self, connection: Mapping[str, object]) -> bool:
        return bool(self._run(self.canonical_adapter.refresh_credentials(dict(connection))))

    def cancel(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str | None) -> bool:
        return bool(self._run(self.canonical_adapter.cancel(self._delivery(request, account, remote_request_id=remote_request_id))))

    def delete(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str | None) -> bool:
        return self.cancel(request, account, remote_request_id)

    def normalize_error(self, error: Exception) -> NormalizedPublicationError:
        return self.canonical_adapter.normalize_error(error)


class CorePublicationRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, CorePublicationPort] = {}

    def register(self, adapter: CorePublicationPort) -> None:
        key = adapter.adapter_key.strip().lower()
        if not key or key in self._adapters:
            raise ValueError("adapter key is invalid or duplicated")
        self._adapters[key] = adapter

    def resolve(self, key: str) -> CorePublicationPort:
        try:
            return self._adapters[key.strip().lower()]
        except KeyError:
            raise CapabilityViolation("publication adapter is not registered") from None


@dataclass(frozen=True, slots=True)
class CalendarPolicy:
    daily_cap: int
    interval_minutes: int = 60
    stagger_seconds: int = 0

    def __post_init__(self) -> None:
        if self.daily_cap < 1 or self.interval_minutes < 1 or self.stagger_seconds < 0:
            raise ValueError("calendar policy values are invalid")


@dataclass(frozen=True, slots=True)
class CalendarSlot:
    slot_id: str
    workspace_id: str
    project_id: str
    subproject_id: str | None
    account_id: str
    publication_id: str
    scheduled_for: datetime


class CalendarCore:
    """Deterministic cap, conflict, pause and reschedule planner."""

    def __init__(self) -> None:
        self._slots: dict[str, CalendarSlot] = {}
        self._paused: set[tuple[str, str, str | None]] = set()

    def pause(self, *, workspace_id: str, project_id: str, subproject_id: str | None = None) -> None:
        self._paused.add((workspace_id, project_id, subproject_id))

    def resume(self, *, workspace_id: str, project_id: str, subproject_id: str | None = None) -> None:
        self._paused.discard((workspace_id, project_id, subproject_id))

    def is_paused(self, *, workspace_id: str, project_id: str, subproject_id: str | None) -> bool:
        return (workspace_id, project_id, subproject_id) in self._paused or (workspace_id, project_id, None) in self._paused

    def plan(self, request: PublicationRequest, *, desired_for: datetime, policy: CalendarPolicy, account_ordinal: int = 0) -> datetime:
        if desired_for.tzinfo is None:
            raise ValueError("desired_for must be timezone-aware")
        if self.is_paused(workspace_id=request.workspace_id, project_id=request.project_id, subproject_id=request.subproject_id):
            raise PublicationCoreError("calendar is paused for this project")
        candidate = desired_for + timedelta(seconds=policy.stagger_seconds * max(0, account_ordinal))
        for _ in range(10_000):
            same_day = self._count_day(request, candidate.date())
            if same_day >= policy.daily_cap:
                raise PublicationCoreError("daily publication cap reached")
            conflict = any(slot.account_id == request.account_id and slot.scheduled_for == candidate for slot in self._slots.values())
            if not conflict:
                slot_id = hashlib.sha256(f"{request.publication_id}\0{candidate.isoformat()}".encode()).hexdigest()
                self._slots[request.publication_id] = CalendarSlot(
                    slot_id=slot_id,
                    workspace_id=request.workspace_id,
                    project_id=request.project_id,
                    subproject_id=request.subproject_id,
                    account_id=request.account_id,
                    publication_id=request.publication_id,
                    scheduled_for=candidate,
                )
                return candidate
            candidate += timedelta(minutes=policy.interval_minutes)
        raise PublicationCoreError("calendar conflict search exceeded bounded attempts")

    def reschedule(self, request: PublicationRequest, *, desired_for: datetime, policy: CalendarPolicy, account_ordinal: int = 0) -> datetime:
        previous = self._slots.pop(request.publication_id, None)
        try:
            return self.plan(request, desired_for=desired_for, policy=policy, account_ordinal=account_ordinal)
        except Exception:
            if previous is not None:
                self._slots[request.publication_id] = previous
            raise

    def slot(self, publication_id: str) -> CalendarSlot | None:
        return self._slots.get(publication_id)

    def slots(self, *, workspace_id: str, project_id: str, subproject_id: str | None = None) -> tuple[CalendarSlot, ...]:
        """All planned slots for one project, oldest first.

        Mirrors :meth:`AccountFleet.batches`'s scoping: a caller reads only
        its own project's slots, never the whole calendar. ``subproject_id``
        of ``None`` means every subproject, not only slots with no
        subproject -- the same optional-filter convention
        :func:`~ubt_os.core.control_surfaces_core.content_pipeline_view` uses.
        """
        return tuple(
            sorted(
                (
                    slot
                    for slot in self._slots.values()
                    if slot.workspace_id == workspace_id
                    and slot.project_id == project_id
                    and (subproject_id is None or slot.subproject_id == subproject_id)
                ),
                key=lambda slot: (slot.scheduled_for, slot.publication_id),
            )
        )

    def remove(self, publication_id: str) -> None:
        self._slots.pop(publication_id, None)

    def _count_day(self, request: PublicationRequest, day: date) -> int:
        return sum(
            1
            for slot in self._slots.values()
            if slot.workspace_id == request.workspace_id
            and slot.project_id == request.project_id
            and slot.subproject_id == request.subproject_id
            and slot.scheduled_for.date() == day
        )

    def snapshot(self) -> dict[str, object]:
        return {
            "paused": [list(item) for item in sorted(self._paused, key=str)],
            "slots": [
                {
                    "slot_id": slot.slot_id,
                    "workspace_id": slot.workspace_id,
                    "project_id": slot.project_id,
                    "subproject_id": slot.subproject_id,
                    "account_id": slot.account_id,
                    "publication_id": slot.publication_id,
                    "scheduled_for": slot.scheduled_for.isoformat(),
                }
                for slot in sorted(self._slots.values(), key=lambda item: item.publication_id)
            ],
        }

    @classmethod
    def from_snapshot(cls, value: Mapping[str, object]) -> CalendarCore:
        calendar = cls()
        for paused in cast(Iterable[Iterable[object]], value.get("paused", [])):
            scope = tuple(paused)
            if len(scope) != 3:
                raise ValueError("calendar paused scope is invalid")
            calendar._paused.add((str(scope[0]), str(scope[1]), str(scope[2]) if scope[2] is not None else None))
        for raw in cast(Iterable[Mapping[str, object]], value.get("slots", [])):
            item = dict(raw)
            slot = CalendarSlot(
                slot_id=str(item["slot_id"]),
                workspace_id=str(item["workspace_id"]),
                project_id=str(item["project_id"]),
                subproject_id=str(item["subproject_id"]) if item.get("subproject_id") is not None else None,
                account_id=str(item["account_id"]),
                publication_id=str(item["publication_id"]),
                scheduled_for=datetime.fromisoformat(str(item["scheduled_for"])),
            )
            if slot.publication_id in calendar._slots:
                raise DuplicatePublicationError("calendar snapshot contains duplicate publication")
            calendar._slots[slot.publication_id] = slot
        return calendar


class PublicationCore:
    """Lifecycle orchestrator with replay-safe in-memory repository semantics."""

    def __init__(self, *, fleet: AccountFleet, calendar: CalendarCore, adapters: CorePublicationRegistry, max_attempts: int = 3) -> None:
        if not 1 <= max_attempts <= 10:
            raise ValueError("max_attempts is outside the bounded range")
        self.fleet = fleet
        self.calendar = calendar
        self.adapters = adapters
        self.max_attempts = max_attempts
        self._publications: dict[str, PublicationRecord] = {}
        self._idempotency: dict[str, tuple[str, str]] = {}
        self._remote_requests: dict[str, str] = {}
        self._confirmed_platform_posts: dict[str, str] = {}

    def create_draft(self, request: PublicationRequest) -> PublicationRecord:
        fingerprint = self._fingerprint(request)
        existing_publication = self._publications.get(request.publication_id)
        if existing_publication is not None:
            if existing_publication.request.idempotency_key == request.idempotency_key and self._fingerprint(existing_publication.request) == fingerprint:
                return existing_publication
            raise DuplicatePublicationError("publication_id is already registered")
        existing = self._idempotency.get(request.idempotency_key)
        if existing is not None:
            existing_id, existing_fingerprint = existing
            if existing_fingerprint != fingerprint:
                raise DuplicatePublicationError("idempotency key fingerprint mismatch")
            return self._publications[existing_id]
        self.fleet.get(
            request.account_id,
            workspace_id=request.workspace_id,
            project_id=request.project_id,
            subproject_id=request.subproject_id,
        )
        self.adapters.resolve(request.adapter_key)
        record = PublicationRecord(request=request)
        self._publications[request.publication_id] = record
        self._idempotency[request.idempotency_key] = (request.publication_id, fingerprint)
        return record

    def get(self, publication_id: str, *, workspace_id: str, project_id: str, subproject_id: str | None) -> PublicationRecord:
        try:
            record = self._publications[publication_id]
        except KeyError:
            raise BoundaryViolation("publication is not registered") from None
        request = record.request
        if (request.workspace_id, request.project_id, request.subproject_id) != (workspace_id, project_id, subproject_id):
            raise BoundaryViolation("publication scope mismatch")
        return record

    def schedule(self, publication_id: str, *, workspace_id: str, project_id: str, subproject_id: str | None, desired_for: datetime, policy: CalendarPolicy, account_ordinal: int = 0) -> PublicationRecord:
        record = self.get(publication_id, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id)
        if record.state not in {PublicationState.DRAFT, PublicationState.SCHEDULED}:
            raise InvalidPublicationTransition("publication cannot be scheduled from current state")
        adapter = self.adapters.resolve(record.request.adapter_key)
        account = self.fleet.get(record.request.account_id, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id)
        if "schedule" not in account.capabilities:
            raise CapabilityViolation("account lacks schedule capability")
        if not adapter.capabilities.supports_schedule:
            raise CapabilityViolation("adapter does not support scheduling")
        scheduled_for = self.calendar.plan(record.request, desired_for=desired_for, policy=policy, account_ordinal=account_ordinal)
        updated = replace(record, state=PublicationState.SCHEDULED, scheduled_for=scheduled_for)
        self._publications[publication_id] = updated
        return updated

    def reschedule(self, publication_id: str, *, workspace_id: str, project_id: str, subproject_id: str | None, desired_for: datetime, policy: CalendarPolicy, account_ordinal: int = 0) -> PublicationRecord:
        record = self.get(publication_id, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id)
        if record.state is not PublicationState.SCHEDULED:
            raise InvalidPublicationTransition("only scheduled publications can be rescheduled")
        scheduled_for = self.calendar.reschedule(record.request, desired_for=desired_for, policy=policy, account_ordinal=account_ordinal)
        updated = replace(record, scheduled_for=scheduled_for)
        self._publications[publication_id] = updated
        return updated

    def queue_due(self, *, now: datetime) -> tuple[PublicationRecord, ...]:
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        queued: list[PublicationRecord] = []
        for record in tuple(self._publications.values()):
            if record.state is PublicationState.SCHEDULED and record.scheduled_for is not None and record.scheduled_for <= now:
                if self.calendar.is_paused(workspace_id=record.request.workspace_id, project_id=record.request.project_id, subproject_id=record.request.subproject_id):
                    continue
                updated = replace(record, state=PublicationState.QUEUED)
                self._publications[record.request.publication_id] = updated
                queued.append(updated)
        return tuple(queued)

    def process(self, publication_id: str, *, workspace_id: str, project_id: str, subproject_id: str | None) -> PublicationRecord:
        record = self.get(publication_id, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id)
        if record.state not in {PublicationState.QUEUED, PublicationState.PENDING_CONFIRMATION, PublicationState.PROCESSING}:
            raise InvalidPublicationTransition("publication is not ready for processing")
        account = self.fleet.get(record.request.account_id, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id)
        if not account.publishable:
            raise CapabilityViolation("account is not publishable in its current health or safety state")
        adapter = self.adapters.resolve(record.request.adapter_key)
        if not adapter.capabilities.idempotent_publish:
            raise CapabilityViolation("adapter must guarantee idempotent publication")
        processing = replace(record, state=PublicationState.PROCESSING, attempts=record.attempts + 1)
        self._publications[publication_id] = processing
        try:
            adapter.validate(record.request, account)
            if record.state is PublicationState.PENDING_CONFIRMATION:
                if not record.remote_request_id:
                    raise InvalidPublicationTransition("pending publication has no remote request ID")
                observation = adapter.poll(record.request, account, record.remote_request_id)
            else:
                observation = adapter.create(record.request, account)
            return self._apply_observation(processing, observation)
        except Exception as exc:
            return self._fail(processing, exc)

    def retry(self, publication_id: str, *, workspace_id: str, project_id: str, subproject_id: str | None) -> PublicationRecord:
        record = self.get(publication_id, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id)
        if record.state is not PublicationState.FAILED or not record.retryable:
            raise InvalidPublicationTransition("only retryable failures can be retried")
        if record.attempts >= self.max_attempts:
            raise InvalidPublicationTransition("publication retry limit reached")
        updated = replace(record, state=PublicationState.QUEUED, error_code=None, error_message=None, retryable=False)
        self._publications[publication_id] = updated
        return updated

    def cancel(self, publication_id: str, *, workspace_id: str, project_id: str, subproject_id: str | None) -> PublicationRecord:
        record = self.get(publication_id, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id)
        if record.state in {PublicationState.CONFIRMED, PublicationState.CANCELED, PublicationState.PROCESSING}:
            raise InvalidPublicationTransition("publication cannot be canceled from current state")
        adapter = self.adapters.resolve(record.request.adapter_key)
        if record.state is PublicationState.PENDING_CONFIRMATION and not adapter.capabilities.supports_cancel:
            raise CapabilityViolation("adapter does not support cancel")
        if record.state is PublicationState.PENDING_CONFIRMATION and not adapter.cancel(record.request, self.fleet.get(record.request.account_id, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id), record.remote_request_id):
            raise PublicationCoreError("adapter rejected cancellation")
        self.calendar.remove(publication_id)
        updated = replace(record, state=PublicationState.CANCELED)
        self._publications[publication_id] = updated
        return updated

    def page(self, *, workspace_id: str, project_id: str | None = None, cursor: str | None = None, limit: int = 100) -> tuple[tuple[PublicationRecord, ...], str | None]:
        if not 1 <= limit <= 1_000:
            raise ValueError("publication page size is outside the bounded range")
        rows = sorted(
            (record for record in self._publications.values() if record.request.workspace_id == workspace_id and (project_id is None or record.request.project_id == project_id)),
            key=lambda item: item.request.publication_id,
        )
        offset = AccountFleet._decode_cursor(cursor, len(rows))
        values = tuple(rows[offset : offset + limit])
        return values, (str(offset + limit) if offset + limit < len(rows) else None)

    def _apply_observation(self, record: PublicationRecord, observation: PublicationObservation) -> PublicationRecord:
        attempts = record.attempts
        if observation.status is ObservationStatus.PENDING:
            existing_remote = self._remote_requests.get(str(observation.remote_request_id))
            if existing_remote is not None and existing_remote != record.request.publication_id:
                raise DuplicatePublicationError("remote request ID is already bound to another publication")
            self._remote_requests[str(observation.remote_request_id)] = record.request.publication_id
            updated = replace(record, state=PublicationState.PENDING_CONFIRMATION, remote_request_id=observation.remote_request_id, attempts=attempts)
        elif observation.status is ObservationStatus.CONFIRMED:
            existing_post = self._confirmed_platform_posts.get(str(observation.platform_post_id))
            if existing_post is not None and existing_post != record.request.publication_id:
                raise DuplicatePublicationError("platform post ID is already bound to another publication")
            self._confirmed_platform_posts[str(observation.platform_post_id)] = record.request.publication_id
            try:
                self.fleet.record_publication(record.request.account_id, workspace_id=record.request.workspace_id, project_id=record.request.project_id, subproject_id=record.request.subproject_id)
            except Exception as exc:
                updated = replace(record, state=PublicationState.CONFIRMED, confirmed_platform_post_id=observation.platform_post_id, post_url=observation.post_url, attempts=attempts, error_code="account_reconciliation_required", error_message=_safe_error_message(exc), retryable=False)
                self._publications[record.request.publication_id] = updated
                return updated
            updated = replace(record, state=PublicationState.CONFIRMED, confirmed_platform_post_id=observation.platform_post_id, post_url=observation.post_url, attempts=attempts)
        elif observation.status is ObservationStatus.FAILED:
            if not observation.error_code or not observation.error_message:
                raise ValueError("failed observation is missing normalized error")
            updated = replace(record, state=PublicationState.FAILED, attempts=attempts, error_code=observation.error_code, error_message=observation.error_message, retryable=observation.retryable)
        else:
            raise ValueError("unsupported publication observation status")
        self._publications[record.request.publication_id] = updated
        return updated

    def _fail(self, record: PublicationRecord, error: Exception) -> PublicationRecord:
        adapter = self.adapters.resolve(record.request.adapter_key)
        try:
            normalized = adapter.normalize_error(error)
            code = normalized.code
            retryable = normalized.safe_to_retry
        except Exception:
            code = "publication_core_error" if isinstance(error, PublicationCoreError) else "provider_error"
            retryable = not isinstance(error, PublicationCoreError)
        updated = replace(record, state=PublicationState.FAILED, attempts=record.attempts, error_code=str(code)[:100], error_message=_safe_error_message(error), retryable=bool(retryable))
        self._publications[record.request.publication_id] = updated
        return updated

    def snapshot(self) -> dict[str, object]:
        return {
            "max_attempts": self.max_attempts,
            "fleet": list(self.fleet.snapshot()),
            "calendar": self.calendar.snapshot(),
            "publications": [self._record_snapshot(record) for record in sorted(self._publications.values(), key=lambda item: item.request.publication_id)],
            "idempotency": [list(item) for item in sorted(self._idempotency.items())],
            "remote_requests": [list(item) for item in sorted(self._remote_requests.items())],
            "confirmed_platform_posts": [list(item) for item in sorted(self._confirmed_platform_posts.items())],
        }

    @classmethod
    def from_snapshot(cls, value: Mapping[str, object], *, adapters: CorePublicationRegistry) -> PublicationCore:
        fleet = AccountFleet.from_snapshot(cast(Iterable[Mapping[str, object]], value.get("fleet", [])))
        calendar = CalendarCore.from_snapshot(cast(Mapping[str, object], value.get("calendar", {})))
        core = cls(fleet=fleet, calendar=calendar, adapters=adapters, max_attempts=int(str(value.get("max_attempts", 3))))
        for raw in cast(Iterable[Mapping[str, object]], value.get("publications", [])):
            item = dict(raw)
            request = PublicationRequest(
                publication_id=str(item["publication_id"]),
                workspace_id=str(item["workspace_id"]),
                project_id=str(item["project_id"]),
                subproject_id=str(item["subproject_id"]) if item.get("subproject_id") is not None else None,
                account_id=str(item["account_id"]),
                content_ref=str(item["content_ref"]),
                adapter_key=str(item["adapter_key"]),
                idempotency_key=str(item["idempotency_key"]),
                scheduled_for=datetime.fromisoformat(str(item["request_scheduled_for"])) if item.get("request_scheduled_for") is not None else None,
            )
            state = PublicationState(str(item["state"]))
            if state is PublicationState.PROCESSING:
                state = PublicationState.QUEUED
            record = PublicationRecord(
                request=request,
                state=state,
                remote_request_id=str(item["remote_request_id"]) if item.get("remote_request_id") is not None else None,
                confirmed_platform_post_id=str(item["confirmed_platform_post_id"]) if item.get("confirmed_platform_post_id") is not None else None,
                post_url=str(item["post_url"]) if item.get("post_url") is not None else None,
                attempts=int(str(item["attempts"])),
                error_code=str(item["error_code"]) if item.get("error_code") is not None else None,
                error_message=str(item["error_message"]) if item.get("error_message") is not None else None,
                retryable=bool(item["retryable"]),
                scheduled_for=datetime.fromisoformat(str(item["scheduled_for"])) if item.get("scheduled_for") is not None else None,
            )
            if request.publication_id in core._publications:
                raise DuplicatePublicationError("publication snapshot contains duplicate ID")
            core._publications[request.publication_id] = record
        for pair in cast(Iterable[Iterable[Any]], value.get("idempotency", [])):
            key, fingerprint = pair
            values = list(fingerprint)
            if len(values) != 2:
                raise ValueError("idempotency snapshot is invalid")
            core._idempotency[str(key)] = (str(values[0]), str(values[1]))
        for pair in cast(Iterable[Iterable[Any]], value.get("remote_requests", [])):
            key, publication_id = pair
            core._remote_requests[str(key)] = str(publication_id)
        for pair in cast(Iterable[Iterable[Any]], value.get("confirmed_platform_posts", [])):
            key, publication_id = pair
            core._confirmed_platform_posts[str(key)] = str(publication_id)
        return core

    @staticmethod
    def _record_snapshot(record: PublicationRecord) -> dict[str, object]:
        request = record.request
        return {
            "publication_id": request.publication_id,
            "workspace_id": request.workspace_id,
            "project_id": request.project_id,
            "subproject_id": request.subproject_id,
            "account_id": request.account_id,
            "content_ref": request.content_ref,
            "adapter_key": request.adapter_key,
            "idempotency_key": request.idempotency_key,
            "request_scheduled_for": request.scheduled_for.isoformat() if request.scheduled_for else None,
            "state": record.state.value,
            "remote_request_id": record.remote_request_id,
            "confirmed_platform_post_id": record.confirmed_platform_post_id,
            "post_url": record.post_url,
            "attempts": record.attempts,
            "error_code": record.error_code,
            "error_message": record.error_message,
            "retryable": record.retryable,
            "scheduled_for": record.scheduled_for.isoformat() if record.scheduled_for else None,
        }

    @staticmethod
    def _fingerprint(request: PublicationRequest) -> str:
        payload = {
            "workspace_id": request.workspace_id,
            "project_id": request.project_id,
            "subproject_id": request.subproject_id,
            "account_id": request.account_id,
            "content_ref": request.content_ref,
            "adapter_key": request.adapter_key,
            "scheduled_for": request.scheduled_for.isoformat() if request.scheduled_for else None,
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class FakePublicationAdapter:
    """Deterministic fake used only for E1 repository tests."""

    adapter_key = "fake"
    capabilities = PublicationCapabilities(
        supports_schedule=True,
        supports_cancel=True,
        asynchronous_confirmation=True,
        idempotent_publish=True,
    )

    def __init__(self, *, asynchronous: bool = True, fail_once: bool = False, failure_message: str = "deterministic provider timeout", fixed_post_id: str | None = None) -> None:
        self.asynchronous = asynchronous
        self.fail_once = fail_once
        self.failure_message = failure_message
        self.fixed_post_id = fixed_post_id
        self.create_calls = 0
        self.poll_calls = 0
        self.cancel_calls = 0

    def validate(self, request: PublicationRequest, account: AccountRecord) -> None:
        if "publish" not in account.capabilities:
            raise CapabilityViolation("account lacks publish capability")
        if request.adapter_key != self.adapter_key:
            raise CapabilityViolation("request adapter does not match fake adapter")

    def create(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation:
        self.create_calls += 1
        self.validate(request, account)
        if self.fail_once and self.create_calls == 1:
            raise TimeoutError(self.failure_message)
        if self.asynchronous:
            return PublicationObservation(status=ObservationStatus.PENDING, remote_request_id=f"remote:{request.publication_id}", response={"state": "accepted"})
        post_id = self.fixed_post_id or f"post:{request.publication_id}"
        return PublicationObservation(status=ObservationStatus.CONFIRMED, platform_post_id=post_id, post_url=f"https://fake.invalid/{post_id}", response={"state": "published"})

    def poll(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str) -> PublicationObservation:
        self.poll_calls += 1
        self.validate(request, account)
        if remote_request_id != f"remote:{request.publication_id}":
            raise CapabilityViolation("remote request ID does not belong to publication")
        post_id = self.fixed_post_id or f"post:{request.publication_id}"
        return PublicationObservation(status=ObservationStatus.CONFIRMED, platform_post_id=post_id, post_url=f"https://fake.invalid/{post_id}", response={"state": "published"})

    def cancel(self, _request: PublicationRequest, _account: AccountRecord, _remote_request_id: str | None) -> bool:
        self.cancel_calls += 1
        return True

    def create_draft(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation:
        return PublicationObservation(status=ObservationStatus.PENDING, remote_request_id=f"draft:{request.publication_id}", response={"state": "draft"})

    def schedule(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation:
        return self.create(request, account)

    def publish(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation:
        return self.create(request, account)

    def delete(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str | None) -> bool:
        return self.cancel(request, account, remote_request_id)

    def validate_connection(self, _connection: Mapping[str, object]) -> bool:
        return True

    def fetch_capabilities(self, _connection: Mapping[str, object]) -> PublicationCapabilities:
        return self.capabilities

    def fetch_status(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str) -> PublicationObservation:
        return self.poll(request, account, remote_request_id)

    def fetch_post_id(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str) -> str | None:
        observation = self.poll(request, account, remote_request_id)
        return observation.platform_post_id

    def fetch_metrics(self, _request: PublicationRequest, _account: AccountRecord) -> Mapping[str, object]:
        return {"observed": False}

    def refresh_credentials(self, _connection: Mapping[str, object]) -> bool:
        return False

    def normalize_error(self, error: Exception) -> NormalizedPublicationError:
        return NormalizedPublicationError(
            code=type(error).__name__.lower(),
            summary="provider operation failed",
            safe_to_retry=not isinstance(error, (ValueError, CapabilityViolation)),
            response_snapshot={"source": "repository_fake"},
        )


def _safe_error_message(error: Exception) -> str:
    """Expose only a bounded class label; provider payloads never cross the Core boundary."""
    return f"{type(error).__name__}: provider operation failed"
