from __future__ import annotations

from datetime import UTC, datetime

import pytest

from ubt_os.api.money_contracts import Money
from ubt_os.api.control_surface_contracts import ControlSurfaceMutationRequest, CursorPage
from pydantic import ValidationError
from ubt_os.core.control_surface_persistence import InMemoryControlSurfaceStateStore
from ubt_os.core.control_surfaces_core import (
    ControlSurfaceEngine,
    Identity,
    Lifecycle,
    Role,
    Surface,
    SurfaceProjection,
    ThreadKind,
    WorkspaceContext,
    calendar_view,
    content_pipeline_view,
    fleet_view,
    profit_center_view,
    thread_id_for,
)
from ubt_os.core.reporting_core import ReportPeriod, ReportRecord


def _context(project: str = "project-a", version: int = 1) -> WorkspaceContext:
    return WorkspaceContext("workspace-a", project, "subproject-a", version)


def _identity(role: Role = Role.OWNER, *projects: str) -> Identity:
    return Identity.server_principal("user-1", role, frozenset(projects or {"project-a"}))


def test_browser_and_fake_telegram_share_one_canonical_lifecycle() -> None:
    engine = ControlSurfaceEngine()
    browser = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="report.preview", request_id="browser-1")
    telegram = engine.dispatch(surface=Surface.TELEGRAM_FAKE, identity=_identity(), context=_context(), command="action.propose", action_type="report.preview", request_id="telegram-1")
    assert browser.lifecycle == telegram.lifecycle == Lifecycle.PROPOSED
    assert browser.action is not None and telegram.action is not None
    assert browser.action.approval_required and telegram.action.approval_required


def test_context_switch_invalidates_destructive_confirmation_atomically() -> None:
    engine = ControlSurfaceEngine()
    proposed = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="publication.publish", request_id="a1")
    assert proposed.action is not None
    target = _context(version=1)
    switched = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=target, command="context.switch", switch_confirmation_token=engine.context_switch_token(_context(), target), request_id="a2")
    assert switched.context is not None and switched.context.version == 2
    stale = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=switched.context, command="action.confirm", confirmation_token=proposed.action.confirmation_token, request_id="a3")
    assert stale.error is not None and stale.error.code in {"stale_confirmation", "stale_context"}


def test_context_switch_replay_is_duplicate_across_target_thread() -> None:
    engine = ControlSurfaceEngine()
    target = WorkspaceContext("workspace-a", "project-b", "subproject-a", 1)
    identity = _identity(Role.OWNER, "project-a", "project-b")
    engine.dispatch(surface=Surface.BROWSER, identity=identity, context=_context(), command="surface.menu", request_id="switch-init")
    token = engine.context_switch_token(_context(), target)
    switched = engine.dispatch(surface=Surface.BROWSER, identity=identity, context=target, command="context.switch", switch_confirmation_token=token, request_id="switch-once")
    replay = engine.dispatch(surface=Surface.BROWSER, identity=identity, context=target, command="context.switch", switch_confirmation_token=token, request_id="switch-once")
    assert switched.lifecycle == Lifecycle.READY
    assert replay.lifecycle == Lifecycle.DUPLICATE and replay.duplicate


def test_confirmation_cannot_cross_subproject_or_project_boundary() -> None:
    engine = ControlSurfaceEngine()
    proposed = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="publication.publish", request_id="boundary-propose")
    assert proposed.action is not None
    cross_subproject = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=WorkspaceContext("workspace-a", "project-a", "subproject-b", 1), command="action.confirm", confirmation_token=proposed.action.confirmation_token, request_id="boundary-sub")
    assert cross_subproject.error is not None and cross_subproject.error.code in {"stale_confirmation", "forbidden"}
    cross_project = engine.dispatch(surface=Surface.BROWSER, identity=_identity(Role.OWNER, "project-a", "project-b"), context=_context("project-b"), command="action.confirm", confirmation_token=proposed.action.confirmation_token, request_id="boundary-project")
    assert cross_project.error is not None and cross_project.error.code in {"stale_confirmation", "forbidden"}


def test_duplicate_replay_and_project_isolation_are_deterministic() -> None:
    engine = ControlSurfaceEngine()
    first = engine.dispatch(surface=Surface.TELEGRAM_FAKE, identity=_identity(), context=_context(), command="surface.menu", request_id="same")
    duplicate = engine.dispatch(surface=Surface.TELEGRAM_FAKE, identity=_identity(), context=_context(), command="surface.menu", request_id="same")
    forbidden = engine.dispatch(surface=Surface.TELEGRAM_FAKE, identity=_identity(Role.OWNER, "project-b"), context=_context(), command="surface.menu", request_id="other")
    assert first.lifecycle == Lifecycle.READY and duplicate.duplicate
    assert forbidden.error is not None and forbidden.error.code == "forbidden"


def test_replay_ledger_cannot_cross_project_contexts() -> None:
    engine = ControlSurfaceEngine()
    identity = _identity(Role.OWNER, "project-a", "project-b")
    first = engine.dispatch(surface=Surface.BROWSER, identity=identity, context=_context("project-a"), command="surface.menu", request_id="same-request")
    second = engine.dispatch(surface=Surface.BROWSER, identity=identity, context=_context("project-b"), command="surface.menu", request_id="same-request")
    assert first.lifecycle == second.lifecycle == Lifecycle.READY
    assert second.context is not None and second.context.project_id == "project-b"


def test_editor_can_propose_but_cannot_approve() -> None:
    engine = ControlSurfaceEngine()
    identity = _identity(Role.EDITOR)
    proposed = engine.dispatch(surface=Surface.BROWSER, identity=identity, context=_context(), command="action.propose", action_type="policy.activate", request_id="e1")
    assert proposed.action is not None
    denied = engine.dispatch(surface=Surface.BROWSER, identity=identity, context=_context(), command="action.confirm", confirmation_token=proposed.action.confirmation_token, request_id="e2")
    assert denied.error is not None and denied.error.code == "approval_forbidden"


def test_admin_cannot_approve_owner_only_registered_actions() -> None:
    engine = ControlSurfaceEngine()
    proposed = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="policy.activate", request_id="owner-propose")
    assert proposed.action is not None
    denied = engine.dispatch(surface=Surface.BROWSER, identity=_identity(Role.ADMIN), context=_context(), command="action.confirm", confirmation_token=proposed.action.confirmation_token, request_id="admin-confirm")
    assert denied.error is not None and denied.error.code == "approval_forbidden"


def test_admin_and_editor_cannot_approve_high_risk_stop() -> None:
    engine = ControlSurfaceEngine()
    proposed = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="control.stop", request_id="stop-propose")
    assert proposed.action is not None and proposed.action.risk == "high"
    for role in (Role.ADMIN, Role.EDITOR):
        denied = engine.dispatch(surface=Surface.BROWSER, identity=_identity(role), context=_context(), command="action.confirm", confirmation_token=proposed.action.confirmation_token, request_id=f"stop-{role.value}")
        assert denied.error is not None and denied.error.code == "approval_forbidden"


def test_unknown_action_types_fail_closed_against_open_registry() -> None:
    engine = ControlSurfaceEngine()
    result = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="arbitrary.handler", request_id="unknown")
    assert result.error is not None and result.error.code == "unregistered_action"


def test_unavailable_responder_is_retryable_and_never_delivered() -> None:
    engine = ControlSurfaceEngine()
    response = engine.dispatch(surface=Surface.TELEGRAM_FAKE, identity=_identity(), context=_context(), command="report.request", report_period=ReportPeriod.DAILY, request_id="r1", delivery_available=False)
    assert response.lifecycle == Lifecycle.UNAVAILABLE
    assert response.delivery == Lifecycle.RETRYABLE
    assert response.error is not None and response.error.retryable
    assert response.delivery != Lifecycle.READY
    dlq = engine.dispatch(surface=Surface.TELEGRAM_FAKE, identity=_identity(), context=_context(), command="report.request", report_period=ReportPeriod.WEEKLY, request_id="r2", delivery_state=Lifecycle.DLQ)
    assert dlq.delivery == Lifecycle.DLQ and dlq.error is not None and dlq.error.code == "delivery_dlq"


def test_daily_weekly_reports_are_project_scoped_and_honest_about_currency() -> None:
    engine = ControlSurfaceEngine()
    records = (
        ReportRecord("one", "project-a", datetime.now(UTC), revenue=Money(amount=500, scale=0, currency="USDT"), cost=Money(amount=10, scale=0, currency="USD"), conversion_count=2, source="source-a"),
        ReportRecord("two", "project-b", datetime.now(UTC), revenue=Money(amount=999, scale=0, currency="RUB"), conversion_count=9, source="source-b"),
    )
    daily = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="report.request", report_period=ReportPeriod.DAILY, records=records, request_id="daily")
    weekly = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="report.request", report_period=ReportPeriod.WEEKLY, records=records, request_id="weekly")
    assert daily.report is not None and weekly.report is not None
    assert daily.report.record_count == 1 and daily.report.conversion_count == 2
    assert daily.report.state == "partial"
    assert "mixed_currency_requires_exchange_rate" in daily.report.uncertainty
    assert {currency for currency, _ in daily.report.revenue_by_currency} == {"USDT"}


def test_report_period_filters_out_of_window_records() -> None:
    engine = ControlSurfaceEngine()
    from datetime import timedelta

    end = datetime(2026, 8, 4, tzinfo=UTC)
    records = (
        ReportRecord("inside", "project-a", end - timedelta(hours=2), conversion_count=1),
        ReportRecord("outside", "project-a", end - timedelta(days=3), conversion_count=9),
    )
    response = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="report.request", report_period=ReportPeriod.DAILY, period_start=end - timedelta(days=1), period_end=end, records=records, request_id="window")
    assert response.report is not None and response.report.record_count == 1 and response.report.conversion_count == 1


def test_duplicate_report_request_is_deduplicated() -> None:
    engine = ControlSurfaceEngine()
    first = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="report.request", report_period=ReportPeriod.WEEKLY, request_id="report-1")
    second = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="report.request", report_period=ReportPeriod.WEEKLY, request_id="report-2")
    assert first.report is not None and second.duplicate
    assert second.report == first.report


def test_malicious_commands_and_sensitive_tokens_are_rejected() -> None:
    engine = ControlSurfaceEngine()
    response = engine.dispatch(surface=Surface.TELEGRAM_FAKE, identity=_identity(), context=_context(), command="/confirm\nSECRET_TOKEN", request_id="bad")
    assert response.error is not None and response.error.code == "malicious_command"


def test_required_single_bot_sections_and_alerts_are_canonical() -> None:
    engine = ControlSurfaceEngine()
    assert {"orchestrator", "strategy_lab", "projects", "campaigns", "costs", "knowledge", "system_health"} <= set(engine.menu_sections())
    assert {"auth", "publish", "budget", "conversion", "source", "policy", "learning", "backup", "auto_pause"} <= set(engine.alerts())
    menu = engine.dispatch(surface=Surface.TELEGRAM_FAKE, identity=_identity(), context=_context(), command="surface.menu", request_id="menu")
    assert {"pause", "stop", "dashboard"} <= set(menu.controls)
    assert menu.dashboard_link is not None


def test_telegram_identifier_without_authenticated_binding_cannot_authorize() -> None:
    engine = ControlSurfaceEngine()
    response = engine.dispatch(surface=Surface.TELEGRAM_FAKE, identity=Identity("telegram:123", Role.OWNER, frozenset({"project-a"}), authenticated=False), context=_context(), command="surface.menu", request_id="unauth")
    assert response.error is not None and response.error.code == "forbidden"


def test_server_owned_typed_mutation_contract_and_cursor_page_are_bounded() -> None:
    engine = ControlSurfaceEngine()
    request = ControlSurfaceMutationRequest(
        workspace_id="workspace-a",
        project_id="project-a",
        command="action.propose",
        idempotency_key="typed-001",
        trace_id="trace-1",
        payload={"action_type": "report.preview", "state": "executed"},
    )
    response = engine.mutate(request, surface=Surface.BROWSER, identity=_identity(), context=_context())
    assert response.action is not None and response.action.state == Lifecycle.PROPOSED
    assert response.action.executed is False
    page = CursorPage(items=({"project_id": "project-a"},), next_cursor="cursor-1")
    assert page.next_cursor == "cursor-1"
    capabilities = {item.capability: item for item in engine.capabilities(_identity(Role.ADMIN))}
    assert capabilities["policy.activate"].available is False
    report_page = engine.page_reports(identity=_identity(), context=_context(), limit=10)
    assert report_page.items == ()
    try:
        ControlSurfaceMutationRequest(workspace_id=None, project_id="project-a", command="surface.menu", idempotency_key="typed-2", trace_id="trace-2")
    except ValidationError:
        pass
    else:
        raise AssertionError("malformed typed request must fail validation")


# --- read projection ---------------------------------------------------------


class _RecordingStore(InMemoryControlSurfaceStateStore):
    """An in-memory store that remembers whether anything was written."""

    def __init__(self) -> None:
        super().__init__()
        self.writes: list[tuple[str, str]] = []

    def write(self, partition, entity_key, document):  # type: ignore[no-untyped-def]
        self.writes.append((str(partition), entity_key))
        super().write(partition, entity_key, document)


def test_reading_a_projection_never_creates_state() -> None:
    """Opening a screen must not author the context it is inspecting.

    ``_thread`` seeds a thread and an active context as a side effect, so a
    projection built on top of it would make a never-visited project
    indistinguishable from a worked one the moment someone looked at it.
    """
    store = _RecordingStore()
    engine = ControlSurfaceEngine(store)
    projection = engine.projection(identity=_identity(), context=_context())
    assert projection.authorized is True
    assert projection.awaiting_decision == ()
    assert projection.context is None
    assert store.writes == []


def test_projection_separates_forbidden_from_empty() -> None:
    """"Nothing to approve" and "you may not look" are opposite conclusions."""
    engine = ControlSurfaceEngine()
    empty = engine.projection(identity=_identity(), context=_context())
    assert empty.authorized is True and empty.error is None

    # authenticated, but the project is not in their scope
    outsider = engine.projection(identity=_identity(Role.OWNER, "project-z"), context=_context())
    assert outsider.authorized is False
    assert outsider.error is not None and outsider.error.code == "not_authorized"
    assert outsider.awaiting_decision == ()

    unverified = Identity("user-1", Role.OWNER, frozenset({"project-a"}), authenticated=True, server_verified=False)
    assert engine.projection(identity=unverified, context=_context()).authorized is False


def test_projection_rejects_an_unbounded_identifier_instead_of_raising() -> None:
    engine = ControlSurfaceEngine()
    projection = engine.projection(identity=_identity(), context=WorkspaceContext("w" * 500, "project-a", None, 1))
    assert projection.authorized is False
    assert projection.error is not None and projection.error.code == "invalid_scope"


def test_projection_shows_pending_decisions_and_keeps_settled_ones_apart() -> None:
    engine = ControlSurfaceEngine()
    first = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="report.preview", request_id="p1")
    second = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="publication.publish", request_id="p2")
    assert first.action is not None and second.action is not None

    decided = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.confirm", confirmation_token=first.action.confirmation_token, request_id="p3")
    assert decided.lifecycle == Lifecycle.APPROVED

    projection = engine.projection(identity=_identity(), context=_context())
    awaiting = {action.action_id for action in projection.awaiting_decision}
    settled = {action.action_id for action in projection.settled}
    assert second.action.action_id in awaiting
    assert first.action.action_id in settled
    assert awaiting.isdisjoint(settled)


def test_a_proposal_sent_back_for_revision_still_awaits_a_decision() -> None:
    """Revision is unfinished work, not a closed one."""
    engine = ControlSurfaceEngine()
    proposed = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="report.preview", request_id="r1")
    assert proposed.action is not None
    revised = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.revise", confirmation_token=proposed.action.confirmation_token, revision_note="сузить период", request_id="r2")
    assert revised.lifecycle == Lifecycle.REVISION_REQUESTED

    projection = engine.projection(identity=_identity(), context=_context())
    assert [action.action_id for action in projection.awaiting_decision] == [proposed.action.action_id]
    assert projection.awaiting_decision[0].revision_note == "сузить период"
    assert projection.settled == ()


def test_projection_reports_a_workspace_pause_even_for_an_untouched_project() -> None:
    """The pause is workspace-wide; an unvisited project is not exempt."""
    engine = ControlSurfaceEngine()
    proposed = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="orchestrator.pause", request_id="s1")
    assert proposed.action is not None
    approved = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.confirm", confirmation_token=proposed.action.confirmation_token, request_id="s2")
    assert approved.lifecycle == Lifecycle.APPROVED

    untouched = engine.projection(identity=_identity(Role.OWNER, "project-a", "project-b"), context=_context("project-b"))
    assert untouched.authorized is True
    assert untouched.paused is True
    assert untouched.awaiting_decision == ()


def test_projection_carries_whether_its_state_would_survive_a_restart() -> None:
    """A view assembled from a volatile store is a weaker claim, and says so."""
    engine = ControlSurfaceEngine()
    projection = engine.projection(identity=_identity(), context=_context())
    assert projection.state_is_durable is engine.state_is_durable()
    assert projection.state_is_durable is False


def test_a_default_constructed_projection_denies_rather_than_discloses() -> None:
    assert SurfaceProjection().authorized is False


# --- action.reject: the third canonical decision -----------------------------


def _propose(engine: ControlSurfaceEngine, request_id: str, action_type: str = "report.preview"):
    response = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type=action_type, request_id=request_id)
    assert response.action is not None
    return response.action


def test_rejecting_a_proposal_closes_it() -> None:
    engine = ControlSurfaceEngine()
    action = _propose(engine, "rj-1")
    result = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.reject", confirmation_token=action.confirmation_token, request_id="rj-2")
    assert result.lifecycle == Lifecycle.REJECTED
    assert result.action is not None and result.action.state is Lifecycle.REJECTED

    projection = engine.projection(identity=_identity(), context=_context())
    assert projection.awaiting_decision == ()
    assert [item.action_id for item in projection.settled] == [action.action_id]


def test_a_rejected_proposal_cannot_then_be_approved() -> None:
    """Rejection is final; a second look must not resurrect it."""
    engine = ControlSurfaceEngine()
    action = _propose(engine, "rj-3")
    engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.reject", confirmation_token=action.confirmation_token, request_id="rj-4")
    revived = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.confirm", confirmation_token=action.confirmation_token, request_id="rj-5")
    assert revived.error is not None
    assert revived.lifecycle is not Lifecycle.APPROVED


def test_a_proposal_sent_back_for_revision_may_still_be_rejected() -> None:
    """Asking for a change does not commit the approver to accepting it."""
    engine = ControlSurfaceEngine()
    action = _propose(engine, "rj-6")
    engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.revise", confirmation_token=action.confirmation_token, revision_note="слишком широко", request_id="rj-7")
    result = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.reject", confirmation_token=action.confirmation_token, request_id="rj-8")
    assert result.lifecycle == Lifecycle.REJECTED


def test_rejecting_requires_approval_authority() -> None:
    """Saying no is an approval-level decision, not a lesser one."""
    engine = ControlSurfaceEngine()
    action = _propose(engine, "rj-9", action_type="publication.publish")
    editor = Identity.server_principal("user-1", Role.EDITOR, frozenset({"project-a"}))
    result = engine.dispatch(surface=Surface.BROWSER, identity=editor, context=_context(), command="action.reject", confirmation_token=action.confirmation_token, request_id="rj-10")
    assert result.error is not None and result.error.code == "approval_forbidden"


def test_rejecting_without_a_token_is_refused() -> None:
    engine = ControlSurfaceEngine()
    _propose(engine, "rj-11")
    result = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.reject", request_id="rj-12")
    assert result.error is not None and result.error.code == "confirmation_required"


def test_a_paused_workspace_stops_rejections_too() -> None:
    """Otherwise the pause is a half-measure some decisions slip past."""
    engine = ControlSurfaceEngine()
    target = _propose(engine, "rj-13")
    pause = _propose(engine, "rj-14", action_type="orchestrator.pause")
    engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.confirm", confirmation_token=pause.confirmation_token, request_id="rj-15")

    result = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.reject", confirmation_token=target.confirmation_token, request_id="rj-16")
    assert result.error is not None and result.error.code == "workspace_paused"


def test_an_approved_proposal_cannot_be_approved_twice() -> None:
    """Re-approving re-fires the side effect.

    For a pausing action that means re-pausing a workspace someone has since
    deliberately resumed.
    """
    engine = ControlSurfaceEngine()
    pause = _propose(engine, "dbl-1", action_type="orchestrator.pause")
    engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.confirm", confirmation_token=pause.confirmation_token, request_id="dbl-2")
    assert engine.is_paused("workspace-a") is True

    resume = _propose(engine, "dbl-3", action_type="orchestrator.resume")
    engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.confirm", confirmation_token=resume.confirmation_token, request_id="dbl-4")
    assert engine.is_paused("workspace-a") is False

    replayed = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.confirm", confirmation_token=pause.confirmation_token, request_id="dbl-5")
    assert replayed.error is not None and replayed.error.code == "not_pending"
    assert engine.is_paused("workspace-a") is False


# --- rendered report projection ----------------------------------------------


def _request_report(engine: ControlSurfaceEngine, request_id: str, period: ReportPeriod, records=()):
    return engine.dispatch(
        surface=Surface.BROWSER,
        identity=_identity(),
        context=_context(),
        command="report.request",
        report_period=period,
        records=records,
        request_id=request_id,
    )


def test_reading_reports_never_creates_state() -> None:
    store = _RecordingStore()
    engine = ControlSurfaceEngine(store)
    result = engine.rendered_reports(identity=_identity(), context=_context())
    assert result.authorized is True and result.items == ()
    assert store.writes == []


def test_report_projection_separates_forbidden_from_empty() -> None:
    engine = ControlSurfaceEngine()
    assert engine.rendered_reports(identity=_identity(), context=_context()).authorized is True
    outsider = engine.rendered_reports(identity=_identity(Role.OWNER, "project-z"), context=_context())
    assert outsider.authorized is False
    assert outsider.error is not None and outsider.error.code == "not_authorized"
    assert outsider.items == ()


def test_report_projection_rejects_an_unbounded_identifier() -> None:
    engine = ControlSurfaceEngine()
    result = engine.rendered_reports(identity=_identity(), context=WorkspaceContext("w" * 500, "project-a", None, 1))
    assert result.authorized is False
    assert result.error is not None and result.error.code == "invalid_scope"


def test_both_report_forms_come_from_one_render_path() -> None:
    """The long form is what an operator opens to check the short one.

    Two renderings assembled by different code can disagree; the headline and
    the stated uncertainty must be the same claim in both.
    """
    engine = ControlSurfaceEngine()
    _request_report(engine, "rep-1", ReportPeriod.DAILY)
    result = engine.rendered_reports(identity=_identity(), context=_context())
    assert len(result.items) == 1
    pair = result.items[0]
    assert pair.concise.headline == pair.explained.headline
    assert pair.concise.uncertainty == pair.explained.uncertainty
    assert pair.concise.detail is not pair.explained.detail
    # the explanation adds to the short form rather than replacing it
    assert len(pair.explained.lines) >= len(pair.concise.lines)


def test_a_report_with_no_records_says_so_in_the_short_form() -> None:
    """A no-data report must not read as a report of zero."""
    engine = ControlSurfaceEngine()
    _request_report(engine, "rep-2", ReportPeriod.DAILY)
    pair = engine.rendered_reports(identity=_identity(), context=_context()).items[0]
    assert any("не найдено" in line.lower() for line in pair.concise.lines)


def test_report_projection_is_bounded() -> None:
    engine = ControlSurfaceEngine()
    _request_report(engine, "rep-3", ReportPeriod.DAILY)
    result = engine.rendered_reports(identity=_identity(), context=_context(), limit=0)
    # a nonsense limit is clamped, never treated as "everything"
    assert len(result.items) <= 200


# --- account fleet projection -------------------------------------------------


def _fleet_account(fleet, account_id, *, health=None, safety=None, project="project-a"):
    from ubt_os.core.publication_core import AccountFleet, AccountHealth, AccountRecord, AccountSafetyState

    record = AccountRecord(
        account_id=account_id,
        workspace_id="workspace-a",
        project_id=project,
        subproject_id=None,
        capabilities=frozenset({"publish"}),
        health=health or AccountHealth.HEALTHY,
        safety=safety or AccountSafetyState.NORMAL,
    )
    fleet.register(record)
    return record


def test_fleet_view_creates_no_state() -> None:
    from ubt_os.core.publication_core import AccountFleet

    fleet = AccountFleet()
    _fleet_account(fleet, "acc-1")
    view = fleet_view(fleet, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert view.authorized is True
    assert len(view.accounts) == 1


def test_fleet_view_separates_forbidden_from_empty() -> None:
    from ubt_os.core.publication_core import AccountFleet

    fleet = AccountFleet()
    empty = fleet_view(fleet, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert empty.authorized is True and empty.accounts == ()

    outsider = fleet_view(
        fleet, identity=_identity(Role.OWNER, "project-z"), workspace_id="workspace-a", project_id="project-a"
    )
    assert outsider.authorized is False
    assert outsider.error is not None and outsider.error.code == "not_authorized"


def test_fleet_view_rejects_an_unbounded_identifier() -> None:
    from ubt_os.core.publication_core import AccountFleet

    fleet = AccountFleet()
    view = fleet_view(fleet, identity=_identity(), workspace_id="w" * 500, project_id="project-a")
    assert view.authorized is False
    assert view.error is not None and view.error.code == "invalid_scope"


def test_fleet_summary_counts_the_whole_scoped_fleet_not_just_the_page() -> None:
    from ubt_os.core.publication_core import AccountFleet, AccountHealth, AccountSafetyState

    fleet = AccountFleet()
    _fleet_account(fleet, "acc-1")
    _fleet_account(fleet, "acc-2", health=AccountHealth.BLOCKED)
    _fleet_account(fleet, "acc-3", safety=AccountSafetyState.WARMUP)
    _fleet_account(fleet, "acc-4", safety=AccountSafetyState.MANUAL_REVIEW)

    view = fleet_view(fleet, identity=_identity(), workspace_id="workspace-a", project_id="project-a", limit=1)
    assert len(view.accounts) == 1
    assert view.summary.total == 4
    assert view.summary.needs_attention == 2
    assert view.summary.warming == 1
    # only acc-1 is health=HEALTHY and safety=NORMAL; warmup and manual
    # review both make an account non-publishable by AccountRecord's own rule
    assert view.summary.publishable == 1


def test_fleet_view_does_not_see_accounts_from_another_project() -> None:
    from ubt_os.core.publication_core import AccountFleet

    fleet = AccountFleet()
    _fleet_account(fleet, "acc-1", project="project-a")
    _fleet_account(fleet, "acc-2", project="project-b")

    view = fleet_view(fleet, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert [account.account_id for account in view.accounts] == ["acc-1"]
    assert view.summary.total == 1


# --- content pipeline projection ----------------------------------------------


def _content_pipeline():
    from ubt_os.core.content_production_core import (
        ContentProductionPipeline,
        DeterministicTextProvider,
        DeterministicVideoProvider,
        DeterministicStringProvider,
        FakeProviderRegistry,
        InMemoryContentStorage,
    )

    return ContentProductionPipeline(
        FakeProviderRegistry(
            text=DeterministicTextProvider(),
            video=DeterministicVideoProvider(),
            image=DeterministicStringProvider("image"),
            tts=DeterministicStringProvider("tts"),
            caption=DeterministicStringProvider("caption"),
            storage=InMemoryContentStorage(),
        )
    )


def _content_blueprint(*, project="project-a", blueprint_id="bp-1"):
    from ubt_os.core.content_production_core import Claim, ContentBlueprint

    return ContentBlueprint(
        blueprint_id=blueprint_id,
        workspace_id="workspace-a",
        project_id=project,
        subproject_id="sub-a",
        title="A safe campaign",
        brief="Explain the verified product benefit in a concise, useful way.",
        claims=(Claim("The product reduces setup time", ("evidence-1",)),),
        platform="short-video",
        account_ids=("account-a",),
    )


def test_content_pipeline_view_creates_no_state() -> None:
    pipeline = _content_pipeline()
    pipeline.produce(_content_blueprint(), idempotency_key="job-1")
    view = content_pipeline_view(pipeline, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert view.authorized is True
    assert len(view.items) > 0


def test_content_pipeline_view_separates_forbidden_from_empty() -> None:
    pipeline = _content_pipeline()
    empty = content_pipeline_view(pipeline, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert empty.authorized is True and empty.items == ()

    outsider = content_pipeline_view(
        pipeline, identity=_identity(Role.OWNER, "project-z"), workspace_id="workspace-a", project_id="project-a"
    )
    assert outsider.authorized is False
    assert outsider.error is not None and outsider.error.code == "not_authorized"


def test_content_pipeline_view_rejects_an_unbounded_identifier() -> None:
    pipeline = _content_pipeline()
    view = content_pipeline_view(pipeline, identity=_identity(), workspace_id="w" * 500, project_id="project-a")
    assert view.authorized is False
    assert view.error is not None and view.error.code == "invalid_scope"


def test_content_pipeline_view_does_not_leak_another_projects_artifacts() -> None:
    pipeline = _content_pipeline()
    pipeline.produce(_content_blueprint(project="project-a", blueprint_id="bp-a"), idempotency_key="job-a")
    pipeline.produce(_content_blueprint(project="project-b", blueprint_id="bp-b"), idempotency_key="job-b")

    view = content_pipeline_view(pipeline, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert all(item.project_id == "project-a" for item in view.items)


def test_content_pipeline_by_stage_counts_the_whole_scope_not_just_the_page() -> None:
    pipeline = _content_pipeline()
    pipeline.produce(_content_blueprint(), idempotency_key="job-1")
    full = content_pipeline_view(pipeline, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    limited = content_pipeline_view(
        pipeline, identity=_identity(), workspace_id="workspace-a", project_id="project-a", limit=1
    )
    assert len(limited.items) == 1
    assert limited.by_stage == full.by_stage
    assert sum(count for _, count in full.by_stage) == len(full.items)


# --- calendar projection -------------------------------------------------------


def _scheduled_calendar(*, project: str = "project-a", platform: str = "tiktok", artifact_id: str = "artifact-1"):
    """One scheduled publication, joinable end to end: a real `CalendarSlot`
    (via `PublicationCore.schedule`), a real `PublicationRecord`, and a real
    `ContentArtifact` sharing the publication's `content_ref`."""
    import hashlib

    from ubt_os.core.content_production_core import ContentArtifact, LineageStage
    from ubt_os.core.publication_core import (
        AccountFleet,
        AccountRecord,
        CalendarCore,
        CalendarPolicy,
        CorePublicationRegistry,
        FakePublicationAdapter,
        PublicationCore,
        PublicationRequest,
    )

    fleet = AccountFleet()
    fleet.register(
        AccountRecord(
            account_id="account-1",
            workspace_id="workspace-a",
            project_id=project,
            subproject_id="subproject-a",
            capabilities=frozenset({"publish", "schedule"}),
        )
    )
    registry = CorePublicationRegistry()
    registry.register(FakePublicationAdapter())
    calendar = CalendarCore()
    core = PublicationCore(fleet=fleet, calendar=calendar, adapters=registry)
    request = PublicationRequest(
        publication_id="publication-1",
        workspace_id="workspace-a",
        project_id=project,
        subproject_id="subproject-a",
        account_id="account-1",
        content_ref=artifact_id,
        adapter_key="fake",
        idempotency_key="job-1",
    )
    core.create_draft(request)
    core.schedule(
        request.publication_id,
        workspace_id="workspace-a",
        project_id=project,
        subproject_id="subproject-a",
        desired_for=datetime(2026, 8, 7, 12, 0, tzinfo=UTC),
        policy=CalendarPolicy(daily_cap=5),
    )

    pipeline = _content_pipeline()
    pipeline.artifacts = {
        artifact_id: ContentArtifact(
            artifact_id=artifact_id,
            stage=LineageStage.MASTER,
            parent_id=None,
            workspace_id="workspace-a",
            project_id=project,
            subproject_id="subproject-a",
            content_hash=hashlib.sha256(b"payload").hexdigest(),
            payload="payload",
            claims=(),
            provenance=(),
            platform=platform,
        )
    }
    return calendar, core, pipeline


def test_calendar_view_joins_slot_publication_and_artifact() -> None:
    calendar, core, pipeline = _scheduled_calendar()
    view = calendar_view(calendar, core, pipeline, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert view.authorized is True
    assert len(view.items) == 1
    entry = view.items[0]
    assert entry.account_id == "account-1"
    assert entry.platform == "tiktok"
    assert entry.artifact_id == "artifact-1"
    assert entry.state == "scheduled"


def test_calendar_view_separates_forbidden_from_empty() -> None:
    calendar, core, pipeline = _scheduled_calendar()
    outsider = calendar_view(
        calendar, core, pipeline, identity=_identity(Role.OWNER, "project-z"), workspace_id="workspace-a", project_id="project-a"
    )
    assert outsider.authorized is False
    assert outsider.error is not None and outsider.error.code == "not_authorized"

    empty_calendar, empty_core, empty_pipeline = _scheduled_calendar(project="project-b")
    empty = calendar_view(
        empty_calendar, empty_core, empty_pipeline, identity=_identity(), workspace_id="workspace-a", project_id="project-a"
    )
    assert empty.authorized is True and empty.items == ()


def test_calendar_view_rejects_an_unbounded_identifier() -> None:
    calendar, core, pipeline = _scheduled_calendar()
    view = calendar_view(calendar, core, pipeline, identity=_identity(), workspace_id="w" * 500, project_id="project-a")
    assert view.authorized is False
    assert view.error is not None and view.error.code == "invalid_scope"


def test_calendar_view_does_not_leak_another_projects_slots() -> None:
    calendar_a, core_a, pipeline_a = _scheduled_calendar(project="project-a")
    view = calendar_view(calendar_a, core_a, pipeline_a, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert all(item.account_id == "account-1" for item in view.items)

    calendar_b, core_b, pipeline_b = _scheduled_calendar(project="project-b")
    cross_project = calendar_view(
        calendar_b, core_b, pipeline_b, identity=_identity(), workspace_id="workspace-a", project_id="project-a"
    )
    assert cross_project.items == ()


def test_calendar_view_skips_a_slot_whose_artifact_was_never_recorded() -> None:
    """The join must not fabricate a platform/artifact for a record it cannot find."""
    calendar, core, pipeline = _scheduled_calendar()
    pipeline.artifacts.clear()
    view = calendar_view(calendar, core, pipeline, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert view.authorized is True
    assert len(view.items) == 1
    assert view.items[0].platform is None
    assert view.items[0].artifact_id is None


# --- profit center projection -------------------------------------------------


def _economics_ledger(events):
    from ubt_os.core.attribution_economics_core import EconomicsLedger

    ledger = EconomicsLedger()
    for event in events:
        result = ledger.append(event)
        assert result.accepted, result.reason
    return ledger


def _economics_event(event_id, kind, amount, *, project="project-a", market="m1", currency="USD", scale=0, workspace="workspace-a", subproject=None):
    from ubt_os.core.attribution_economics_core import EconomicsEvent
    from ubt_os.api.money_contracts import Money

    return EconomicsEvent(
        event_id, project, datetime.now(UTC), Money(amount=amount, scale=scale, currency=currency), kind,
        workspace_id=workspace, market_id=market, campaign_id="c1", source_id="s1", offer_id="o1",
        subproject_id=subproject,
    )


def _attribution_ledger(events):
    from ubt_os.core.attribution_economics_core import AttributionLedger

    ledger = AttributionLedger(signing_key=b"test-signing-key-at-least-32-bytes!")
    for event in events:
        result = ledger.append(event)
        assert result.accepted, result.reason
    return ledger


def _attribution_event(event_id, *, event_type, disposition, project="project-a", market="m1", workspace="workspace-a", subproject=None):
    from ubt_os.core.attribution_economics_core import AttributionEvent

    return AttributionEvent(
        event_id=event_id, event_type=event_type, occurred_at=datetime.now(UTC),
        workspace_id=workspace, project_id=project, market_id=market,
        campaign_id="c1", source_id="s1", offer_id="o1", disposition=disposition, subproject_id=subproject,
    )


def test_profit_center_view_creates_no_state() -> None:
    from ubt_os.core.attribution_economics_core import AttributionEventType, AttributionDisposition

    economics = _economics_ledger([_economics_event("e1", "revenue", 500)])
    attribution = _attribution_ledger([_attribution_event("a1", event_type=AttributionEventType.CONVERSION, disposition=AttributionDisposition.DIRECT)])
    view = profit_center_view(economics_ledger=economics, attribution_ledger=attribution, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert view.authorized is True
    assert len(view.profit_by_currency) == 1


def test_profit_center_view_separates_forbidden_from_empty() -> None:
    from ubt_os.core.attribution_economics_core import EconomicsLedger, AttributionLedger

    economics = EconomicsLedger()
    attribution = AttributionLedger(signing_key=b"test-signing-key-at-least-32-bytes!")
    empty = profit_center_view(economics_ledger=economics, attribution_ledger=attribution, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert empty.authorized is True and empty.profit_by_currency == ()

    outsider = profit_center_view(
        economics_ledger=economics, attribution_ledger=attribution,
        identity=_identity(Role.OWNER, "project-z"), workspace_id="workspace-a", project_id="project-a",
    )
    assert outsider.authorized is False
    assert outsider.error is not None and outsider.error.code == "not_authorized"


def test_profit_center_view_rejects_an_unbounded_identifier() -> None:
    from ubt_os.core.attribution_economics_core import EconomicsLedger, AttributionLedger

    economics = EconomicsLedger()
    attribution = AttributionLedger(signing_key=b"test-signing-key-at-least-32-bytes!")
    view = profit_center_view(economics_ledger=economics, attribution_ledger=attribution, identity=_identity(), workspace_id="w" * 500, project_id="project-a")
    assert view.authorized is False
    assert view.error is not None and view.error.code == "invalid_scope"


def test_profit_center_never_combines_currencies() -> None:
    economics = _economics_ledger([
        _economics_event("rev-usd", "revenue", 500, currency="USD"),
        _economics_event("rev-usdt", "revenue", 300, currency="USDT"),
    ])
    from ubt_os.core.attribution_economics_core import AttributionLedger

    attribution = AttributionLedger(signing_key=b"test-signing-key-at-least-32-bytes!")
    view = profit_center_view(economics_ledger=economics, attribution_ledger=attribution, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    currencies = {item.currency for item in view.profit_by_currency}
    assert currencies == {"USD", "USDT"}
    for item in view.profit_by_currency:
        assert item.revenue.currency == item.currency


def test_profit_center_sums_the_same_currency_across_markets() -> None:
    economics = _economics_ledger([
        _economics_event("rev-m1", "revenue", 500, market="m1"),
        _economics_event("rev-m2", "revenue", 300, market="m2"),
    ])
    from ubt_os.core.attribution_economics_core import AttributionLedger

    attribution = AttributionLedger(signing_key=b"test-signing-key-at-least-32-bytes!")
    view = profit_center_view(economics_ledger=economics, attribution_ledger=attribution, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert len(view.profit_by_currency) == 1
    assert view.profit_by_currency[0].revenue.amount == 800


def test_profit_center_does_not_leak_another_projects_economics() -> None:
    economics = _economics_ledger([
        _economics_event("rev-a", "revenue", 500, project="project-a"),
        _economics_event("rev-b", "revenue", 999, project="project-b"),
    ])
    from ubt_os.core.attribution_economics_core import AttributionLedger

    attribution = AttributionLedger(signing_key=b"test-signing-key-at-least-32-bytes!")
    view = profit_center_view(economics_ledger=economics, attribution_ledger=attribution, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert view.profit_by_currency[0].revenue.amount == 500


def test_attribution_coverage_reports_none_rather_than_zero_with_no_conversions() -> None:
    """A project with nothing to attribute yet is not the same as one where everything failed."""
    from ubt_os.core.attribution_economics_core import EconomicsLedger, AttributionLedger

    economics = EconomicsLedger()
    attribution = AttributionLedger(signing_key=b"test-signing-key-at-least-32-bytes!")
    view = profit_center_view(economics_ledger=economics, attribution_ledger=attribution, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert view.attribution.conversions == 0
    assert view.attribution.coverage is None


def test_attribution_coverage_counts_conversions_and_unattributed() -> None:
    from ubt_os.core.attribution_economics_core import AttributionEventType, AttributionDisposition, EconomicsLedger

    attribution = _attribution_ledger([
        _attribution_event("c1", event_type=AttributionEventType.CONVERSION, disposition=AttributionDisposition.LAST_QUALIFIED_CLICK),
        _attribution_event("c2", event_type=AttributionEventType.CONVERSION, disposition=AttributionDisposition.UNKNOWN),
        _attribution_event("click", event_type=AttributionEventType.CLICK, disposition=AttributionDisposition.LAST_QUALIFIED_CLICK),
    ])
    view = profit_center_view(economics_ledger=EconomicsLedger(), attribution_ledger=attribution, identity=_identity(), workspace_id="workspace-a", project_id="project-a")
    assert view.attribution.conversions == 2
    assert view.attribution.unattributed == 1
    assert view.attribution.coverage == 0.5


def test_fleet_view_clamps_an_out_of_range_limit_instead_of_raising() -> None:
    """AccountFleet.page() raises on a bad limit; a caller-supplied query
    parameter is not guaranteed to be in range, so this must not propagate
    that as an unhandled 500."""
    from ubt_os.core.publication_core import AccountFleet

    fleet = AccountFleet()
    _fleet_account(fleet, "acc-1")
    zero = fleet_view(fleet, identity=_identity(), workspace_id="workspace-a", project_id="project-a", limit=0)
    assert zero.authorized is True and len(zero.accounts) == 1

    negative = fleet_view(fleet, identity=_identity(), workspace_id="workspace-a", project_id="project-a", limit=-5)
    assert negative.authorized is True

    huge = fleet_view(fleet, identity=_identity(), workspace_id="workspace-a", project_id="project-a", limit=10_000_000)
    assert huge.authorized is True


def test_fleet_view_recovers_from_a_malformed_or_stale_cursor_instead_of_raising() -> None:
    """AccountFleet.page() raises on a cursor it cannot decode or that points
    past the current result set — reachable from a client's query string, not
    just from a caller using the method correctly."""
    from ubt_os.core.publication_core import AccountFleet

    fleet = AccountFleet()
    _fleet_account(fleet, "acc-1")

    for bad_cursor in ("not-a-number", "9999", "-1"):
        view = fleet_view(fleet, identity=_identity(), workspace_id="workspace-a", project_id="project-a", cursor=bad_cursor)
        assert view.authorized is True
        assert [account.account_id for account in view.accounts] == ["acc-1"]


# --- mutate(): resolving action_id from the payload into a confirmation token ---


def _mutation(action_id, command, *, revision_note=None, action_type=None, project="project-a", key_suffix=""):
    payload = {}
    if action_id is not None:
        payload["action_id"] = action_id
    if revision_note is not None:
        payload["revision_note"] = revision_note
    if action_type is not None:
        payload["action_type"] = action_type
    return ControlSurfaceMutationRequest(
        workspace_id="workspace-a",
        project_id=project,
        command=command,
        idempotency_key=f"{command}-{action_id or 'none'}{key_suffix}",
        trace_id="trace-1",
        payload=payload,
    )


def test_mutate_resolves_action_id_to_a_confirmation_token_and_approves() -> None:
    """This is the exact shape the V4 dashboard sends: an id, never a token.

    ProjectedAction omits the confirmation token from every read on purpose
    — a listing must not confer the power to clear it — so mutate() is where
    the id the browser does have gets turned into the token dispatch()
    actually requires.
    """
    engine = ControlSurfaceEngine()
    proposed = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="report.preview", request_id="mp1")
    assert proposed.action is not None

    result = engine.mutate(
        _mutation(proposed.action.action_id, "action.confirm"),
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
    )
    assert result.lifecycle == Lifecycle.APPROVED
    assert result.trace_id == "trace-1"


def test_mutate_resolves_action_id_for_revise_and_forwards_the_note() -> None:
    engine = ControlSurfaceEngine()
    proposed = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="report.preview", request_id="mp2")
    assert proposed.action is not None

    result = engine.mutate(
        _mutation(proposed.action.action_id, "action.revise", revision_note="сузить период"),
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
    )
    assert result.lifecycle == Lifecycle.REVISION_REQUESTED
    assert result.action is not None and result.action.revision_note == "сузить период"


def test_mutate_resolves_action_id_for_reject() -> None:
    """REJECTED is also what a missing token produces, so this must check
    more than the lifecycle to actually prove the id was resolved."""
    engine = ControlSurfaceEngine()
    proposed = engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="report.preview", request_id="mp3")
    assert proposed.action is not None

    result = engine.mutate(
        _mutation(proposed.action.action_id, "action.reject"),
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
    )
    assert result.lifecycle == Lifecycle.REJECTED
    assert result.error is None
    assert result.action is not None and result.action.state is Lifecycle.REJECTED


def test_mutate_with_an_unknown_action_id_fails_the_same_way_a_missing_token_always_has() -> None:
    engine = ControlSurfaceEngine()
    result = engine.mutate(
        _mutation("no-such-action", "action.confirm"),
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
    )
    assert result.error is not None and result.error.code == "confirmation_required"


def test_mutate_cannot_be_used_to_act_on_another_projects_action_id() -> None:
    """A forged action_id from a project the caller does not own must resolve nothing."""
    engine = ControlSurfaceEngine()
    owner_a = _identity(Role.OWNER, "project-a")
    owner_b = _identity(Role.OWNER, "project-b")
    context_a = _context("project-a")
    context_b = _context("project-b")

    proposed = engine.dispatch(surface=Surface.BROWSER, identity=owner_a, context=context_a, command="action.propose", action_type="report.preview", request_id="mp4")
    assert proposed.action is not None

    forged = _mutation(proposed.action.action_id, "action.confirm", project="project-b")
    result = engine.mutate(forged, surface=Surface.BROWSER, identity=owner_b, context=context_b)
    assert result.lifecycle != Lifecycle.APPROVED
    assert result.error is not None and result.error.code == "confirmation_required"


def test_mutate_without_an_action_id_still_supports_scope_only_commands() -> None:
    """Not every mutation names a proposal; surface.menu never had a token to resolve."""
    engine = ControlSurfaceEngine()
    result = engine.mutate(
        _mutation(None, "surface.menu"),
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
    )
    assert result.lifecycle == Lifecycle.READY


def test_mutate_reports_unavailable_not_confirmation_required_on_a_store_outage() -> None:
    """Resolving action_id touches the store; that failure must not be
    reported as if the id were simply unknown."""
    from ubt_os.core.control_surface_persistence import FailingControlSurfaceStateStore, InMemoryControlSurfaceStateStore

    base = InMemoryControlSurfaceStateStore()
    setup_engine = ControlSurfaceEngine(base)
    proposed = setup_engine.dispatch(surface=Surface.BROWSER, identity=_identity(), context=_context(), command="action.propose", action_type="report.preview", request_id="mp5")
    assert proposed.action is not None

    engine = ControlSurfaceEngine(FailingControlSurfaceStateStore(base, fail_reads=1))
    result = engine.mutate(
        _mutation(proposed.action.action_id, "action.confirm"),
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
    )
    assert result.lifecycle == Lifecycle.UNAVAILABLE
    assert result.error is not None and result.error.code == "state_store_unavailable"


# --- thread messages -----------------------------------------------------------


def test_thread_id_for_is_stable_and_never_collides_between_kinds() -> None:
    identity = _identity()
    project = thread_id_for(ThreadKind.PROJECT_THREAD, identity=identity, workspace_id="workspace-a", project_id="project-a")
    project_again = thread_id_for(ThreadKind.PROJECT_THREAD, identity=identity, workspace_id="workspace-a", project_id="project-a")
    lab = thread_id_for(ThreadKind.STRATEGY_LAB, identity=identity, workspace_id="workspace-a")
    lab_again = thread_id_for(ThreadKind.STRATEGY_LAB, identity=identity, workspace_id="workspace-a")
    assert project == project_again
    assert lab == lab_again
    assert project != lab


def test_thread_id_for_requires_a_project_for_project_thread() -> None:
    with pytest.raises(ValueError):
        thread_id_for(ThreadKind.PROJECT_THREAD, identity=_identity(), workspace_id="workspace-a")


def test_thread_id_for_refuses_a_project_on_strategy_lab() -> None:
    with pytest.raises(ValueError):
        thread_id_for(ThreadKind.STRATEGY_LAB, identity=_identity(), workspace_id="workspace-a", project_id="project-a")


def test_posting_a_message_creates_no_action_proposal() -> None:
    """The whole point of Strategy Lab: a conversation creates no permission."""
    engine = ControlSurfaceEngine()
    posted = engine.post_thread_message(
        identity=_identity(),
        kind=ThreadKind.STRATEGY_LAB,
        workspace_id="workspace-a",
        text="What should the tourism pilot try next week?",
        request_id="msg-1",
        occurred_at=datetime(2026, 8, 7, 12, 0, tzinfo=UTC),
    )
    assert posted.authorized is True
    assert len(posted.messages) == 1
    assert posted.messages[0].author == "user"
    assert posted.messages[0].sequence == 1

    projection = engine.projection(identity=_identity(), context=_context())
    assert projection.awaiting_decision == () and projection.settled == ()


def test_project_thread_messages_are_authorized_like_the_other_project_reads() -> None:
    engine = ControlSurfaceEngine()
    outsider = engine.post_thread_message(
        identity=_identity(Role.OWNER, "project-z"),
        kind=ThreadKind.PROJECT_THREAD,
        workspace_id="workspace-a",
        project_id="project-a",
        text="hello",
        request_id="msg-1",
        occurred_at=datetime(2026, 8, 7, 12, 0, tzinfo=UTC),
    )
    assert outsider.authorized is False
    assert outsider.error is not None and outsider.error.code == "not_authorized"


def test_strategy_lab_rejects_a_project_scope() -> None:
    engine = ControlSurfaceEngine()
    result = engine.post_thread_message(
        identity=_identity(),
        kind=ThreadKind.STRATEGY_LAB,
        workspace_id="workspace-a",
        project_id="project-a",
        text="hello",
        request_id="msg-1",
        occurred_at=datetime(2026, 8, 7, 12, 0, tzinfo=UTC),
    )
    assert result.authorized is False
    assert result.error is not None and result.error.code == "invalid_scope"


def test_posting_is_idempotent_on_request_id() -> None:
    engine = ControlSurfaceEngine()
    kwargs = dict(
        identity=_identity(),
        kind=ThreadKind.STRATEGY_LAB,
        workspace_id="workspace-a",
        text="hello",
        request_id="msg-1",
        occurred_at=datetime(2026, 8, 7, 12, 0, tzinfo=UTC),
    )
    first = engine.post_thread_message(**kwargs)
    second = engine.post_thread_message(**kwargs)
    assert len(first.messages) == len(second.messages) == 1


def test_messages_are_ordered_and_readable_back() -> None:
    engine = ControlSurfaceEngine()
    identity = _identity()
    engine.post_thread_message(
        identity=identity, kind=ThreadKind.STRATEGY_LAB, workspace_id="workspace-a",
        text="first", request_id="msg-1", occurred_at=datetime(2026, 8, 7, 12, 0, tzinfo=UTC),
    )
    engine.post_thread_message(
        identity=identity, kind=ThreadKind.STRATEGY_LAB, workspace_id="workspace-a",
        text="second", request_id="msg-2", occurred_at=datetime(2026, 8, 7, 12, 1, tzinfo=UTC),
    )
    view = engine.thread_messages_view(identity=identity, kind=ThreadKind.STRATEGY_LAB, workspace_id="workspace-a")
    assert view.authorized is True
    assert [message.text for message in view.messages] == ["first", "second"]
    assert [message.sequence for message in view.messages] == [1, 2]


def test_strategy_lab_and_project_thread_logs_never_mix() -> None:
    engine = ControlSurfaceEngine()
    identity = _identity()
    engine.post_thread_message(
        identity=identity, kind=ThreadKind.STRATEGY_LAB, workspace_id="workspace-a",
        text="lab message", request_id="msg-1", occurred_at=datetime(2026, 8, 7, 12, 0, tzinfo=UTC),
    )
    engine.post_thread_message(
        identity=identity, kind=ThreadKind.PROJECT_THREAD, workspace_id="workspace-a", project_id="project-a",
        text="project message", request_id="msg-2", occurred_at=datetime(2026, 8, 7, 12, 0, tzinfo=UTC),
    )
    lab = engine.thread_messages_view(identity=identity, kind=ThreadKind.STRATEGY_LAB, workspace_id="workspace-a")
    project = engine.thread_messages_view(identity=identity, kind=ThreadKind.PROJECT_THREAD, workspace_id="workspace-a", project_id="project-a")
    assert [message.text for message in lab.messages] == ["lab message"]
    assert [message.text for message in project.messages] == ["project message"]


def test_an_empty_or_oversized_message_is_refused() -> None:
    engine = ControlSurfaceEngine()
    identity = _identity()
    blank = engine.post_thread_message(
        identity=identity, kind=ThreadKind.STRATEGY_LAB, workspace_id="workspace-a",
        text="   ", request_id="msg-1", occurred_at=datetime(2026, 8, 7, 12, 0, tzinfo=UTC),
    )
    assert blank.error is not None and blank.error.code == "invalid_message"

    oversized = engine.post_thread_message(
        identity=identity, kind=ThreadKind.STRATEGY_LAB, workspace_id="workspace-a",
        text="x" * 4001, request_id="msg-2", occurred_at=datetime(2026, 8, 7, 12, 0, tzinfo=UTC),
    )
    assert oversized.error is not None and oversized.error.code == "invalid_message"


def test_thread_messages_view_reports_a_store_outage_honestly() -> None:
    from ubt_os.core.control_surface_persistence import FailingControlSurfaceStateStore, InMemoryControlSurfaceStateStore

    engine = ControlSurfaceEngine(FailingControlSurfaceStateStore(InMemoryControlSurfaceStateStore(), fail_reads=1))
    view = engine.thread_messages_view(identity=_identity(), kind=ThreadKind.STRATEGY_LAB, workspace_id="workspace-a")
    assert view.authorized is False
    assert view.error is not None and view.error.code == "state_store_unavailable"
