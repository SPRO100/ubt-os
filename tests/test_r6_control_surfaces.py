from __future__ import annotations

from datetime import UTC, datetime

from ubt_os.api.money_contracts import Money
from ubt_os.api.control_surface_contracts import ControlSurfaceMutationRequest, CursorPage
from pydantic import ValidationError
from ubt_os.core.control_surfaces_core import (
    ControlSurfaceEngine,
    Identity,
    Lifecycle,
    Role,
    Surface,
    WorkspaceContext,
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
