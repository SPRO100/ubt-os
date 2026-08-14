"""Provider-neutral ports and closed registries for repository Core work."""
from __future__ import annotations

import inspect
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol


class Capability(StrEnum):
    RESEARCH = "research"
    LANGUAGE = "language"
    MEDIA = "media"
    STORAGE = "storage"
    PUBLICATION = "publication"
    SOURCE = "source"
    EXCHANGE_RATE = "exchange_rate"
    MESSAGING = "messaging"


class ModerationStatus(StrEnum):
    UNKNOWN = "unknown"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class Provenance:
    source_kind: str
    source_ref: str
    observed_at: str
    evidence_hash: str | None = None


@dataclass(frozen=True, slots=True)
class AuditRecord:
    event_type: str
    actor_ref: str
    occurred_at: str
    correlation_ref: str


@dataclass(frozen=True, slots=True)
class NormalizedError:
    code: str
    message: str
    retryable: bool = False
    provider_code: str | None = None


@dataclass(frozen=True, slots=True)
class Artifact:
    artifact_id: str
    kind: str
    uri: str | None
    content_hash: str | None
    metadata: dict[str, Any] = field(default_factory=dict)


class ProviderPort(Protocol):
    provider_key: str
    capabilities: frozenset[Capability]

    def health(self) -> NormalizedError | None: ...


class ResearchPort(ProviderPort, Protocol):
    def search(self, query: str, *, limit: int = 10) -> list[Artifact]: ...


class LanguageModelPort(ProviderPort, Protocol):
    def generate(self, prompt: str, *, model: str | None = None) -> str: ...


class MediaPort(ProviderPort, Protocol):
    def create(self, request: dict[str, Any]) -> str: ...


class StoragePort(ProviderPort, Protocol):
    def put(self, artifact: Artifact) -> Artifact: ...


class ExchangeRatePort(ProviderPort, Protocol):
    def snapshot(self, base_currency: str, quote_currency: str) -> Any: ...


class MessagingPort(ProviderPort, Protocol):
    def send(self, destination: str, message: str) -> str: ...


class ClosedProviderRegistry:
    """Explicit registration prevents a vendor SDK from becoming Core policy."""

    def __init__(self, *, test_only: bool = False) -> None:
        self.test_only = test_only
        self._providers: dict[str, ProviderPort] = {}

    def register(self, provider: ProviderPort) -> None:
        if not self.test_only:
            raise RuntimeError("Production provider registry is closed; use an approved adapter configuration")
        key = provider.provider_key.strip().lower()
        if not key or key in self._providers:
            raise ValueError("Provider key is invalid or already registered")
        self._providers[key] = provider

    def resolve(self, provider_key: str) -> ProviderPort:
        try:
            return self._providers[provider_key.strip().lower()]
        except KeyError:
            raise LookupError("Provider is not registered") from None

    def keys(self) -> tuple[str, ...]:
        return tuple(self._providers)


def fake_provider_registry() -> ClosedProviderRegistry:
    return ClosedProviderRegistry(test_only=True)


class ProviderUnavailable(RuntimeError):
    """Raised by a conforming adapter/fake instead of a false success.

    A provider call has two honest outcomes and one dishonest one: it
    succeeds, it fails and says so, or — the one this type exists to close
    off — it silently returns as if nothing happened. C7 requires
    failure-injection fakes for providers, storage, queues and messaging
    precisely so a caller's degrade/fail-closed path is repository-tested
    rather than assumed; this is the exception those fakes raise.
    """


class FailingDependency:
    """Generic failure-injection proxy for any provider, storage, messaging
    or queue-like dependency.

    C7's scope names five kinds of failure-injection fake (DB, queue,
    storage, providers, Telegram); the R6 persistence port already has its
    own DB-specific one (`FailingControlSurfaceStateStore`). The other four
    share nothing method-signature-wise — a `StoragePort` has `put`, a
    `MessagingPort` has `send`, a queue client has whatever its library
    calls it — so instead of writing four near-identical wrapper classes,
    this one wraps any object and intercepts named methods by a per-call
    countdown schedule. Sync and async methods are both supported; which one
    a name resolves to is detected on the wrapped object, not declared in
    advance, so the same proxy wraps a sync Redis client and an async
    provider port without the caller telling it which.

    ``fail_schedule`` maps a method name to how many of its next calls
    should raise ``unavailable_error`` before passing through — the same
    "the next two calls fail, then it recovers" shape as
    `FailingControlSurfaceStateStore`, generalized past three fixed method
    names. Unlisted methods, and non-callable attributes, pass straight
    through to the wrapped object.

    If the wrapped object exposes ``health`` and the schedule does not
    itself target ``"health"``, that call is intercepted too: it reports an
    injected outage while any other scheduled failure remains, the same
    "an outage never reads as healthy" guarantee the DB-specific fake gives
    for free. A caller that wants ``health`` to behave differently can
    still schedule ``"health"`` explicitly to opt out of this default.
    """

    def __init__(
        self,
        wrapped: Any,
        *,
        fail_schedule: dict[str, int] | None = None,
        unavailable_error: type[Exception] = ProviderUnavailable,
    ) -> None:
        self._wrapped = wrapped
        self._fail_schedule = dict(fail_schedule or {})
        self._unavailable_error = unavailable_error

    def remaining_failures(self, name: str) -> int:
        return self._fail_schedule.get(name, 0)

    def __getattr__(self, name: str) -> Any:
        target = getattr(self._wrapped, name)
        if not callable(target):
            return target

        if name == "health" and "health" not in self._fail_schedule:
            def _health_reflects_injected_state(*args: Any, **kwargs: Any) -> Any:
                if any(count > 0 for count in self._fail_schedule.values()):
                    return NormalizedError(
                        "injected_failure",
                        f"{type(self._wrapped).__name__} is configured to fail",
                        retryable=True,
                    )
                return target(*args, **kwargs)
            return _health_reflects_injected_state

        if name not in self._fail_schedule:
            return target

        if inspect.iscoroutinefunction(target):
            async def _failing_async(*args: Any, **kwargs: Any) -> Any:
                if self._fail_schedule.get(name, 0) > 0:
                    self._fail_schedule[name] -= 1
                    raise self._unavailable_error(f"injected failure: {name}")
                return await target(*args, **kwargs)
            return _failing_async

        def _failing_sync(*args: Any, **kwargs: Any) -> Any:
            if self._fail_schedule.get(name, 0) > 0:
                self._fail_schedule[name] -= 1
                raise self._unavailable_error(f"injected failure: {name}")
            return target(*args, **kwargs)
        return _failing_sync


class BatchState(StrEnum):
    """Closed outcome set for a batch that is deliberately not atomic.

    A bulk publish or bulk generation call does one item at a time against
    an external boundary; one item's failure must never lose the record
    that other items in the same batch already succeeded. `EMPTY` is kept
    distinct from `ALL_SUCCEEDED` for the same reason `EMPTY`/zero-conversion
    states are kept distinct elsewhere in this codebase: "there was nothing
    to do" and "everything we tried worked" are different claims.
    """

    EMPTY = "empty"
    ALL_SUCCEEDED = "all_succeeded"
    PARTIALLY_SUCCEEDED = "partially_succeeded"
    ALL_FAILED = "all_failed"


@dataclass(frozen=True, slots=True)
class BatchItemOutcome:
    item_id: str
    succeeded: bool
    error: NormalizedError | None = None


@dataclass(frozen=True, slots=True)
class BatchOutcome:
    """The result of one partial-batch run, never silently collapsed to a
    single pass/fail."""

    items: tuple[BatchItemOutcome, ...]

    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def succeeded_count(self) -> int:
        return sum(1 for item in self.items if item.succeeded)

    @property
    def failed_count(self) -> int:
        return self.total - self.succeeded_count

    @property
    def state(self) -> BatchState:
        if self.total == 0:
            return BatchState.EMPTY
        if self.failed_count == 0:
            return BatchState.ALL_SUCCEEDED
        if self.succeeded_count == 0:
            return BatchState.ALL_FAILED
        return BatchState.PARTIALLY_SUCCEEDED


def run_partial_batch(item_ids: Sequence[str], operation: Callable[[str], Any]) -> BatchOutcome:
    """Run ``operation`` once per item id, capturing failures instead of
    letting one item abort the ones after it.

    This is what a real bulk endpoint's own loop must already do; the value
    here is making that behavior repository-testable without a real batch
    endpoint — combine it with `FailingDependency` so ``operation`` calls a
    proxied dependency that fails on a schedule, and assert the resulting
    `BatchOutcome.state` and per-item errors rather than an aggregate flag.
    """
    outcomes: list[BatchItemOutcome] = []
    for item_id in item_ids:
        try:
            operation(item_id)
        except Exception as exc:
            outcomes.append(
                BatchItemOutcome(item_id, succeeded=False, error=NormalizedError("batch_item_failed", str(exc)))
            )
        else:
            outcomes.append(BatchItemOutcome(item_id, succeeded=True))
    return BatchOutcome(tuple(outcomes))
