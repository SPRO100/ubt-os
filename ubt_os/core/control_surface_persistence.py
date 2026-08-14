"""Provider-neutral persistence port for server-owned control-surface state.

The control-surface engine owns no state of its own.  Every thread, active
context and idempotency reservation crosses this port, so a runtime adapter
(PostgreSQL, Redis or another server-owned store) is a drop-in replacement
rather than an engine rewrite.

Documents crossing the port are JSON-safe by contract.  Only
:class:`JsonDocumentControlSurfaceStateStore` enforces that contract, which is
why the test suite runs the same conformance and lifecycle cases against it:
a document that cannot round-trip through bytes could never back a real
server, and the failure belongs in the repository rather than in runtime
integration.

Every adapter in this module is process-local and honestly reports
``durable = False``.  None of them is runtime durability evidence; they prove
the contract and the seam, not the deployment.
"""
from __future__ import annotations

import json
from copy import deepcopy
from enum import StrEnum
from typing import Any, Protocol

from ubt_os.core.provider_ports import NormalizedError


class ControlSurfaceStoreUnavailable(RuntimeError):
    """Raised by an adapter when it cannot honestly answer read/write/reserve.

    This is not the same as "no document exists" — the protocol's ``None``
    already means that.  It exists so a transient outage (a dropped
    connection, a timeout) never gets reported as if it were an empty store:
    the two mean opposite things to an operator, and only one of them is
    reassuring.  A conforming adapter that cannot reach its backing store
    raises this instead of returning ``None``.
    """


class Partition(StrEnum):
    """Closed set of project-scoped state partitions."""

    THREAD = "thread"
    ACTIVE_CONTEXT = "active_context"
    REQUEST_LEDGER = "request_ledger"
    #: Workspace-wide emergency pause. Keyed by workspace, not by user: a
    #: pause one operator declares must hold for everyone in that workspace.
    WORKSPACE_PAUSE = "workspace_pause"
    #: Append-only conversation log for Strategy Lab and Project Thread.
    #: Deliberately separate from THREAD: that partition holds the action/
    #: report ledger, a structured decision record, not a chat transcript --
    #: the two have different lifecycles and neither should gain the other's
    #: fields by accident.
    MESSAGE_LOG = "message_log"


def _validated_key(entity_key: str) -> str:
    if not entity_key or not entity_key.strip():
        raise ValueError("entity key must be a non-empty string")
    if len(entity_key) > 2048:
        raise ValueError("entity key exceeds the bounded length")
    return entity_key


class ControlSurfaceStateStore(Protocol):
    """Server-owned state boundary; no engine may hold state beside it."""

    store_key: str
    durable: bool

    def read(self, partition: Partition, entity_key: str) -> dict[str, Any] | None: ...

    def write(self, partition: Partition, entity_key: str, document: dict[str, Any]) -> None: ...

    def reserve(self, partition: Partition, entity_key: str) -> bool:
        """Atomically claim ``entity_key``; ``False`` means already claimed."""
        ...

    def health(self) -> NormalizedError | None: ...


class InMemoryControlSurfaceStateStore:
    """Deterministic process-local adapter.

    Reads and writes are deep-copied so a caller can never mutate stored state
    through a returned reference — the same isolation a real server gives.
    It does not verify JSON-safety; that contract is enforced by
    :class:`JsonDocumentControlSurfaceStateStore`.
    """

    durable = False

    def __init__(self, store_key: str = "memory") -> None:
        self.store_key = store_key
        self._documents: dict[Partition, dict[str, dict[str, Any]]] = {partition: {} for partition in Partition}
        self._reservations: dict[Partition, set[str]] = {partition: set() for partition in Partition}

    def read(self, partition: Partition, entity_key: str) -> dict[str, Any] | None:
        document = self._documents[partition].get(_validated_key(entity_key))
        return deepcopy(document) if document is not None else None

    def write(self, partition: Partition, entity_key: str, document: dict[str, Any]) -> None:
        self._documents[partition][_validated_key(entity_key)] = deepcopy(document)

    def reserve(self, partition: Partition, entity_key: str) -> bool:
        reservations = self._reservations[partition]
        key = _validated_key(entity_key)
        if key in reservations:
            return False
        reservations.add(key)
        return True

    def health(self) -> NormalizedError | None:
        return None


class JsonDocumentControlSurfaceStateStore:
    """Adapter that stores canonical JSON bytes.

    It exists to prove that control-surface state survives a full
    serialize/deserialize boundary.  A document that cannot round-trip here
    cannot be persisted by any server-owned adapter either, so the failure
    surfaces in the repository instead of during runtime integration.
    """

    durable = False
    serializable = True

    def __init__(self, store_key: str = "json") -> None:
        self.store_key = store_key
        self._documents: dict[Partition, dict[str, str]] = {partition: {} for partition in Partition}
        self._reservations: dict[Partition, set[str]] = {partition: set() for partition in Partition}

    def read(self, partition: Partition, entity_key: str) -> dict[str, Any] | None:
        payload = self._documents[partition].get(_validated_key(entity_key))
        if payload is None:
            return None
        decoded: dict[str, Any] = json.loads(payload)
        return decoded

    def write(self, partition: Partition, entity_key: str, document: dict[str, Any]) -> None:
        # ``sort_keys`` keeps the encoding deterministic; a non-JSON value
        # raises here rather than silently degrading to ``str``.
        payload = json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False)
        self._documents[partition][_validated_key(entity_key)] = payload

    def reserve(self, partition: Partition, entity_key: str) -> bool:
        reservations = self._reservations[partition]
        key = _validated_key(entity_key)
        if key in reservations:
            return False
        reservations.add(key)
        return True

    def health(self) -> NormalizedError | None:
        return None


class ClosedControlSurfaceStoreResolver:
    """Explicit registration keeps a vendor client from becoming Core policy."""

    def __init__(self, *, test_only: bool = False) -> None:
        self.test_only = test_only
        self._stores: dict[str, ControlSurfaceStateStore] = {}

    def register(self, store: ControlSurfaceStateStore) -> None:
        if not self.test_only:
            raise RuntimeError("Production state-store resolver is closed; use an approved adapter configuration")
        key = store.store_key.strip().lower()
        if not key or key in self._stores:
            raise ValueError("Store key is invalid or already registered")
        self._stores[key] = store

    def resolve(self, store_key: str) -> ControlSurfaceStateStore:
        try:
            return self._stores[store_key.strip().lower()]
        except KeyError:
            raise LookupError("Control-surface state store is not registered") from None

    def keys(self) -> tuple[str, ...]:
        return tuple(sorted(self._stores))


def fake_state_store_resolver() -> ClosedControlSurfaceStoreResolver:
    """Test-only resolver; the production resolver stays closed by default."""
    return ClosedControlSurfaceStoreResolver(test_only=True)


class FailingControlSurfaceStateStore:
    """Wraps a real store and injects outages on a fixed schedule.

    This is repository evidence that the engine survives a store outage
    honestly — it does not simulate a real backend's failure modes, and
    ``durable`` is inherited from whatever it wraps rather than asserted.

    ``fail_reads`` / ``fail_writes`` / ``fail_reserves`` count down: each
    matching call raises :class:`ControlSurfaceStoreUnavailable` and
    decrements its counter, so a test can express "the next two reads fail,
    then it recovers" without a mutable flag it has to remember to unset.
    """

    def __init__(
        self,
        wrapped: "ControlSurfaceStateStore",
        *,
        fail_reads: int = 0,
        fail_writes: int = 0,
        fail_reserves: int = 0,
    ) -> None:
        self._wrapped = wrapped
        self.store_key = wrapped.store_key
        self.durable = wrapped.durable
        self._fail_reads = fail_reads
        self._fail_writes = fail_writes
        self._fail_reserves = fail_reserves

    def read(self, partition: Partition, entity_key: str) -> dict[str, Any] | None:
        if self._fail_reads > 0:
            self._fail_reads -= 1
            raise ControlSurfaceStoreUnavailable("injected read failure")
        return self._wrapped.read(partition, entity_key)

    def write(self, partition: Partition, entity_key: str, document: dict[str, Any]) -> None:
        if self._fail_writes > 0:
            self._fail_writes -= 1
            raise ControlSurfaceStoreUnavailable("injected write failure")
        self._wrapped.write(partition, entity_key, document)

    def reserve(self, partition: Partition, entity_key: str) -> bool:
        if self._fail_reserves > 0:
            self._fail_reserves -= 1
            raise ControlSurfaceStoreUnavailable("injected reserve failure")
        return self._wrapped.reserve(partition, entity_key)

    def health(self) -> NormalizedError | None:
        if self._fail_reads or self._fail_writes or self._fail_reserves:
            return NormalizedError("injected_failure", "state store is configured to fail", retryable=True)
        return self._wrapped.health()
