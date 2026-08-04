"""E1 repository contracts for Account Fleet, Calendar and Publication Core."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from ubt_os.core.publication_core import (
    AccountFleet,
    AccountHealth,
    AccountRecord,
    AccountSafetyState,
    BoundaryViolation,
    CanonicalAdapterBridge,
    CalendarCore,
    CalendarPolicy,
    CapabilityViolation,
    DuplicatePublicationError,
    FakePublicationAdapter,
    InvalidPublicationTransition,
    ObservationStatus,
    CorePublicationRegistry,
    PublicationCapabilities,
    PublicationCore,
    PublicationCoreError,
    PublicationRequest,
    PublicationState,
    PublicationObservation,
)
from ubt_os.services.publication_adapters import AdapterCapabilities, NormalizedPublicationError, PublicationResult

WORKSPACE = "workspace-r4"
PROJECT = "project-r4"
SUBPROJECT = "subproject-r4"
NOW = datetime(2026, 8, 4, 9, 0, tzinfo=UTC)


def account(account_id: str = "account-1", **kwargs: object) -> AccountRecord:
    return AccountRecord(
        account_id=account_id,
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        subproject_id=SUBPROJECT,
        capabilities=frozenset({"publish", "schedule"}),
        **kwargs,
    )


def setup_core(*, asynchronous: bool = True, fail_once: bool = False, failure_message: str = "deterministic provider timeout", fixed_post_id: str | None = None) -> tuple[AccountFleet, CalendarCore, PublicationCore, FakePublicationAdapter]:
    fleet = AccountFleet()
    fleet.register(account())
    registry = CorePublicationRegistry()
    adapter = FakePublicationAdapter(asynchronous=asynchronous, fail_once=fail_once, failure_message=failure_message, fixed_post_id=fixed_post_id)
    registry.register(adapter)
    calendar = CalendarCore()
    return fleet, calendar, PublicationCore(fleet=fleet, calendar=calendar, adapters=registry), adapter


def request(publication_id: str = "publication-1", *, key: str | None = None, account_id: str = "account-1") -> PublicationRequest:
    return PublicationRequest(
        publication_id=publication_id,
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        subproject_id=SUBPROJECT,
        account_id=account_id,
        content_ref=f"artifact:{publication_id}",
        adapter_key="fake",
        idempotency_key=key or f"idem:{publication_id}",
    )


class CanonicalFake:
    adapter_key = "canonical-fake"

    async def validate_connection(self, _connection: dict[str, object]) -> bool:
        return True

    async def fetch_capabilities(self, _connection: dict[str, object]) -> AdapterCapabilities:
        return AdapterCapabilities(True, True, True, True, False, True, False)

    async def create_draft(self, _delivery: dict[str, object]) -> PublicationResult:
        return PublicationResult(status="confirmed", response_snapshot={"state": "draft"}, platform_post_id="draft-post")

    async def schedule(self, _delivery: dict[str, object]) -> PublicationResult:
        return PublicationResult(status="confirmed", response_snapshot={"state": "scheduled"}, platform_post_id="scheduled-post")

    async def publish(self, delivery: dict[str, object]) -> PublicationResult:
        publication = delivery["publication"]
        return PublicationResult(status="confirmed", response_snapshot={"state": "published"}, platform_post_id=f"canonical:{publication['id']}")

    async def fetch_status(self, _delivery: dict[str, object], _remote_request_id: str) -> PublicationResult:
        return PublicationResult(status="confirmed", response_snapshot={"state": "published"}, platform_post_id="canonical:polled")

    async def fetch_post_id(self, _delivery: dict[str, object], _remote_request_id: str) -> str | None:
        return "canonical:polled"

    async def cancel(self, _delivery: dict[str, object]) -> bool:
        return True

    async def fetch_metrics(self, _delivery: dict[str, object]) -> dict[str, object]:
        return {"observed": False}

    async def refresh_credentials(self, _connection: dict[str, object]) -> bool:
        return False

    def normalize_error(self, _error: Exception) -> NormalizedPublicationError:
        return NormalizedPublicationError(code="canonical_error", summary="provider operation failed", safe_to_retry=False, response_snapshot={})


def test_canonical_async_adapter_runs_through_explicit_core_bridge() -> None:
    fleet = AccountFleet()
    fleet.register(account())
    registry = CorePublicationRegistry()
    registry.register(CanonicalAdapterBridge(CanonicalFake()))  # type: ignore[arg-type]
    core = PublicationCore(fleet=fleet, calendar=CalendarCore(), adapters=registry)
    bridge_request = PublicationRequest("canonical-publication", WORKSPACE, PROJECT, SUBPROJECT, "account-1", "artifact", "canonical-fake", "canonical-key")
    draft = core.create_draft(bridge_request)
    core.schedule(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=CalendarPolicy(daily_cap=2))
    core.queue_due(now=NOW)
    assert core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT).state is PublicationState.CONFIRMED


def test_async_lifecycle_requires_confirmation_post_id_and_separates_remote_request() -> None:
    _fleet, calendar, core, adapter = setup_core(asynchronous=True)
    draft = core.create_draft(request())
    scheduled = core.schedule(
        draft.request.publication_id,
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        subproject_id=SUBPROJECT,
        desired_for=NOW,
        policy=CalendarPolicy(daily_cap=5),
    )
    assert scheduled.state is PublicationState.SCHEDULED
    assert core.queue_due(now=NOW) == (replace_state(scheduled, PublicationState.QUEUED),)
    pending = core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    assert pending.state is PublicationState.PENDING_CONFIRMATION
    assert pending.remote_request_id == f"remote:{draft.request.publication_id}"
    assert pending.confirmed_platform_post_id is None
    confirmed = core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    assert confirmed.state is PublicationState.CONFIRMED
    assert confirmed.confirmed_platform_post_id == f"post:{draft.request.publication_id}"
    assert adapter.create_calls == 1 and adapter.poll_calls == 1
    assert _fleet.get("account-1", workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT).used_today == 1
    with pytest.raises(ValueError):
        PublicationObservation(status=ObservationStatus.CONFIRMED, response={})
    with pytest.raises(ValueError):
        PublicationObservation(status=ObservationStatus.PENDING, remote_request_id="same", platform_post_id="same", response={})
    assert calendar.slot(draft.request.publication_id) is not None


def replace_state(record: object, state: PublicationState) -> object:
    # Avoid exposing a mutable fixture; only the state is relevant to the assertion.
    return type(record)(request=record.request, state=state, scheduled_for=record.scheduled_for)  # type: ignore[attr-defined]


def test_idempotency_replay_is_safe_and_fingerprint_mismatch_fails_closed() -> None:
    _fleet, _calendar, core, _adapter = setup_core()
    first = core.create_draft(request(key="same-key"))
    replay = core.create_draft(request(key="same-key"))
    assert replay == first
    with pytest.raises(DuplicatePublicationError):
        core.create_draft(request("different", key="same-key"))


def test_publication_id_cannot_be_reused_across_scopes_or_idempotency_keys() -> None:
    _fleet, _calendar, core, _adapter = setup_core()
    core.create_draft(request("same-publication", key="first"))
    with pytest.raises(DuplicatePublicationError):
        core.create_draft(request("same-publication", key="second"))
    assert core.get("same-publication", workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT).request.idempotency_key == "first"


def test_sync_adapter_confirms_once_and_cannot_be_reprocessed() -> None:
    _fleet, _calendar, core, adapter = setup_core(asynchronous=False)
    draft = core.create_draft(request())
    core.schedule(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=CalendarPolicy(daily_cap=2))
    core.queue_due(now=NOW)
    confirmed = core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    assert confirmed.state is PublicationState.CONFIRMED
    assert adapter.create_calls == 1
    with pytest.raises(InvalidPublicationTransition):
        core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)


def test_confirmed_platform_post_id_is_unique_across_publications() -> None:
    _fleet, _calendar, core, _adapter = setup_core(asynchronous=False, fixed_post_id="post:shared")
    first = core.create_draft(request("first"))
    second = core.create_draft(request("second"))
    for record in (first, second):
        core.schedule(record.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=CalendarPolicy(daily_cap=3))
    core.queue_due(now=NOW + timedelta(hours=2))
    assert core.process("first", workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT).state is PublicationState.CONFIRMED
    duplicate = core.process("second", workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    assert duplicate.state is PublicationState.FAILED and duplicate.error_code == "duplicatepublicationerror"


def test_scope_and_capability_mismatch_fail_before_adapter_work() -> None:
    fleet, _calendar, core, adapter = setup_core()
    with pytest.raises(BoundaryViolation):
        core.create_draft(PublicationRequest("foreign", "other-workspace", PROJECT, SUBPROJECT, "account-1", "artifact", "fake", "foreign-key"))
    fleet.update(account(health=AccountHealth.PAUSED))
    draft = core.create_draft(request("paused"))
    core.schedule(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=CalendarPolicy(daily_cap=2))
    core.queue_due(now=NOW)
    with pytest.raises(CapabilityViolation):
        core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    assert adapter.create_calls == 0


def test_calendar_caps_conflicts_pause_and_stagger_are_deterministic() -> None:
    _fleet, calendar, core, _adapter = setup_core()
    policy = CalendarPolicy(daily_cap=2, interval_minutes=15, stagger_seconds=30)
    first = core.create_draft(request("cal-1"))
    second = core.create_draft(request("cal-2"))
    first_scheduled = core.schedule(first.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=policy, account_ordinal=0)
    second_scheduled = core.schedule(second.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=policy, account_ordinal=1)
    assert second_scheduled.scheduled_for > first_scheduled.scheduled_for
    calendar.pause(workspace_id=WORKSPACE, project_id=PROJECT)
    third = core.create_draft(request("cal-3"))
    with pytest.raises(PublicationCoreError):
        core.schedule(third.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=policy)
    calendar.resume(workspace_id=WORKSPACE, project_id=PROJECT)
    with pytest.raises(PublicationCoreError, match="daily"):
        core.schedule(third.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=policy)


def test_calendar_reschedule_replaces_slot_deterministically() -> None:
    _fleet, calendar, core, _adapter = setup_core()
    draft = core.create_draft(request("reschedule"))
    first = core.schedule(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=CalendarPolicy(daily_cap=3))
    second = core.reschedule(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW + timedelta(hours=2), policy=CalendarPolicy(daily_cap=3))
    assert second.state is PublicationState.SCHEDULED
    assert second.scheduled_for == NOW + timedelta(hours=2)
    assert calendar.slot(draft.request.publication_id).scheduled_for != first.scheduled_for  # type: ignore[union-attr]


def test_calendar_caps_are_isolated_by_subproject() -> None:
    fleet = AccountFleet()
    fleet.register(account("s1"))
    fleet.register(replace_account(account("s2"), subproject_id="subproject-other"))
    registry = CorePublicationRegistry()
    registry.register(FakePublicationAdapter(asynchronous=False))
    core = PublicationCore(fleet=fleet, calendar=CalendarCore(), adapters=registry)
    first = core.create_draft(request("s1-pub", account_id="s1"))
    second = core.create_draft(PublicationRequest("s2-pub", WORKSPACE, PROJECT, "subproject-other", "s2", "artifact", "fake", "s2-key"))
    core.schedule(first.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=CalendarPolicy(daily_cap=1))
    core.schedule(second.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id="subproject-other", desired_for=NOW, policy=CalendarPolicy(daily_cap=1))


@pytest.mark.parametrize("size", [1, 10, 100, 1_000])
def test_fleet_scale_is_configurable_with_pagination_batching_and_isolation(size: int) -> None:
    fleet = AccountFleet()
    for index in range(size):
        fleet.register(account(f"account-{index:04d}"))
    page = fleet.page(workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, limit=37)
    assert page.total == size
    assert len(page.items) == min(size, 37)
    fleet.update(replace_account(fleet.get("account-0000", workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT), daily_quota=1, used_today=1))
    assert not fleet.get("account-0000", workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT).publishable
    seen = [item.account_id for batch in fleet.batches(workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, batch_size=37) for item in batch]
    assert seen == sorted(seen) and len(seen) == size
    with pytest.raises(BoundaryViolation):
        fleet.get(seen[0], workspace_id=WORKSPACE, project_id="other-project", subproject_id=SUBPROJECT)


def test_health_safety_and_quota_states_bound_publication() -> None:
    fleet = AccountFleet()
    limited = account("limited", daily_quota=1, used_today=1)
    warmup = account("warmup", safety=AccountSafetyState.WARMUP)
    fleet.register(limited)
    fleet.register(warmup)
    assert not limited.publishable
    assert not warmup.publishable
    fleet.update(replace_account(warmup, safety=AccountSafetyState.MANUAL_REVIEW))
    assert not fleet.get("warmup", workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT).publishable


def test_rate_limited_accounts_fail_closed() -> None:
    fleet, _calendar, core, adapter = setup_core()
    fleet.update(replace_account(account(), safety=AccountSafetyState.RATE_LIMITED))
    draft = core.create_draft(request())
    core.schedule(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=CalendarPolicy(daily_cap=3))
    core.queue_due(now=NOW)
    with pytest.raises(CapabilityViolation):
        core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    assert adapter.create_calls == 0


def replace_account(account_value: AccountRecord, **changes: object) -> AccountRecord:
    from dataclasses import replace

    return replace(account_value, **changes)


def test_retryable_provider_failure_is_visible_and_retry_does_not_duplicate() -> None:
    fleet, _calendar, core, adapter = setup_core(asynchronous=False, fail_once=True, failure_message="token=secret-value")
    draft = core.create_draft(request())
    core.schedule(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=CalendarPolicy(daily_cap=3))
    core.queue_due(now=NOW)
    failed = core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    assert failed.state is PublicationState.FAILED and failed.retryable and failed.error_code == "timeouterror"
    core.retry(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    confirmed = core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    assert confirmed.state is PublicationState.CONFIRMED
    assert adapter.create_calls == 2
    assert fleet.get("account-1", workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT).used_today == 1


def test_retry_limit_is_bounded_and_provider_error_is_scrubbed() -> None:
    fleet, _calendar, core, adapter = setup_core(asynchronous=False, fail_once=True, failure_message="token=secret-value")
    draft = core.create_draft(request())
    core.schedule(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=CalendarPolicy(daily_cap=3))
    core.queue_due(now=NOW)
    failed = core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    assert failed.error_message and "secret-value" not in failed.error_message and "provider operation failed" in failed.error_message
    assert failed.attempts == 1
    assert core.retry(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT).state is PublicationState.QUEUED
    assert core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT).state is PublicationState.CONFIRMED
    assert adapter.create_calls == 2 and fleet.get("account-1", workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT).used_today == 1


def test_snapshot_restore_preserves_pending_lifecycle_and_idempotency() -> None:
    _fleet, _calendar, core, adapter = setup_core()
    draft = core.create_draft(request("restart"))
    core.schedule(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=CalendarPolicy(daily_cap=3))
    core.queue_due(now=NOW)
    pending = core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    restored = PublicationCore.from_snapshot(core.snapshot(), adapters=core.adapters)
    assert restored.create_draft(request("restart")) == pending
    confirmed = restored.process("restart", workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    assert confirmed.state is PublicationState.CONFIRMED
    assert adapter.create_calls == 1 and adapter.poll_calls == 1


def test_pending_publication_can_be_canceled_only_through_capable_adapter() -> None:
    _fleet, _calendar, core, adapter = setup_core()
    draft = core.create_draft(request())
    core.schedule(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=CalendarPolicy(daily_cap=3))
    core.queue_due(now=NOW)
    pending = core.process(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    canceled = core.cancel(pending.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT)
    assert canceled.state is PublicationState.CANCELED
    assert adapter.cancel_calls == 1
    assert core.calendar.slot(pending.request.publication_id) is None


def test_schedule_requires_account_schedule_capability() -> None:
    fleet, _calendar, core, _adapter = setup_core()
    fleet.update(replace_account(account(), capabilities=frozenset({"publish"})))
    draft = core.create_draft(request())
    with pytest.raises(CapabilityViolation):
        core.schedule(draft.request.publication_id, workspace_id=WORKSPACE, project_id=PROJECT, subproject_id=SUBPROJECT, desired_for=NOW, policy=CalendarPolicy(daily_cap=2))


def test_registry_and_publication_pages_fail_closed_and_are_bounded() -> None:
    registry = CorePublicationRegistry()
    with pytest.raises(CapabilityViolation):
        registry.resolve("unregistered")
    _fleet, _calendar, core, _adapter = setup_core()
    for index in range(120):
        core.create_draft(request(f"page-{index}"))
    rows, cursor = core.page(workspace_id=WORKSPACE, project_id=PROJECT, limit=50)
    assert len(rows) == 50 and cursor is not None
    with pytest.raises(ValueError):
        core.page(workspace_id=WORKSPACE, project_id=PROJECT, limit=0)
