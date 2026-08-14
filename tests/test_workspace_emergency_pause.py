"""Workspace-wide emergency pause.

Before this, approving `orchestrator.pause` produced an APPROVED proposal and
changed nothing: the pause was decorative. These tests pin the behaviour that
makes it real — and the boundary that keeps it usable, because a pause must
stop the system from *doing*, not from being *looked at*.
"""
from __future__ import annotations

import pytest

from ubt_os.core.control_surface_persistence import (
    InMemoryControlSurfaceStateStore,
    JsonDocumentControlSurfaceStateStore,
    Partition,
)
from ubt_os.core.control_surfaces_core import (
    ControlSurfaceEngine,
    Identity,
    Lifecycle,
    Role,
    Surface,
    WorkspaceContext,
)
from ubt_os.core.reporting_core import ReportPeriod

STORE_FACTORIES = (InMemoryControlSurfaceStateStore, JsonDocumentControlSurfaceStateStore)


def _context(project: str = "project-a", workspace: str = "workspace-a") -> WorkspaceContext:
    return WorkspaceContext(workspace, project, "subproject-a", 1)


def _identity(role: Role = Role.OWNER, user: str = "user-1", *projects: str) -> Identity:
    return Identity.server_principal(user, role, frozenset(projects or {"project-a"}))


def _pause(engine: ControlSurfaceEngine, *, identity=None, context=None, prefix="p") -> None:
    identity = identity or _identity()
    context = context or _context()
    proposed = engine.dispatch(
        surface=Surface.BROWSER, identity=identity, context=context,
        command="control.pause", request_id=f"{prefix}-propose",
    )
    assert proposed.action is not None
    engine.dispatch(
        surface=Surface.BROWSER, identity=identity, context=context,
        command="action.confirm", confirmation_token=proposed.action.confirmation_token,
        request_id=f"{prefix}-confirm",
    )


# --- the pause actually takes effect ----------------------------------------


def test_a_workspace_is_not_paused_until_a_pause_is_approved() -> None:
    engine = ControlSurfaceEngine()
    assert engine.is_paused("workspace-a") is False
    proposed = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="control.pause", request_id="only-proposed",
    )
    assert proposed.lifecycle == Lifecycle.PROPOSED
    # a proposal is not a decision
    assert engine.is_paused("workspace-a") is False


def test_approving_a_pause_puts_the_workspace_into_emergency_pause() -> None:
    engine = ControlSurfaceEngine()
    _pause(engine)
    assert engine.is_paused("workspace-a") is True


def test_approving_a_stop_also_pauses() -> None:
    engine = ControlSurfaceEngine()
    proposed = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="control.stop", request_id="s1",
    )
    assert proposed.action is not None
    engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="action.confirm", confirmation_token=proposed.action.confirmation_token, request_id="s2",
    )
    assert engine.is_paused("workspace-a") is True


# --- while paused, nothing may be proposed or approved ----------------------


@pytest.mark.parametrize("action_type", ["publication.publish", "policy.activate", "project.create", "report.preview"])
def test_no_other_action_may_be_proposed_while_paused(action_type: str) -> None:
    engine = ControlSurfaceEngine()
    _pause(engine)
    blocked = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="action.propose", action_type=action_type, request_id="blocked-1",
    )
    assert blocked.lifecycle == Lifecycle.REJECTED
    assert blocked.error is not None and blocked.error.code == "workspace_paused"


def test_an_approval_prepared_before_the_pause_cannot_be_confirmed_after_it() -> None:
    """The dangerous case: a proposal already in flight when the pause lands."""
    engine = ControlSurfaceEngine()
    proposed = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="action.propose", action_type="publication.publish", request_id="pre-1",
    )
    assert proposed.action is not None
    _pause(engine)
    blocked = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="action.confirm", confirmation_token=proposed.action.confirmation_token, request_id="pre-2",
    )
    assert blocked.error is not None and blocked.error.code == "workspace_paused"


def test_the_pause_holds_for_every_operator_not_only_the_one_who_set_it() -> None:
    engine = ControlSurfaceEngine()
    _pause(engine, identity=_identity(Role.OWNER, "user-1"))
    other = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(Role.ADMIN, "user-2"), context=_context(),
        command="action.propose", action_type="publication.publish", request_id="other-1",
    )
    assert other.error is not None and other.error.code == "workspace_paused"


def test_another_workspace_is_unaffected() -> None:
    engine = ControlSurfaceEngine()
    _pause(engine)
    elsewhere = _context(workspace="workspace-b")
    allowed = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=elsewhere,
        command="action.propose", action_type="publication.publish", request_id="ws-b-1",
    )
    assert allowed.lifecycle == Lifecycle.PROPOSED
    assert engine.is_paused("workspace-b") is False


# --- a pause stops doing, not seeing ----------------------------------------


def test_reports_remain_readable_while_paused() -> None:
    """Someone has to be able to find out why the system stopped."""
    engine = ControlSurfaceEngine()
    _pause(engine)
    report = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="report.request", report_period=ReportPeriod.ON_DEMAND, request_id="r1",
    )
    assert report.lifecycle in {Lifecycle.READY, Lifecycle.UNAVAILABLE}
    assert report.report is not None


def test_the_menu_remains_reachable_while_paused() -> None:
    engine = ControlSurfaceEngine()
    _pause(engine)
    menu = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="surface.menu", request_id="m1",
    )
    assert menu.lifecycle == Lifecycle.READY
    assert "pause" in menu.controls


# --- resuming ---------------------------------------------------------------


def test_resume_may_be_proposed_and_approved_while_paused() -> None:
    engine = ControlSurfaceEngine()
    _pause(engine)
    proposed = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="action.propose", action_type="orchestrator.resume", request_id="res-1",
    )
    assert proposed.lifecycle == Lifecycle.PROPOSED and proposed.action is not None
    approved = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="action.confirm", confirmation_token=proposed.action.confirmation_token, request_id="res-2",
    )
    assert approved.lifecycle == Lifecycle.APPROVED
    assert engine.is_paused("workspace-a") is False


def test_work_flows_again_after_a_resume() -> None:
    engine = ControlSurfaceEngine()
    _pause(engine)
    proposed = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="action.propose", action_type="orchestrator.resume", request_id="res-1",
    )
    assert proposed.action is not None
    engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="action.confirm", confirmation_token=proposed.action.confirmation_token, request_id="res-2",
    )
    allowed = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="action.propose", action_type="publication.publish", request_id="after-1",
    )
    assert allowed.lifecycle == Lifecycle.PROPOSED


def test_only_an_owner_may_approve_a_resume() -> None:
    engine = ControlSurfaceEngine()
    _pause(engine)
    proposed = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(Role.ADMIN, "user-2"), context=_context(),
        command="action.propose", action_type="orchestrator.resume", request_id="res-1",
    )
    assert proposed.action is not None
    denied = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(Role.ADMIN, "user-2"), context=_context(),
        command="action.confirm", confirmation_token=proposed.action.confirmation_token, request_id="res-2",
    )
    assert denied.error is not None and denied.error.code == "approval_forbidden"
    assert engine.is_paused("workspace-a") is True


# --- the pause is server-owned state ----------------------------------------


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_the_pause_survives_an_engine_restart(factory) -> None:
    store = factory()
    _pause(ControlSurfaceEngine(store))
    assert ControlSurfaceEngine(store).is_paused("workspace-a") is True


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_the_pause_is_recorded_with_who_set_it(factory) -> None:
    store = factory()
    _pause(ControlSurfaceEngine(store), identity=_identity(Role.OWNER, "user-9"))
    document = store.read(Partition.WORKSPACE_PAUSE, '["workspace-a"]')
    assert document is not None
    assert document["paused"] is True
    assert document["actor"] == "user-9"
    assert document["action"] == "orchestrator.pause"
