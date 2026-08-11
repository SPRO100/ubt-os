"""Targeted API contract tests for project-scoped decision-only actions."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.services.supabase_auth import AuthenticatedUser

ORIGIN = "https://app.example.com"
USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
WORKSPACE_ID = UUID("11111111-1111-4111-8111-111111111111")
PROJECT_ID = UUID("22222222-2222-4222-8222-222222222222")
OTHER_PROJECT_ID = UUID("33333333-3333-4333-8333-333333333333")
ACTION_ID = UUID("44444444-4444-4444-8444-444444444444")


class Auth:
    async def get_user(self, _token: str) -> AuthenticatedUser:
        return AuthenticatedUser(id=USER_ID, email="owner@example.com")


class Audit:
    async def record(self, _event: Any) -> None:
        return None


class Domain:
    def __init__(self, role: str = "owner") -> None:
        self.role = role

    async def require_workspace_role(self, **kwargs: Any) -> str:
        if kwargs["write"] and self.role == "viewer":
            raise ApiProblem(403, "workspace_write_denied", "Write denied")
        return self.role


class Idempotency:
    def __init__(self) -> None:
        self.responses: dict[str, tuple[str, dict[str, Any]]] = {}

    async def execute(
        self,
        *,
        route: str,
        key: str,
        payload: dict[str, Any],
        operation: Callable[[], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        fingerprint = repr(sorted(payload.items()))
        cache_key = f"{route}:{key}"
        if cache_key in self.responses:
            old_fingerprint, response = self.responses[cache_key]
            if old_fingerprint != fingerprint:
                raise ApiProblem(409, "idempotency_conflict", "Key reused")
            return {**response, "replayed": True}
        response = await operation()
        self.responses[cache_key] = (fingerprint, response)
        return response


class Control:
    def __init__(self, *, status: str = "needs_approval") -> None:
        self.status = status
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.approvals = 0
        self.audit_events = 0
        self.jobs = 0
        self._decisions: dict[UUID, dict[str, Any]] = {}

    async def get_action(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("get_action", kwargs))
        if kwargs.get("project_id") != PROJECT_ID:
            raise ApiProblem(404, "action_not_found", "Action was not found")
        return {
            "id": str(ACTION_ID),
            "workspace_id": str(WORKSPACE_ID),
            "project_id": str(PROJECT_ID),
            "action_type": "runbook.checklist",
            "risk_score": 20,
            "autonomy_level": "L1_APPROVED_RUNBOOK",
            "status": self.status,
        }

    async def decide_project_scoped_action(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("decide_project_scoped_action", kwargs))
        decision_id = kwargs["decision_id"]
        if decision_id in self._decisions:
            return {**self._decisions[decision_id], "replayed": True}
        if self.status != "needs_approval":
            raise ApiProblem(
                409,
                "action_status_changed",
                "Action status changed before the decision was recorded",
            )
        status = {
            "approved": "approved",
            "revised": "revision_requested",
            "rejected": "rejected",
        }[kwargs["decision"]]
        now = datetime.now(UTC).isoformat()
        result = {
            "action_id": str(ACTION_ID),
            "workspace_id": str(WORKSPACE_ID),
            "project_id": str(PROJECT_ID),
            "status": status,
            "previous_status": "needs_approval",
            "decided_by_auth_user_id": USER_ID,
            "decided_at": now,
            "reason": kwargs["reason"],
            "replayed": False,
        }
        self._decisions[decision_id] = result
        self.status = status
        self.approvals += 1
        self.audit_events += 1
        return result


def _client(
    *,
    role: str = "owner",
    enabled: bool = True,
    control: Control | None = None,
) -> tuple[TestClient, Control]:
    settings = GatewaySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "true",
            "NEW_API_ENABLED": "true",
            "DASHBOARD_BFF_ENABLED": "true",
            "DOMAIN_V2": "true",
            "ORCHESTRATOR_V3": str(enabled).lower(),
            "CORS_ALLOW_ORIGINS": ORIGIN,
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
            "SUPABASE_SERVICE_KEY": "service-role-test",
            "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
            "AGENTS_API_TOKEN": "gateway-token",
        }
    )
    selected = control or Control()
    app = create_app(
        settings,
        dashboard_auth=Auth(),  # type: ignore[arg-type]
        idempotency_store=Idempotency(),  # type: ignore[arg-type]
        security_audit_writer=Audit(),  # type: ignore[arg-type]
        domain_store=Domain(role),  # type: ignore[arg-type]
        orchestrator_control_store=selected,  # type: ignore[arg-type]
    )
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set("ubt_access", "access-token", domain="app.example.com")
    return client, selected


def _headers(key: str) -> dict[str, str]:
    return {"Origin": ORIGIN, "Idempotency-Key": key}


def _path(project_id: UUID = PROJECT_ID, action_id: UUID = ACTION_ID, verb: str = "approve") -> str:
    return (
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{project_id}"
        f"/actions/{action_id}/{verb}"
    )


@pytest.mark.parametrize("verb,expected", [("approve", "approved"), ("revise", "revision_requested"), ("reject", "rejected")])
def test_three_decisions_are_project_scoped_and_typed(verb: str, expected: str) -> None:
    client, control = _client()
    response = client.post(
        _path(verb=verb),
        headers=_headers(f"decision-{verb}-1"),
        json={"reason": f"{verb} decision"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == expected
    assert control.jobs == 0
    assert control.audit_events == 1


@pytest.mark.parametrize("status", ["approved", "queued", "running", "rejected", "revision_requested", "succeeded"])
def test_only_needs_approval_is_decidable(status: str) -> None:
    client, control = _client(control=Control(status=status))
    response = client.post(
        _path(verb="reject"),
        headers=_headers(f"stale-{status}"),
        json={"reason": "stale"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "action_status_changed"
    assert control.approvals == 0


def test_cross_project_is_indistinguishable_from_not_found() -> None:
    client, control = _client()
    response = client.post(
        _path(project_id=OTHER_PROJECT_ID),
        headers=_headers("cross-project-1"),
        json={"reason": "must not cross scope"},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "action_not_found"
    assert not any(name == "decide_project_scoped_action" for name, _ in control.calls)


def test_no_session_and_flag_off_fail_closed() -> None:
    client, _ = _client()
    client.cookies.clear()
    assert client.post(_path(), headers=_headers("no-session"), json={"reason": "x"}).status_code == 401
    disabled, _ = _client(enabled=False)
    assert disabled.post(_path(), headers=_headers("disabled"), json={"reason": "x"}).status_code == 404


def test_editor_and_viewer_cannot_make_final_decisions() -> None:
    editor, _ = _client(role="editor")
    viewer, _ = _client(role="viewer")
    assert editor.post(_path(), headers=_headers("editor-1"), json={"reason": "x"}).status_code == 403
    assert viewer.post(_path(), headers=_headers("viewer-1"), json={"reason": "x"}).status_code == 403


def test_replay_is_marked_and_does_not_create_second_audit() -> None:
    client, control = _client()
    first = client.post(_path(), headers=_headers("replay-1"), json={"reason": "same"})
    replay = client.post(_path(), headers=_headers("replay-1"), json={"reason": "same"})
    assert first.status_code == replay.status_code == 200
    assert first.json()["replayed"] is False
    assert replay.json()["replayed"] is True
    assert control.approvals == control.audit_events == 1


def test_durable_replay_survives_redis_eviction() -> None:
    first_client, control = _client()
    first = first_client.post(_path(), headers=_headers("durable-replay"), json={"reason": "same"})
    assert first.status_code == 200

    # A fresh idempotency store models Redis TTL/eviction. The RPC-side
    # deterministic decision record must still replay the original result.
    restarted_client, restarted_control = _client(control=control)
    replay = restarted_client.post(
        _path(),
        headers=_headers("durable-replay"),
        json={"reason": "same"},
    )
    assert replay.status_code == 200
    assert replay.json()["replayed"] is True
    assert restarted_control.approvals == restarted_control.audit_events == 1


def test_independent_second_click_after_decision_is_already_decided() -> None:
    client, control = _client()
    first = client.post(_path(), headers=_headers("first-click"), json={"reason": "approve"})
    assert first.status_code == 200
    second = client.post(_path(verb="reject"), headers=_headers("second-click"), json={"reason": "reject"})
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "action_status_changed"
    assert control.approvals == control.audit_events == 1


def test_same_key_with_different_body_is_conflict() -> None:
    client, _ = _client()
    client.post(_path(), headers=_headers("conflict-1"), json={"reason": "first"})
    response = client.post(_path(), headers=_headers("conflict-1"), json={"reason": "different"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "idempotency_conflict"


def test_response_shape_and_audit_actor_are_durable_contract_fields() -> None:
    client, _ = _client()
    response = client.post(_path(verb="revise"), headers=_headers("audit-01"), json={"reason": "clarify budget"})
    payload = response.json()
    assert set(payload) == {
        "action_id", "workspace_id", "project_id", "status", "previous_status",
        "decided_by_auth_user_id", "decided_at", "reason", "replayed",
    }
    assert payload["decided_by_auth_user_id"] == USER_ID
    assert payload["previous_status"] == "needs_approval"


def test_project_today_re_read_can_consume_new_status_without_execution() -> None:
    client, control = _client()
    response = client.post(_path(verb="approve"), headers=_headers("today-01"), json={"reason": "record only"})
    assert response.json()["status"] == control.status == "approved"
    assert control.jobs == 0
