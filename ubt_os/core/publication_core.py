"""Repository-only Account Fleet, Calendar and Publication Core.

The module contains provider-neutral contracts and deterministic in-memory
orchestration.  It deliberately has no network, credential, scheduler or
platform SDK dependency; runtime adapters can implement the ports later.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Protocol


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
            and self.safety not in {AccountSafetyState.PAUSED, AccountSafetyState.MANUAL_REVIEW}
            and (self.daily_quota is None or self.used_today < self.daily_quota)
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
        if account.account_id not in self._accounts:
            raise BoundaryViolation("account is not registered")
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
        if subproject_id is not None and account.subproject_id != subproject_id:
            raise BoundaryViolation("account subproject mismatch")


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


class PublicationAdapter(Protocol):
    """Provider-neutral adapter; implementations must not mutate Core state."""

    adapter_key: str
    capabilities: PublicationCapabilities

    def validate(self, request: PublicationRequest, account: AccountRecord) -> None: ...

    def create(self, request: PublicationRequest, account: AccountRecord) -> PublicationObservation: ...

    def poll(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str) -> PublicationObservation: ...

    def cancel(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str | None) -> bool: ...


class PublicationAdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, PublicationAdapter] = {}

    def register(self, adapter: PublicationAdapter) -> None:
        key = adapter.adapter_key.strip().lower()
        if not key or key in self._adapters:
            raise ValueError("adapter key is invalid or duplicated")
        self._adapters[key] = adapter

    def resolve(self, key: str) -> PublicationAdapter:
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

    def slot(self, publication_id: str) -> CalendarSlot | None:
        return self._slots.get(publication_id)

    def _count_day(self, request: PublicationRequest, day: date) -> int:
        return sum(
            1
            for slot in self._slots.values()
            if slot.workspace_id == request.workspace_id
            and slot.project_id == request.project_id
            and slot.subproject_id == request.subproject_id
            and slot.scheduled_for.date() == day
        )


class PublicationCore:
    """Lifecycle orchestrator with replay-safe in-memory repository semantics."""

    def __init__(self, *, fleet: AccountFleet, calendar: CalendarCore, adapters: PublicationAdapterRegistry) -> None:
        self.fleet = fleet
        self.calendar = calendar
        self.adapters = adapters
        self._publications: dict[str, PublicationRecord] = {}
        self._idempotency: dict[str, tuple[str, str]] = {}

    def create_draft(self, request: PublicationRequest) -> PublicationRecord:
        fingerprint = self._fingerprint(request)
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
        if not adapter.capabilities.supports_schedule:
            raise CapabilityViolation("adapter does not support scheduling")
        scheduled_for = self.calendar.plan(record.request, desired_for=desired_for, policy=policy, account_ordinal=account_ordinal)
        updated = replace(record, state=PublicationState.SCHEDULED, scheduled_for=scheduled_for)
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
        if record.state not in {PublicationState.QUEUED, PublicationState.PENDING_CONFIRMATION}:
            raise InvalidPublicationTransition("publication is not ready for processing")
        account = self.fleet.get(record.request.account_id, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id)
        if not account.publishable:
            raise CapabilityViolation("account is not publishable in its current health or safety state")
        adapter = self.adapters.resolve(record.request.adapter_key)
        if not adapter.capabilities.idempotent_publish:
            raise CapabilityViolation("adapter must guarantee idempotent publication")
        try:
            adapter.validate(record.request, account)
            if record.state is PublicationState.PENDING_CONFIRMATION:
                if not record.remote_request_id:
                    raise InvalidPublicationTransition("pending publication has no remote request ID")
                observation = adapter.poll(record.request, account, record.remote_request_id)
            else:
                observation = adapter.create(record.request, account)
            return self._apply_observation(record, observation)
        except Exception as exc:
            return self._fail(record, exc)

    def retry(self, publication_id: str, *, workspace_id: str, project_id: str, subproject_id: str | None) -> PublicationRecord:
        record = self.get(publication_id, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id)
        if record.state is not PublicationState.FAILED or not record.retryable:
            raise InvalidPublicationTransition("only retryable failures can be retried")
        updated = replace(record, state=PublicationState.QUEUED, error_code=None, error_message=None, retryable=False)
        self._publications[publication_id] = updated
        return updated

    def cancel(self, publication_id: str, *, workspace_id: str, project_id: str, subproject_id: str | None) -> PublicationRecord:
        record = self.get(publication_id, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id)
        if record.state in {PublicationState.CONFIRMED, PublicationState.CANCELED}:
            raise InvalidPublicationTransition("publication cannot be canceled from current state")
        adapter = self.adapters.resolve(record.request.adapter_key)
        if record.state is PublicationState.PENDING_CONFIRMATION and not adapter.capabilities.supports_cancel:
            raise CapabilityViolation("adapter does not support cancel")
        if record.state is PublicationState.PENDING_CONFIRMATION and not adapter.cancel(record.request, self.fleet.get(record.request.account_id, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id), record.remote_request_id):
            raise PublicationCoreError("adapter rejected cancellation")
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
        attempts = record.attempts + 1
        if observation.status is ObservationStatus.PENDING:
            updated = replace(record, state=PublicationState.PENDING_CONFIRMATION, remote_request_id=observation.remote_request_id, attempts=attempts)
        elif observation.status is ObservationStatus.CONFIRMED:
            updated = replace(record, state=PublicationState.CONFIRMED, confirmed_platform_post_id=observation.platform_post_id, post_url=observation.post_url, attempts=attempts)
            self.fleet.record_publication(record.request.account_id, workspace_id=record.request.workspace_id, project_id=record.request.project_id, subproject_id=record.request.subproject_id)
        elif observation.status is ObservationStatus.FAILED:
            if not observation.error_code or not observation.error_message:
                raise ValueError("failed observation is missing normalized error")
            updated = replace(record, state=PublicationState.FAILED, attempts=attempts, error_code=observation.error_code, error_message=observation.error_message, retryable=observation.retryable)
        else:
            raise ValueError("unsupported publication observation status")
        self._publications[record.request.publication_id] = updated
        return updated

    def _fail(self, record: PublicationRecord, error: Exception) -> PublicationRecord:
        if isinstance(error, PublicationCoreError):
            code = "publication_core_error"
            retryable = False
        else:
            code = "provider_error"
            retryable = True
        updated = replace(record, state=PublicationState.FAILED, attempts=record.attempts + 1, error_code=code, error_message=str(error)[:1_000], retryable=retryable)
        self._publications[record.request.publication_id] = updated
        return updated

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

    def __init__(self, *, asynchronous: bool = True, fail_once: bool = False) -> None:
        self.asynchronous = asynchronous
        self.fail_once = fail_once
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
            raise TimeoutError("deterministic provider timeout")
        if self.asynchronous:
            return PublicationObservation(status=ObservationStatus.PENDING, remote_request_id=f"remote:{request.publication_id}", response={"state": "accepted"})
        return PublicationObservation(status=ObservationStatus.CONFIRMED, platform_post_id=f"post:{request.publication_id}", post_url=f"https://fake.invalid/{request.publication_id}", response={"state": "published"})

    def poll(self, request: PublicationRequest, account: AccountRecord, remote_request_id: str) -> PublicationObservation:
        self.poll_calls += 1
        self.validate(request, account)
        if remote_request_id != f"remote:{request.publication_id}":
            raise CapabilityViolation("remote request ID does not belong to publication")
        return PublicationObservation(status=ObservationStatus.CONFIRMED, platform_post_id=f"post:{request.publication_id}", post_url=f"https://fake.invalid/{request.publication_id}", response={"state": "published"})

    def cancel(self, _request: PublicationRequest, _account: AccountRecord, _remote_request_id: str | None) -> bool:
        self.cancel_calls += 1
        return True
