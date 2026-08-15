"""`ProductionControlSurfaceResolver` -- real role/scope, real engine.

These prove the missing runtime adapter: the router
(`test_control_surface_projection_api.py`) already proves the HTTP layer is
correct against *a* resolver; these prove *this* resolver's role/scope
resolution is real (derived from `domain_store`, never guessed or fixed)
and its engine-view-to-contract mapping matches the router tests' own
expectations exactly.
"""
from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest

from ubt_os.api.control_surface_contracts import (
    ControlSurfaceMutationRequest,
    ControlSurfaceThreadMessageRequest,
)
from ubt_os.api.errors import ApiProblem
from ubt_os.core.control_surface_persistence import InMemoryControlSurfaceStateStore
from ubt_os.core.control_surfaces_core import ControlSurfaceEngine
from ubt_os.services.control_surface_resolver import ProductionControlSurfaceResolver

WORKSPACE = str(uuid4())
PROJECT = str(uuid4())
OTHER_PROJECT = str(uuid4())


class _AuthUser:
    def __init__(self, user_id: str = "user-1") -> None:
        self.id = user_id


class _FakeDomainStore:
    """Mirrors `DomainStore`'s two methods this resolver calls -- real ApiProblem
    codes (403/404), not a shortcut vocabulary invented for the test.
    """

    def __init__(self, *, role: str | None = "owner", known_projects: frozenset[str] = frozenset({PROJECT})) -> None:
        self.role = role
        self.known_projects = known_projects
        self.role_calls: list[dict[str, Any]] = []
        self.scope_calls: list[dict[str, Any]] = []

    async def require_workspace_role(self, **kwargs: Any) -> str:
        self.role_calls.append(kwargs)
        if self.role is None:
            raise ApiProblem(403, "workspace_access_denied", "Workspace access is not allowed")
        return self.role

    async def require_project_scope(self, **kwargs: Any) -> None:
        self.scope_calls.append(kwargs)
        if str(kwargs["project_id"]) not in self.known_projects:
            raise ApiProblem(404, "project_scope_not_found", "Project is not in the requested workspace")


def _resolver(**domain_kwargs: Any) -> tuple[ProductionControlSurfaceResolver, _FakeDomainStore]:
    domain = _FakeDomainStore(**domain_kwargs)
    engine = ControlSurfaceEngine(store=InMemoryControlSurfaceStateStore())
    return ProductionControlSurfaceResolver(engine, domain), domain


async def test_project_resolves_real_role_and_scope_before_reading_the_engine() -> None:
    resolver, domain = _resolver()
    response = await resolver.project(workspace_id=WORKSPACE, project_id=PROJECT, auth_user=_AuthUser(), trace_id="t1")

    assert response.authorized is True
    assert response.awaiting_decision == ()
    assert domain.role_calls[0]["workspace_id"] == UUID(WORKSPACE)
    assert domain.scope_calls[0]["project_id"] == UUID(PROJECT)


async def test_project_outside_the_workspace_is_refused_by_the_real_scope_check() -> None:
    resolver, _ = _resolver()
    response = await resolver.project(workspace_id=WORKSPACE, project_id=OTHER_PROJECT, auth_user=_AuthUser(), trace_id="t1")

    assert response.authorized is False
    assert response.error_code == "project_scope_not_found"


async def test_a_caller_with_no_active_membership_is_refused_not_guessed() -> None:
    resolver, _ = _resolver(role=None)
    response = await resolver.project(workspace_id=WORKSPACE, project_id=PROJECT, auth_user=_AuthUser(), trace_id="t1")

    assert response.authorized is False
    assert response.error_code == "not_authorized"


async def test_project_reflects_the_callers_real_role_in_permissions() -> None:
    viewer_resolver, _ = _resolver(role="viewer")
    viewer = await viewer_resolver.project(workspace_id=WORKSPACE, project_id=PROJECT, auth_user=_AuthUser(), trace_id="t1")
    viewer_caps = {entry.capability: entry for entry in viewer.permissions}
    assert viewer_caps["publication.publish"].available is False

    owner_resolver, _ = _resolver(role="owner")
    owner = await owner_resolver.project(workspace_id=WORKSPACE, project_id=PROJECT, auth_user=_AuthUser(), trace_id="t1")
    owner_caps = {entry.capability: entry for entry in owner.permissions}
    assert owner_caps["publication.publish"].available is True


async def test_reports_uses_the_same_real_scope_check() -> None:
    resolver, _ = _resolver()
    response = await resolver.reports(workspace_id=WORKSPACE, project_id=PROJECT, auth_user=_AuthUser(), trace_id="t1")
    assert response.authorized is True
    assert response.items == ()

    refused = await resolver.reports(workspace_id=WORKSPACE, project_id=OTHER_PROJECT, auth_user=_AuthUser(), trace_id="t1")
    assert refused.authorized is False
    assert refused.error_code == "project_scope_not_found"


async def test_strategy_lab_thread_does_not_require_project_scope() -> None:
    """Strategy Lab is workspace-scoped, not project-scoped -- the real
    scope check must not run (and must not gate) a strategy_lab read.
    """
    resolver, domain = _resolver()
    response = await resolver.thread(workspace_id=WORKSPACE, kind="strategy_lab", project_id=None, auth_user=_AuthUser(), trace_id="t1")

    assert response.authorized is True
    assert domain.scope_calls == []


async def test_project_thread_requires_the_real_project_scope() -> None:
    resolver, domain = _resolver()
    response = await resolver.thread(
        workspace_id=WORKSPACE, kind="project_thread", project_id=PROJECT, auth_user=_AuthUser(), trace_id="t1"
    )
    assert response.authorized is True
    assert len(domain.scope_calls) == 1

    refused = await resolver.thread(
        workspace_id=WORKSPACE, kind="project_thread", project_id=OTHER_PROJECT, auth_user=_AuthUser(), trace_id="t1"
    )
    assert refused.authorized is False
    assert refused.error_code == "project_scope_not_found"


async def test_posting_a_message_and_reading_it_back_through_the_real_resolver() -> None:
    resolver, _ = _resolver()
    posted = await resolver.post_thread_message(
        body=ControlSurfaceThreadMessageRequest(
            workspace_id=WORKSPACE, kind="strategy_lab", text="What should we try next?", idempotency_key="msg-request-1", trace_id="t1"
        ),
        auth_user=_AuthUser(),
        trace_id="t1",
    )
    assert posted.authorized is True
    assert len(posted.messages) == 1
    assert posted.messages[0].text == "What should we try next?"

    read_back = await resolver.thread(workspace_id=WORKSPACE, kind="strategy_lab", project_id=None, auth_user=_AuthUser(), trace_id="t2")
    assert len(read_back.messages) == 1


async def test_mutate_approves_a_proposal_through_the_real_engine() -> None:
    resolver, domain = _resolver()
    engine = resolver._engine  # noqa: SLF001 -- verifying the real engine state, not re-implementing it
    from ubt_os.core.control_surfaces_core import Identity, Role, Surface, WorkspaceContext

    proposed = engine.dispatch(
        surface=Surface.BROWSER,
        identity=Identity.server_principal("user-1", Role.OWNER, frozenset({PROJECT})),
        context=WorkspaceContext(WORKSPACE, PROJECT, None, 1),
        command="action.propose",
        action_type="report.preview",
        request_id="propose-1",
    )
    assert proposed.action is not None

    response = await resolver.mutate(
        body=ControlSurfaceMutationRequest(
            workspace_id=WORKSPACE, project_id=PROJECT, command="action.confirm",
            idempotency_key="approve-key-1", trace_id="t1", payload={"action_id": proposed.action.action_id},
        ),
        auth_user=_AuthUser(),
        trace_id="t1",
    )

    assert response.state == "approved"
    assert response.error_code is None
    assert len(domain.role_calls) == 1
    assert domain.role_calls[0]["write"] is False  # a decision is authorized by role, not by this flag


async def test_mutate_outside_the_workspace_is_rejected_by_the_real_scope_check() -> None:
    resolver, _ = _resolver()
    response = await resolver.mutate(
        body=ControlSurfaceMutationRequest(
            workspace_id=WORKSPACE, project_id=OTHER_PROJECT, command="action.propose",
            idempotency_key="propose-key-1", trace_id="t1", payload={},
        ),
        auth_user=_AuthUser(),
        trace_id="t1",
    )
    assert response.state == "rejected"
    assert response.error_code == "project_scope_not_found"


async def test_a_genuine_backend_error_propagates_rather_than_reading_as_forbidden() -> None:
    """A 503 from `require_workspace_role` (an unrecognized role value) is a
    real service outage, not an access decision -- it must not be silently
    downgraded into `authorized=False`, or an operator reads "you may not"
    when the honest claim is "the check itself failed."
    """
    resolver, domain = _resolver()

    async def broken_role(**kwargs: Any) -> str:
        raise ApiProblem(503, "domain_identity_unavailable", "Workspace authorization is unavailable")

    domain.require_workspace_role = broken_role  # type: ignore[method-assign]

    with pytest.raises(ApiProblem) as excinfo:
        await resolver.project(workspace_id=WORKSPACE, project_id=PROJECT, auth_user=_AuthUser(), trace_id="t1")
    assert excinfo.value.status_code == 503
