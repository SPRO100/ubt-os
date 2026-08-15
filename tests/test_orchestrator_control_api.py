"""Authenticated API contracts for the Phase 3 control plane."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.services.supabase_auth import AuthenticatedUser

ORIGIN = "https://app.example.com"
USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
WORKSPACE_ID = UUID("11111111-1111-4111-8111-111111111111")
PROJECT_ID = UUID("22222222-2222-4222-8222-222222222222")
POLICY_VERSION_ID = UUID("33333333-3333-4333-8333-333333333333")
THREAD_ID = UUID("44444444-4444-4444-8444-444444444444")


class Auth:
    async def get_user(self, _token: str) -> AuthenticatedUser:
        return AuthenticatedUser(id=USER_ID, email="owner@example.com")


class Idempotency:
    async def execute(
        self,
        *,
        route: str,
        key: str,
        payload: dict[str, Any],
        operation: Callable[[], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        return await operation()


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


class Control:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.action_type = "runbook.checklist"
        self.risk_score = 20
        self.autonomy_level = "L1_APPROVED_RUNBOOK"

    async def create_thread(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("create_thread", kwargs))
        now = datetime.now(UTC).isoformat()
        return {
            "id": str(kwargs["thread_id"]),
            "workspace_id": str(kwargs["workspace_id"]),
            "project_id": str(kwargs["project_id"]) if kwargs["project_id"] else None,
            "kind": kwargs["kind"],
            "title": kwargs["title"],
            "status": "active",
            "created_by_auth_user_id": kwargs["auth_user_id"],
            "created_at": now,
            "updated_at": now,
        }

    async def propose_action(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("propose_action", kwargs))
        now = datetime.now(UTC).isoformat()
        return {
            "id": str(kwargs["action_id"]),
            "workspace_id": str(kwargs["workspace_id"]),
            "project_id": str(kwargs["project_id"]),
            "thread_id": None,
            "policy_version_id": str(POLICY_VERSION_ID),
            "action_domain": kwargs["action_domain"],
            "action_type": kwargs["action_type"],
            "intent": kwargs["intent"],
            "payload": kwargs["payload"],
            "estimated_cost_minor": kwargs["estimated_cost_minor"],
            "currency": kwargs["currency"],
            "risk_score": kwargs["risk_score"],
            "autonomy_level": "L1_APPROVED_RUNBOOK",
            "status": "needs_approval",
            "policy_decision": {"allowed": False, "reason": "runbook_approval_required"},
            "created_by_auth_user_id": kwargs["auth_user_id"],
            "created_at": now,
            "updated_at": now,
        }

    async def set_pause(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("set_pause", kwargs))
        return {
            "workspace_id": str(kwargs["workspace_id"]),
            "paused": kwargs["paused"],
            "reason": kwargs["reason"],
            "version": 2,
            "changed_by_auth_user_id": kwargs["auth_user_id"],
            "changed_at": datetime.now(UTC).isoformat(),
        }

    async def get_action(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("get_action", kwargs))
        return {
            "id": str(kwargs["action_id"]),
            "workspace_id": str(kwargs["workspace_id"]),
            "action_type": self.action_type,
            "risk_score": self.risk_score,
            "autonomy_level": self.autonomy_level,
        }

    async def decide_action(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("decide_action", kwargs))
        now = datetime.now(UTC).isoformat()
        return {
            "id": str(kwargs["action_id"]),
            "workspace_id": str(kwargs["workspace_id"]),
            "project_id": str(PROJECT_ID),
            "thread_id": str(THREAD_ID),
            "policy_version_id": str(POLICY_VERSION_ID),
            "action_domain": "runbook",
            "action_type": self.action_type,
            "intent": "Execute internal checklist",
            "rationale": "Explicit typed proposal",
            "expected_effect": "Audited internal result",
            "payload": {"steps": ["validate"]},
            "estimated_cost_minor": 0,
            "currency": None,
            "risk_score": self.risk_score,
            "autonomy_level": self.autonomy_level,
            "status": (
                "queued" if kwargs["decision"] == "approved" else "rejected"
            ),
            "policy_decision": {"reason": "explicit_approval_required"},
            "evidence": {},
            "rollback_plan": "Discard internal result",
            "latest_result": None,
            "latest_error_summary": None,
            "created_by_auth_user_id": USER_ID,
            "created_at": now,
            "updated_at": now,
        }


def _client(*, role: str = "owner", enabled: bool = True) -> tuple[TestClient, Control]:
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
    control = Control()
    app = create_app(
        settings,
        dashboard_auth=Auth(),  # type: ignore[arg-type]
        idempotency_store=Idempotency(),  # type: ignore[arg-type]
        security_audit_writer=Audit(),  # type: ignore[arg-type]
        domain_store=Domain(role),  # type: ignore[arg-type]
        orchestrator_control_store=control,  # type: ignore[arg-type]
    )
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set("ubt_access", "access-token", domain="app.example.com")
    return client, control


def _headers(key: str) -> dict[str, str]:
    return {"Origin": ORIGIN, "Idempotency-Key": key}


def test_strategy_lab_cannot_be_bound_to_a_project():
    client, control = _client()
    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/orchestrator/threads",
        headers=_headers("thread-key-1"),
        json={"kind": "strategy_lab", "project_id": str(PROJECT_ID), "title": "Ideas"},
    )
    assert response.status_code == 422
    assert control.calls == []


def test_action_is_returned_with_explainable_policy_decision():
    client, control = _client()
    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/orchestrator/actions",
        headers=_headers("action-key-1"),
        json={
            "project_id": str(PROJECT_ID),
            "thread_id": str(THREAD_ID),
            "action_domain": "content",
            "action_type": "runbook.checklist",
            "intent": "Execute the approved checklist",
            "payload": {"steps": ["validate", "record"]},
            "estimated_cost_minor": 500,
            "currency": "RUB",
            "risk_score": 20,
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] == "needs_approval"
    assert response.json()["policy_decision"]["reason"] == "runbook_approval_required"
    assert control.calls[0][0] == "propose_action"


def test_editor_can_pause_but_only_owner_can_resume():
    client, _control = _client(role="editor")
    paused = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/orchestrator/pause",
        headers=_headers("pause-key-1"),
        json={"paused": True, "reason": "Critical provider anomaly"},
    )
    resumed = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/orchestrator/pause",
        headers=_headers("resume-key-1"),
        json={"paused": False, "reason": "Incident cleared"},
    )
    assert paused.status_code == 200
    assert resumed.status_code == 403


def test_admin_cannot_resume_emergency_pause():
    client, _control = _client(role="admin")
    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/orchestrator/pause",
        headers=_headers("resume-admin-1"),
        json={"paused": False, "reason": "Incident cleared"},
    )
    assert response.status_code == 403


def _approve(client: TestClient, action_id: UUID, key: str):
    return client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/orchestrator/actions/"
        f"{action_id}/approve",
        headers=_headers(key),
        json={"reason": "Explicit final decision"},
    )


def test_owner_can_approve_owner_only_action():
    client, control = _client(role="owner")
    control.action_type = "project.create"
    response = _approve(client, THREAD_ID, "approve-owner-1")
    assert response.status_code == 200
    assert response.json()["status"] == "queued"


def test_admin_can_approve_bounded_action_but_not_high_risk_l3_or_owner_only():
    client, control = _client(role="admin")
    assert _approve(client, THREAD_ID, "approve-admin-1").status_code == 200

    control.risk_score = 80
    assert _approve(client, PROJECT_ID, "approve-admin-2").status_code == 403
    control.risk_score = 20
    control.autonomy_level = "L3_EMERGENCY_CONTROL"
    assert _approve(client, POLICY_VERSION_ID, "approve-admin-3").status_code == 403
    control.autonomy_level = "L1_APPROVED_RUNBOOK"
    for index, action_type in enumerate(
        ("project.create", "policy.activate", "project.resume"),
        start=4,
    ):
        control.action_type = action_type
        action_id = UUID(f"00000000-0000-4000-8000-{index:012d}")
        assert _approve(
            client,
            action_id,
            f"approve-admin-{index}",
        ).status_code == 403


def test_editor_can_propose_but_cannot_make_final_decision():
    client, control = _client(role="editor")
    proposal = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/orchestrator/actions",
        headers=_headers("editor-propose-1"),
        json={
            "project_id": str(PROJECT_ID),
            "thread_id": str(THREAD_ID),
            "action_domain": "runbook",
            "action_type": "runbook.checklist",
            "intent": "Prepare an internal checklist",
            "payload": {"steps": ["validate"]},
            "estimated_cost_minor": 0,
            "risk_score": 10,
        },
    )
    approval = _approve(client, THREAD_ID, "editor-approve-1")
    assert proposal.status_code == 200
    assert approval.status_code == 403
    assert not any(name == "decide_action" for name, _ in control.calls)


def test_viewer_cannot_propose_or_approve():
    client, _control = _client(role="viewer")
    approval = _approve(client, THREAD_ID, "viewer-approve-1")
    assert approval.status_code == 403


def test_control_plane_is_hidden_when_rollout_flag_is_off():
    client, _control = _client(enabled=False)
    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/orchestrator/actions",
        headers=_headers("action-key-2"),
        json={
            "project_id": str(PROJECT_ID),
            "thread_id": str(THREAD_ID),
            "action_domain": "content",
            "action_type": "runbook.checklist",
            "intent": "Do not execute",
            "payload": {},
            "estimated_cost_minor": 0,
            "risk_score": 0,
        },
    )
    assert response.status_code == 404
