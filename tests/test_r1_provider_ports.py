"""Provider-neutral port and closed registry tests."""
from dataclasses import dataclass

import pytest

from ubt_os.core.provider_ports import (
    AuditRecord,
    BatchState,
    Capability,
    ClosedProviderRegistry,
    FailingDependency,
    NormalizedError,
    ModerationStatus,
    Provenance,
    ProviderUnavailable,
    fake_provider_registry,
    run_partial_batch,
)


@dataclass
class FakeProvider:
    provider_key: str = "fake"
    capabilities: frozenset[Capability] = frozenset({Capability.SOURCE})

    def health(self) -> NormalizedError | None:
        return None


def test_closed_registry_requires_explicit_registration() -> None:
    registry = fake_provider_registry()
    provider = FakeProvider()
    registry.register(provider)
    assert registry.resolve("FAKE") is provider
    with pytest.raises(ValueError):
        registry.register(provider)
    with pytest.raises(LookupError):
        ClosedProviderRegistry().resolve("fake")
    with pytest.raises(RuntimeError):
        ClosedProviderRegistry().register(provider)


def test_shared_provenance_moderation_audit_and_error_contracts_are_typed() -> None:
    provenance = Provenance("research", "source-1", "2026-08-03T00:00:00Z")
    audit = AuditRecord("artifact.created", "owner", "2026-08-03T00:00:00Z", "corr-1")
    assert provenance.source_kind == "research"
    assert audit.event_type == "artifact.created"
    assert ModerationStatus.PENDING.value == "pending"


# --- FailingDependency: one proxy for storage, messaging/Telegram and queue clients ---


class FakeStorage:
    """Stand-in for a real StoragePort adapter."""

    provider_key = "storage-fake"
    capabilities = frozenset({Capability.STORAGE})

    def __init__(self) -> None:
        self.puts: list[str] = []

    def put(self, artifact_id: str) -> str:
        self.puts.append(artifact_id)
        return artifact_id

    def health(self) -> NormalizedError | None:
        return None


class FakeMessaging:
    """Stand-in for a real MessagingPort adapter (e.g. a Telegram adapter)."""

    provider_key = "messaging-fake"
    capabilities = frozenset({Capability.MESSAGING})

    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, destination: str, message: str) -> str:
        self.sent.append(destination)
        return f"sent:{destination}"

    def health(self) -> NormalizedError | None:
        return None


class FakeQueueClient:
    """Stand-in for a Redis-like queue client — sync and async both used
    across this codebase (pipeline_lock.py is async; some callers are sync).
    """

    def __init__(self) -> None:
        self.set_calls = 0

    def set(self, key: str, value: str, *, ex: int, nx: bool) -> bool:
        self.set_calls += 1
        return True

    async def aset(self, key: str, value: str, *, ex: int, nx: bool) -> bool:
        self.set_calls += 1
        return True


def test_failing_dependency_lets_a_storage_call_fail_then_recover() -> None:
    storage = FailingDependency(FakeStorage(), fail_schedule={"put": 2})
    with pytest.raises(ProviderUnavailable):
        storage.put("artifact-1")
    with pytest.raises(ProviderUnavailable):
        storage.put("artifact-1")
    assert storage.put("artifact-1") == "artifact-1"
    assert storage.remaining_failures("put") == 0


async def test_failing_dependency_wraps_an_async_messaging_send_the_same_way() -> None:
    messaging = FailingDependency(FakeMessaging(), fail_schedule={"send": 1})
    with pytest.raises(ProviderUnavailable):
        await messaging.send("chat-1", "hello")
    assert await messaging.send("chat-1", "hello") == "sent:chat-1"


def test_failing_dependency_wraps_a_sync_queue_client() -> None:
    queue = FailingDependency(FakeQueueClient(), fail_schedule={"set": 1})
    with pytest.raises(ProviderUnavailable):
        queue.set("lock:1", "v", ex=30, nx=True)
    assert queue.set("lock:1", "v", ex=30, nx=True) is True


async def test_failing_dependency_wraps_an_async_queue_client() -> None:
    queue = FailingDependency(FakeQueueClient(), fail_schedule={"aset": 1})
    with pytest.raises(ProviderUnavailable):
        await queue.aset("lock:1", "v", ex=30, nx=True)
    assert await queue.aset("lock:1", "v", ex=30, nx=True) is True


def test_failing_dependency_health_reflects_injected_state_without_being_scheduled_itself() -> None:
    proxy = FailingDependency(FakeStorage(), fail_schedule={"put": 3})
    error = proxy.health()
    assert error is not None
    assert error.code == "injected_failure"
    assert error.retryable is True

    for _ in range(3):
        with pytest.raises(ProviderUnavailable):
            proxy.put("a")
    assert proxy.health() is None


def test_failing_dependency_health_can_be_scheduled_explicitly_to_opt_out_of_the_default() -> None:
    proxy = FailingDependency(FakeStorage(), fail_schedule={"put": 5, "health": 1})
    with pytest.raises(ProviderUnavailable):
        proxy.health()
    # The default reflection only applies when "health" is unscheduled; once
    # its own countdown is exhausted the wrapped health() runs for real,
    # ignoring the still-nonzero "put" schedule.
    assert proxy.health() is None


def test_failing_dependency_passes_through_unscheduled_methods_and_non_callables() -> None:
    storage = FakeStorage()
    proxy = FailingDependency(storage, fail_schedule={"put": 1})
    assert proxy.provider_key == "storage-fake"
    with pytest.raises(ProviderUnavailable):
        proxy.put("x")
    # "put" failed and did not reach the wrapped object.
    assert storage.puts == []
    assert proxy.put("x") == "x"
    assert storage.puts == ["x"]


# --- partial batches: one item's failure must not swallow the others' results ---


def test_run_partial_batch_reports_all_succeeded_and_all_failed_and_empty() -> None:
    assert run_partial_batch([], lambda item_id: None).state == BatchState.EMPTY
    assert run_partial_batch(["a", "b"], lambda item_id: None).state == BatchState.ALL_SUCCEEDED

    def _always_fails(item_id: str) -> None:
        raise RuntimeError("boom")

    all_failed = run_partial_batch(["a", "b"], _always_fails)
    assert all_failed.state == BatchState.ALL_FAILED
    assert all_failed.failed_count == 2
    assert all(item.error is not None for item in all_failed.items)


def test_run_partial_batch_keeps_every_items_own_outcome_when_only_some_fail() -> None:
    queue = FailingDependency(FakeQueueClient(), fail_schedule={"set": 1})

    def _publish(item_id: str) -> None:
        queue.set(item_id, "v", ex=30, nx=True)

    outcome = run_partial_batch(["job-1", "job-2", "job-3"], _publish)
    assert outcome.state == BatchState.PARTIALLY_SUCCEEDED
    assert outcome.total == 3
    assert outcome.succeeded_count == 2
    assert outcome.failed_count == 1
    failed_items = [item for item in outcome.items if not item.succeeded]
    assert [item.item_id for item in failed_items] == ["job-1"]
    assert failed_items[0].error is not None
    assert failed_items[0].error.code == "batch_item_failed"
    # The batch did not stop after the first failure.
    assert [item.item_id for item in outcome.items if item.succeeded] == ["job-2", "job-3"]
