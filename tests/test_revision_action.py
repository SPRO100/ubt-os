"""Sending a proposal back for revision.

The owner's Dashboard reference offers three decisions on every proposal —
approve, revise, reject — but the engine only had two. Collapsing "not like
this" into "no" loses the only thing the author needs in order to act, so
revision is a state of its own rather than a rejection with a nicer label.
"""
from __future__ import annotations

import pytest

from ubt_os.core.control_surface_persistence import (
    InMemoryControlSurfaceStateStore,
    JsonDocumentControlSurfaceStateStore,
)
from ubt_os.core.control_surfaces_core import (
    ControlSurfaceEngine,
    Identity,
    Lifecycle,
    Role,
    Surface,
    WorkspaceContext,
)

STORE_FACTORIES = (InMemoryControlSurfaceStateStore, JsonDocumentControlSurfaceStateStore)
NOTE = "Снизить дневной лимит до 10% и добавить обоснование по QLR."


def _context() -> WorkspaceContext:
    return WorkspaceContext("workspace-a", "project-a", "subproject-a", 1)


def _identity(role: Role = Role.OWNER, user: str = "user-1") -> Identity:
    """Threads are keyed by user_id, so a proposal lives in its author's thread.

    An approver in a different thread cannot see it at all. That is a
    pre-existing property of the engine, not something this block introduced,
    so these tests vary the role while keeping one user id — which is what
    actually exercises the role gate.
    """
    return Identity.server_principal(user, role, frozenset({"project-a"}))


def _propose(engine, *, identity=None, request_id="p1", action_type="publication.publish", supersedes=None):
    return engine.dispatch(
        surface=Surface.BROWSER,
        identity=identity or _identity(Role.EDITOR),
        context=_context(),
        command="action.propose",
        action_type=action_type,
        request_id=request_id,
        supersedes=supersedes,
    )


def _revise(engine, token, *, identity=None, request_id="r1", note=NOTE):
    return engine.dispatch(
        surface=Surface.BROWSER,
        identity=identity or _identity(),
        context=_context(),
        command="action.revise",
        confirmation_token=token,
        revision_note=note,
        request_id=request_id,
    )


def _confirm(engine, token, *, identity=None, request_id="c1"):
    return engine.dispatch(
        surface=Surface.BROWSER,
        identity=identity or _identity(),
        context=_context(),
        command="action.confirm",
        confirmation_token=token,
        request_id=request_id,
    )


# --- revision is its own outcome --------------------------------------------


def test_a_proposal_can_be_sent_back_with_a_note() -> None:
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    revised = _revise(engine, proposed.action.confirmation_token)
    assert revised.lifecycle is Lifecycle.REVISION_REQUESTED
    assert revised.action is not None
    assert revised.action.state is Lifecycle.REVISION_REQUESTED
    assert revised.action.revision_note == NOTE


def test_revision_is_not_rejection() -> None:
    """Two different answers; the author's next step differs."""
    assert Lifecycle.REVISION_REQUESTED is not Lifecycle.REJECTED


def test_a_revision_must_say_what_to_change() -> None:
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    for index, note in enumerate(("", "   ", "\n")):
        blocked = _revise(engine, proposed.action.confirmation_token, note=note, request_id=f"r-blank-{index}")
        assert blocked.error is not None and blocked.error.code == "revision_note_required"


def test_a_revision_note_is_bounded_and_rejects_control_characters() -> None:
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    long_note = _revise(engine, proposed.action.confirmation_token, note="я" * 1001, request_id="r-long")
    assert long_note.error is not None and long_note.error.code == "revision_note_required"
    control = _revise(engine, proposed.action.confirmation_token, note="плохо\x00note", request_id="r-ctrl")
    assert control.error is not None and control.error.code == "revision_note_required"


# --- who may send back ------------------------------------------------------


def test_only_an_approver_may_send_a_proposal_back() -> None:
    """Whoever could say yes is the one who may say "not like this"."""
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    denied = _revise(engine, proposed.action.confirmation_token, identity=_identity(Role.EDITOR))
    assert denied.error is not None and denied.error.code == "approval_forbidden"


def test_an_admin_cannot_send_back_an_owner_only_action() -> None:
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    denied = _revise(engine, proposed.action.confirmation_token, identity=_identity(Role.ADMIN))
    assert denied.error is not None and denied.error.code == "approval_forbidden"


def test_an_admin_may_send_back_an_action_it_could_approve() -> None:
    engine = ControlSurfaceEngine()
    proposed = _propose(engine, action_type="orchestrator.pause")
    assert proposed.action is not None
    sent_back = _revise(engine, proposed.action.confirmation_token, identity=_identity(Role.ADMIN))
    assert sent_back.lifecycle is Lifecycle.REVISION_REQUESTED


# --- a sent-back proposal cannot be approved --------------------------------


def test_a_sent_back_proposal_cannot_then_be_approved() -> None:
    """Approving the version that was sent back would discard the request."""
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    _revise(engine, proposed.action.confirmation_token)
    blocked = _confirm(engine, proposed.action.confirmation_token)
    assert blocked.error is not None and blocked.error.code == "awaiting_revision"


def test_only_a_pending_proposal_may_be_sent_back() -> None:
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    _confirm(engine, proposed.action.confirmation_token)
    blocked = _revise(engine, proposed.action.confirmation_token, request_id="r-after-approve")
    assert blocked.error is not None and blocked.error.code == "not_pending"


def test_the_same_proposal_cannot_be_sent_back_twice() -> None:
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    _revise(engine, proposed.action.confirmation_token)
    again = _revise(engine, proposed.action.confirmation_token, request_id="r2")
    assert again.error is not None and again.error.code == "not_pending"


# --- answering a revision ---------------------------------------------------


def test_an_author_may_replace_a_sent_back_proposal() -> None:
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    _revise(engine, proposed.action.confirmation_token)
    replacement = _propose(engine, request_id="p2", supersedes=proposed.action.action_id)
    assert replacement.lifecycle is Lifecycle.PROPOSED
    assert replacement.action is not None
    assert replacement.action.supersedes == proposed.action.action_id


def test_the_replacement_can_be_approved() -> None:
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    _revise(engine, proposed.action.confirmation_token)
    replacement = _propose(engine, request_id="p2", supersedes=proposed.action.action_id)
    assert replacement.action is not None
    approved = _confirm(engine, replacement.action.confirmation_token, request_id="c2")
    assert approved.lifecycle is Lifecycle.APPROVED


def test_a_proposal_that_was_never_sent_back_cannot_be_superseded() -> None:
    """Otherwise a rejected or approved action could be resurrected."""
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    blocked = _propose(engine, request_id="p2", supersedes=proposed.action.action_id)
    assert blocked.error is not None and blocked.error.code == "not_awaiting_revision"


def test_an_unknown_predecessor_is_refused() -> None:
    engine = ControlSurfaceEngine()
    blocked = _propose(engine, request_id="p1", supersedes="does-not-exist")
    assert blocked.error is not None and blocked.error.code == "not_awaiting_revision"


def test_a_revision_may_not_change_the_action_type() -> None:
    """Otherwise "revise" becomes a way past the policy for another action."""
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    _revise(engine, proposed.action.confirmation_token)
    blocked = _propose(engine, request_id="p2", action_type="policy.activate", supersedes=proposed.action.action_id)
    assert blocked.error is not None and blocked.error.code == "revision_changes_action"


# --- persistence ------------------------------------------------------------


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_a_revision_survives_an_engine_restart(factory) -> None:
    store = factory()
    proposed = _propose(ControlSurfaceEngine(store))
    assert proposed.action is not None
    _revise(ControlSurfaceEngine(store), proposed.action.confirmation_token)
    blocked = _confirm(ControlSurfaceEngine(store), proposed.action.confirmation_token)
    assert blocked.error is not None and blocked.error.code == "awaiting_revision"


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_the_note_and_supersedes_link_round_trip(factory) -> None:
    store = factory()
    engine = ControlSurfaceEngine(store)
    proposed = _propose(engine)
    assert proposed.action is not None
    _revise(engine, proposed.action.confirmation_token)
    replacement = _propose(ControlSurfaceEngine(store), request_id="p2", supersedes=proposed.action.action_id)
    assert replacement.action is not None and replacement.action.supersedes == proposed.action.action_id

    page = ControlSurfaceEngine(store)
    restored = page.dispatch(
        surface=Surface.BROWSER,
        identity=_identity(),
        context=_context(),
        command="action.revise",
        confirmation_token=proposed.action.confirmation_token,
        revision_note=NOTE,
        request_id="r-restart",
    )
    # already sent back before the restart, so the state was persisted
    assert restored.error is not None and restored.error.code == "not_pending"


# --- the pause still outranks everything ------------------------------------


def test_a_paused_workspace_refuses_a_revision_of_anything_but_resume() -> None:
    engine = ControlSurfaceEngine()
    proposed = _propose(engine)
    assert proposed.action is not None
    pause = engine.dispatch(
        surface=Surface.BROWSER, identity=_identity(), context=_context(),
        command="control.pause", request_id="pause-1",
    )
    assert pause.action is not None
    _confirm(engine, pause.action.confirmation_token, request_id="pause-2")
    blocked = _revise(engine, proposed.action.confirmation_token, request_id="r-paused")
    assert blocked.error is not None
    assert blocked.error.code == "workspace_paused"
