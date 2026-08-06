"""R6-AC-14: server-owned durable persistence port, adapters and resolver.

These tests prove the repository contract and the seam: the engine keeps no
state of its own, project-scoped entities survive an engine restart against
the same store, and every document round-trips through JSON.  They do not
claim runtime durability — both repository adapters report ``durable = False``
and a test below pins that honesty.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from ubt_os.api.money_contracts import Money
from ubt_os.core.control_surface_persistence import (
    ClosedControlSurfaceStoreResolver,
    ControlSurfaceStateStore,
    InMemoryControlSurfaceStateStore,
    JsonDocumentControlSurfaceStateStore,
    Partition,
    fake_state_store_resolver,
)
from ubt_os.core.control_surfaces_core import (
    MAX_IDENTIFIER_LENGTH,
    ControlSurfaceEngine,
    Identity,
    Lifecycle,
    Role,
    Surface,
    WorkspaceContext,
    _decode_report,
    _decode_thread,
    _encode_report,
    _encode_thread,
)
from ubt_os.core.reporting_core import ReportPeriod, ReportRecord, ReportingCore

STORE_FACTORIES = (InMemoryControlSurfaceStateStore, JsonDocumentControlSurfaceStateStore)


def _context(project: str = "project-a", version: int = 1) -> WorkspaceContext:
    return WorkspaceContext("workspace-a", project, "subproject-a", version)


def _identity(role: Role = Role.OWNER, *projects: str) -> Identity:
    return Identity.server_principal("user-1", role, frozenset(projects or {"project-a"}))


def _records(project: str = "project-a") -> tuple[ReportRecord, ...]:
    """Mixed currencies and an incomplete record, so the snapshot carries
    missing_data, uncertainty and a fractional coverage worth round-tripping."""
    moment = datetime.now(UTC)
    return (
        ReportRecord("one", project, moment, revenue=Money(amount=500, scale=0, currency="USDT"), cost=Money(amount=10, scale=0, currency="USD"), conversion_count=2, source="source-a"),
        ReportRecord("two", project, moment, revenue=Money(amount=999, scale=2, currency="RUB"), conversion_count=1, source=None, complete=False),
    )


# --- port conformance -------------------------------------------------------


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_store_conformance_read_write_round_trip(factory: type[ControlSurfaceStateStore]) -> None:
    store = factory()
    assert store.read(Partition.THREAD, "absent") is None
    document = {"context": {"workspace_id": "w", "project_id": "p", "subproject_id": None, "version": 3}}
    store.write(Partition.THREAD, "entity-1", document)
    assert store.read(Partition.THREAD, "entity-1") == document
    assert store.health() is None


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_store_reservation_is_atomic_and_partition_scoped(factory: type[ControlSurfaceStateStore]) -> None:
    store = factory()
    assert store.reserve(Partition.REQUEST_LEDGER, "request-1") is True
    assert store.reserve(Partition.REQUEST_LEDGER, "request-1") is False
    # the same key in another partition is a different reservation
    assert store.reserve(Partition.THREAD, "request-1") is True


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_store_rejects_unbounded_or_empty_keys(factory: type[ControlSurfaceStateStore]) -> None:
    store = factory()
    with pytest.raises(ValueError):
        store.write(Partition.THREAD, "", {"a": 1})
    with pytest.raises(ValueError):
        store.read(Partition.THREAD, "x" * 2049)


def test_stored_documents_cannot_be_mutated_through_a_returned_reference() -> None:
    store = InMemoryControlSurfaceStateStore()
    document: dict[str, object] = {"processed": ["a"]}
    store.write(Partition.THREAD, "entity", document)
    document["processed"] = ["tampered"]
    returned = store.read(Partition.THREAD, "entity")
    assert returned is not None
    returned["processed"] = ["tampered-again"]
    assert store.read(Partition.THREAD, "entity") == {"processed": ["a"]}


def test_json_store_rejects_a_non_serializable_document() -> None:
    store = JsonDocumentControlSurfaceStateStore()
    with pytest.raises(TypeError):
        store.write(Partition.THREAD, "entity", {"value": object()})


# --- engine holds no state of its own ---------------------------------------


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_engine_state_survives_a_restart_against_the_same_store(factory: type[ControlSurfaceStateStore]) -> None:
    store = factory()
    first = ControlSurfaceEngine(store)
    proposed = first.dispatch(
        surface=Surface.BROWSER,
        identity=_identity(),
        context=_context(),
        command="action.propose",
        action_type="publication.publish",
        request_id="propose-1",
    )
    assert proposed.lifecycle == Lifecycle.PROPOSED and proposed.action is not None

    # the engine instance is discarded; only the store carries state forward
    restarted = ControlSurfaceEngine(store)
    confirmed = restarted.dispatch(
        surface=Surface.TELEGRAM_FAKE,
        identity=_identity(),
        context=_context(),
        command="action.confirm",
        confirmation_token=proposed.action.confirmation_token,
        request_id="confirm-1",
    )
    assert confirmed.lifecycle == Lifecycle.APPROVED


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_replay_protection_survives_a_restart(factory: type[ControlSurfaceStateStore]) -> None:
    store = factory()
    ControlSurfaceEngine(store).dispatch(
        surface=Surface.BROWSER,
        identity=_identity(),
        context=_context(),
        command="surface.menu",
        request_id="once",
    )
    replay = ControlSurfaceEngine(store).dispatch(
        surface=Surface.BROWSER,
        identity=_identity(),
        context=_context(),
        command="surface.menu",
        request_id="once",
    )
    assert replay.lifecycle == Lifecycle.DUPLICATE and replay.duplicate


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_reports_survive_a_restart_with_currency_boundaries_intact(factory: type[ControlSurfaceStateStore]) -> None:
    store = factory()
    records = (
        ReportRecord("one", "project-a", datetime.now(UTC), revenue=Money(amount=500, scale=0, currency="USDT"), cost=Money(amount=10, scale=0, currency="USD"), conversion_count=2, source="source-a"),
    )
    created = ControlSurfaceEngine(store).dispatch(
        surface=Surface.BROWSER,
        identity=_identity(),
        context=_context(),
        command="report.request",
        report_period=ReportPeriod.ON_DEMAND,
        records=records,
        request_id="report-1",
    )
    assert created.report is not None

    page = ControlSurfaceEngine(store).page_reports(identity=_identity(), context=_context())
    assert len(page.items) == 1
    assert page.items[0]["report_id"] == created.report.report_id
    assert page.items[0]["project_id"] == "project-a"


def test_engine_does_not_keep_lifecycle_state_outside_the_store() -> None:
    """A second engine on a fresh store must not see the first engine's work."""
    shared_identity = _identity()
    first_store = InMemoryControlSurfaceStateStore()
    created = ControlSurfaceEngine(first_store).dispatch(
        surface=Surface.BROWSER,
        identity=shared_identity,
        context=_context(),
        command="report.request",
        records=_records(),
        request_id="report-1",
    )
    assert created.report is not None

    # the work is visible through the store that recorded it ...
    carried = ControlSurfaceEngine(first_store).page_reports(identity=shared_identity, context=_context())
    assert len(carried.items) == 1
    # ... and nowhere else, so no state escaped into the engine or a global
    isolated = ControlSurfaceEngine(InMemoryControlSurfaceStateStore())
    assert isolated.page_reports(identity=shared_identity, context=_context()).items == ()


# --- codec fidelity ---------------------------------------------------------


def test_report_snapshot_round_trip_preserves_every_field() -> None:
    """page_reports only projects three fields; the codec must keep them all."""
    report = ReportingCore().build(
        report_id="report-1",
        project_id="project-a",
        period=ReportPeriod.ON_DEMAND,
        records=_records(),
    )
    # the fixture is deliberately lossy-looking: mixed currencies, an
    # incomplete record and an unattributed record
    assert report.missing_data and report.uncertainty
    assert report.coverage is not None and 0 < report.coverage < 1
    assert len(report.revenue_by_currency) == 2

    restored = _decode_report(json.loads(json.dumps(_encode_report(report))))
    assert restored == report


def test_thread_round_trip_preserves_actions_reports_and_ledgers() -> None:
    store = InMemoryControlSurfaceStateStore()
    engine = ControlSurfaceEngine(store)
    engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="publication.publish", request_id="p1")
    engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="report.request", records=_records(), delivery_available=False, request_id="r1")

    stored = store.read(Partition.THREAD, ControlSurfaceEngine._thread_key(_identity(), _context()))
    assert stored is not None
    thread = _decode_thread(stored)
    assert thread.actions and thread.reports and thread.processed
    assert set(thread.deliveries.values()) == {Lifecycle.RETRYABLE}
    assert _encode_thread(thread) == stored


# --- bounded identifiers ----------------------------------------------------


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_unbounded_identifier_is_rejected_instead_of_escaping_the_state_machine(factory: type[ControlSurfaceStateStore]) -> None:
    """Keys are derived from these values, so the store must never see them."""
    engine = ControlSurfaceEngine(factory())
    oversized = "p" * (MAX_IDENTIFIER_LENGTH + 1)
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({oversized}))
    response = engine.dispatch(
        surface=Surface.BROWSER,
        identity=identity,
        context=WorkspaceContext("workspace-a", oversized, "subproject-a", 1),
        command="surface.menu",
        request_id="menu-1",
    )
    assert response.lifecycle == Lifecycle.REJECTED
    assert response.error is not None and response.error.code == "invalid_context_identifier"


def test_page_reports_rejects_an_unbounded_identifier_without_raising() -> None:
    engine = ControlSurfaceEngine()
    oversized = "p" * (MAX_IDENTIFIER_LENGTH + 1)
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({oversized}))
    page = engine.page_reports(identity=identity, context=WorkspaceContext("workspace-a", oversized, None, 1))
    assert page.items == () and page.next_cursor is None


def test_identifiers_at_the_bound_are_accepted() -> None:
    engine = ControlSurfaceEngine()
    exact = "p" * MAX_IDENTIFIER_LENGTH
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({exact}))
    response = engine.dispatch(
        surface=Surface.BROWSER,
        identity=identity,
        context=WorkspaceContext("workspace-a", exact, None, 1),
        command="surface.menu",
        request_id="menu-1",
    )
    assert response.lifecycle == Lifecycle.READY


# --- context switch across one stored entity --------------------------------


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_same_project_context_switch_is_not_rolled_back_by_the_source_thread(factory: type[ControlSurfaceStateStore]) -> None:
    """Source and target map to one stored entity; the switch must still win."""
    store = factory()
    engine = ControlSurfaceEngine(store)
    proposed = engine.dispatch(
        surface=Surface.BROWSER,
        identity=_identity(),
        context=_context(),
        command="action.propose",
        action_type="publication.publish",
        request_id="propose-1",
    )
    assert proposed.action is not None

    target = _context()
    switched = engine.dispatch(
        surface=Surface.BROWSER,
        identity=_identity(),
        context=target,
        command="context.switch",
        switch_confirmation_token=engine.context_switch_token(_context(), target),
        request_id="switch-1",
    )
    assert switched.context is not None and switched.context.version == 2

    # proposals were cleared by the switch, so the stale token finds no action
    # instead of tripping a rolled-back context version
    restarted = ControlSurfaceEngine(store)
    stale = restarted.dispatch(
        surface=Surface.BROWSER,
        identity=_identity(),
        context=switched.context,
        command="action.confirm",
        confirmation_token=proposed.action.confirmation_token,
        request_id="confirm-1",
    )
    assert stale.error is not None and stale.error.code == "stale_confirmation"


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_context_switch_without_prior_active_context_persists_the_new_version(factory: type[ControlSurfaceStateStore]) -> None:
    store = factory()
    target = _context()
    switched = ControlSurfaceEngine(store).dispatch(
        surface=Surface.BROWSER,
        identity=_identity(),
        context=target,
        command="context.switch",
        switch_confirmation_token=ControlSurfaceEngine(store).context_switch_token(target, target),
        request_id="switch-1",
    )
    assert switched.context is not None and switched.context.version == 2

    stale = ControlSurfaceEngine(store).dispatch(
        surface=Surface.BROWSER,
        identity=_identity(),
        context=_context(version=1),
        command="action.confirm",
        confirmation_token="stale-token",
        request_id="confirm-1",
    )
    assert stale.error is not None and stale.error.code == "stale_context"


# --- project isolation at the persistence boundary --------------------------


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_persisted_entities_are_project_scoped(factory: type[ControlSurfaceStateStore]) -> None:
    store = factory()
    engine = ControlSurfaceEngine(store)
    identity = _identity(Role.OWNER, "project-a", "project-b")
    engine.dispatch(surface=Surface.BROWSER, identity=identity, context=_context("project-a"), command="report.request", records=_records("project-a"), request_id="a-1")
    engine.dispatch(surface=Surface.BROWSER, identity=identity, context=_context("project-b"), command="surface.menu", request_id="b-1")

    # project-a persisted a report; project-b must not observe it
    page_a = engine.page_reports(identity=identity, context=_context("project-a"))
    assert len(page_a.items) == 1 and page_a.items[0]["project_id"] == "project-a"
    page_b = engine.page_reports(identity=identity, context=_context("project-b"))
    assert page_b.items == ()
    # the same request id is a fresh reservation in a different project
    reused = engine.dispatch(surface=Surface.BROWSER, identity=identity, context=_context("project-b"), command="surface.menu", request_id="a-1")
    assert reused.lifecycle == Lifecycle.READY


# --- resolver ---------------------------------------------------------------


def test_production_resolver_is_closed_by_default() -> None:
    resolver = ClosedControlSurfaceStoreResolver()
    with pytest.raises(RuntimeError):
        resolver.register(InMemoryControlSurfaceStateStore())


def test_fake_resolver_registers_resolves_and_rejects_duplicates() -> None:
    resolver = fake_state_store_resolver()
    store = InMemoryControlSurfaceStateStore("memory")
    resolver.register(store)
    resolver.register(JsonDocumentControlSurfaceStateStore("json"))
    assert resolver.resolve("MEMORY") is store
    assert resolver.keys() == ("json", "memory")
    with pytest.raises(ValueError):
        resolver.register(InMemoryControlSurfaceStateStore("memory"))
    with pytest.raises(LookupError):
        resolver.resolve("postgres")


# --- honesty ----------------------------------------------------------------


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_repository_adapters_never_claim_runtime_durability(factory: type[ControlSurfaceStateStore]) -> None:
    store = factory()
    assert store.durable is False
    assert ControlSurfaceEngine(store).state_is_durable() is False


def test_default_engine_backend_is_the_repository_adapter() -> None:
    engine = ControlSurfaceEngine()
    assert isinstance(engine.state_store, InMemoryControlSurfaceStateStore)
    assert engine.state_is_durable() is False


# --- failure injection: the engine must never turn an outage into false success -----


def _failing_wrapped(**failures):
    from ubt_os.core.control_surface_persistence import FailingControlSurfaceStateStore, InMemoryControlSurfaceStateStore

    return FailingControlSurfaceStateStore(InMemoryControlSurfaceStateStore(), **failures)


def test_a_read_failure_during_dispatch_reports_unavailable_not_rejected() -> None:
    """Unavailable is not the same as rejected: one is retryable, one is final."""
    from ubt_os.core.control_surfaces_core import ControlSurfaceEngine, Identity, Lifecycle, Role, Surface, WorkspaceContext

    engine = ControlSurfaceEngine(_failing_wrapped(fail_reads=1))
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({"project-a"}))
    context = WorkspaceContext("workspace-a", "project-a", None, 1)
    result = engine.dispatch(surface=Surface.BROWSER, identity=identity, context=context, command="surface.menu", request_id="f1")
    assert result.lifecycle == Lifecycle.UNAVAILABLE
    assert result.error is not None and result.error.code == "state_store_unavailable" and result.error.retryable


def test_a_write_failure_during_dispatch_never_reports_success() -> None:
    from ubt_os.core.control_surfaces_core import ControlSurfaceEngine, Identity, Lifecycle, Role, Surface, WorkspaceContext

    engine = ControlSurfaceEngine(_failing_wrapped(fail_writes=1))
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({"project-a"}))
    context = WorkspaceContext("workspace-a", "project-a", None, 1)
    result = engine.dispatch(surface=Surface.BROWSER, identity=identity, context=context, command="action.propose", action_type="report.preview", request_id="f2")
    assert result.lifecycle == Lifecycle.UNAVAILABLE
    assert result.action is None


def test_dispatch_recovers_once_the_injected_failures_are_exhausted() -> None:
    """The schedule counts down; it is not a permanent break."""
    from ubt_os.core.control_surfaces_core import ControlSurfaceEngine, Identity, Lifecycle, Role, Surface, WorkspaceContext

    engine = ControlSurfaceEngine(_failing_wrapped(fail_reads=1))
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({"project-a"}))
    context = WorkspaceContext("workspace-a", "project-a", None, 1)
    first = engine.dispatch(surface=Surface.BROWSER, identity=identity, context=context, command="surface.menu", request_id="f3")
    second = engine.dispatch(surface=Surface.BROWSER, identity=identity, context=context, command="surface.menu", request_id="f4")
    assert first.lifecycle == Lifecycle.UNAVAILABLE
    assert second.lifecycle == Lifecycle.READY


def test_a_read_failure_during_projection_reports_unavailable_not_an_empty_queue() -> None:
    from ubt_os.core.control_surfaces_core import ControlSurfaceEngine, Identity, Role, WorkspaceContext

    engine = ControlSurfaceEngine(_failing_wrapped(fail_reads=1))
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({"project-a"}))
    context = WorkspaceContext("workspace-a", "project-a", None, 1)
    view = engine.projection(identity=identity, context=context)
    assert view.authorized is False
    assert view.error is not None and view.error.code == "state_store_unavailable"
    assert view.awaiting_decision == ()


def test_a_second_read_failure_during_projection_is_also_caught() -> None:
    """projection() touches the store twice; both call sites must be guarded."""
    from ubt_os.core.control_surfaces_core import ControlSurfaceEngine, Identity, Role, Surface, WorkspaceContext
    from ubt_os.core.control_surface_persistence import InMemoryControlSurfaceStateStore, FailingControlSurfaceStateStore

    base = InMemoryControlSurfaceStateStore()
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({"project-a"}))
    context = WorkspaceContext("workspace-a", "project-a", None, 1)
    # establish a thread on an unwrapped store first, then read it back
    # through a store that fails only on its second call
    ControlSurfaceEngine(base).dispatch(surface=Surface.BROWSER, identity=identity, context=context, command="surface.menu", request_id="f5")
    engine = ControlSurfaceEngine(FailingControlSurfaceStateStore(base, fail_reads=2))
    view = engine.projection(identity=identity, context=context)
    assert view.authorized is False
    assert view.error is not None and view.error.code == "state_store_unavailable"


def test_a_read_failure_during_rendered_reports_reports_unavailable_not_no_reports_produced() -> None:
    from ubt_os.core.control_surfaces_core import ControlSurfaceEngine, Identity, Role, WorkspaceContext

    engine = ControlSurfaceEngine(_failing_wrapped(fail_reads=1))
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({"project-a"}))
    context = WorkspaceContext("workspace-a", "project-a", None, 1)
    result = engine.rendered_reports(identity=identity, context=context)
    assert result.authorized is False
    assert result.error is not None and result.error.code == "state_store_unavailable"


def test_is_paused_fails_closed_on_a_read_failure() -> None:
    """An outage must never look like confirmation that nothing is paused."""
    from ubt_os.core.control_surfaces_core import ControlSurfaceEngine

    engine = ControlSurfaceEngine(_failing_wrapped(fail_reads=1))
    assert engine.is_paused("workspace-a") is True


def test_is_paused_reports_the_real_state_once_the_store_recovers() -> None:
    from ubt_os.core.control_surfaces_core import ControlSurfaceEngine

    engine = ControlSurfaceEngine(_failing_wrapped(fail_reads=1))
    assert engine.is_paused("workspace-a") is True  # the injected failure
    assert engine.is_paused("workspace-a") is False  # recovered; genuinely unpaused


def test_failing_store_reports_its_own_health_while_configured_to_fail() -> None:
    store = _failing_wrapped(fail_reads=3)
    health = store.health()
    assert health is not None and health.code == "injected_failure" and health.retryable


def test_a_reserve_failure_during_dispatch_reports_unavailable() -> None:
    from ubt_os.core.control_surfaces_core import ControlSurfaceEngine, Identity, Lifecycle, Role, Surface, WorkspaceContext

    engine = ControlSurfaceEngine(_failing_wrapped(fail_reserves=1))
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({"project-a"}))
    context = WorkspaceContext("workspace-a", "project-a", None, 1)
    result = engine.dispatch(surface=Surface.BROWSER, identity=identity, context=context, command="surface.menu", request_id="f6")
    assert result.lifecycle == Lifecycle.UNAVAILABLE
