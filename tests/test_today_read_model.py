"""Lean Core coverage for the project-scoped Today read model."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

from ubt_os.core.alerts_core import AlertCore, AlertKind, AlertSeverity
from ubt_os.core.today_read_model import (
    TodayAlertObservation,
    build_today_read_model,
)
from ubt_os.services.phase8 import Phase8Store
from tests.test_phase8_api import _client

WORKSPACE = "11111111-1111-4111-8111-111111111111"
PROJECT = "22222222-2222-4222-8222-222222222222"
OTHER_PROJECT = "33333333-3333-4333-8333-333333333333"
NOW = datetime(2026, 8, 10, 12, tzinfo=UTC)


def _action(
    *, action_id: str, project_id: str = PROJECT, created_at: datetime = NOW, action_type: str = "task.create"
) -> dict[str, Any]:
    return {
        "id": action_id,
        "workspace_id": WORKSPACE,
        "project_id": project_id,
        "action_type": action_type,
        "intent": "Create the approved project boundary",
        "status": "needs_approval",
        "risk_score": 20,
        "policy_decision": {"allowed": False, "reason": "approval_required"},
        "created_at": created_at,
    }


def _alert_observation(*, project_id: str = PROJECT) -> TodayAlertObservation:
    alert = AlertCore().build(
        kind=AlertKind.POLICY_CONFLICT,
        severity=AlertSeverity.WARNING,
        workspace_id=WORKSPACE,
        project_id=project_id,
        reason="Project policy requires owner review",
    )
    return TodayAlertObservation(
        alert_id="44444444-4444-4444-8444-444444444444",
        alert=alert,
        status="open",
        occurred_at=NOW,
    )


def test_today_selects_only_the_latest_saved_typed_action_in_scope() -> None:
    model = build_today_read_model(
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        action_rows=[
            _action(action_id="old", created_at=NOW - timedelta(hours=1)),
            _action(action_id="new"),
            _action(action_id="other-project", project_id=OTHER_PROJECT),
            _action(action_id="unknown", action_type="provider.execute"),
        ],
        alert_observations=[_alert_observation()],
        audit_rows=[],
        allowed_action_types={"task.create"},
    )

    assert model.recommendation is not None
    assert model.recommendation.action_id == "new"
    assert model.recommendation_unavailable is None
    assert len(model.risk_alerts) == 1


def test_today_is_honest_when_recommendation_kpi_and_evidence_are_unavailable() -> None:
    model = build_today_read_model(
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        action_rows=[],
        alert_observations=[],
        audit_rows=[],
        allowed_action_types={"task.create"},
    )

    assert model.recommendation is None
    assert model.recommendation_unavailable.reason_code == "no_saved_typed_action"
    assert model.kpi.reason_code == "canonical_kpi_model_unavailable"
    assert model.evidence.reason_code == "canonical_evidence_model_unavailable"


def test_today_keeps_alert_and_audit_project_isolation_and_occurrence_data() -> None:
    model = build_today_read_model(
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        action_rows=[],
        alert_observations=[_alert_observation(), _alert_observation(project_id=OTHER_PROJECT)],
        audit_rows=[
            {
                "id": "event-a",
                "workspace_id": WORKSPACE,
                "project_id": PROJECT,
                "event_type": "action.approved",
                "actor_type": "user",
                "actor_id": "owner-a",
                "explanation": "Owner approved the action",
                "occurred_at": NOW,
            },
            {
                "id": "event-other",
                "workspace_id": WORKSPACE,
                "project_id": OTHER_PROJECT,
                "event_type": "action.approved",
                "actor_type": "user",
                "actor_id": "owner-b",
                "explanation": "Other project",
                "occurred_at": NOW,
            },
        ],
        allowed_action_types=set(),
    )

    assert [item.alert.project_id for item in model.risk_alerts] == [PROJECT]
    assert len(model.decision_audit) == 1
    assert model.decision_audit[0].actor_id == "owner-a"
    assert model.decision_audit[0].occurred_at == NOW


def test_today_alert_adapter_rejects_forged_scope_and_malformed_identifiers() -> None:
    assert (
        Phase8Store._today_alert_observation(  # type: ignore[attr-defined]
            {
                "id": "44444444-4444-4444-8444-444444444444",
                "workspace_id": WORKSPACE,
                "project_id": OTHER_PROJECT,
                "severity": "warning",
                "reason_code": "policy_conflict",
                "message": "Wrong project",
                "cause": "Scope mismatch",
                "status": "open",
                "created_at": NOW.isoformat(),
            },
            workspace_id=UUID(WORKSPACE),
            project_id=UUID(PROJECT),
        )
        is None
    )
    assert (
        Phase8Store._today_timestamp(datetime(2026, 8, 10, 12))  # type: ignore[attr-defined]
        == datetime(2026, 8, 10, 12, tzinfo=UTC)
    )


class _Rows:
    def __init__(self, rows: dict[str, list[dict[str, Any]]]) -> None:
        self.rows_by_table = rows
        self.calls: list[tuple[str, list[tuple[str, Any]]]] = []

    async def rows(
        self,
        table: str,
        params: list[tuple[str, Any]],
        *,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        self.calls.append((table, params))
        return self.rows_by_table[table]


@pytest.mark.asyncio
async def test_phase8_store_uses_fixed_project_scoped_queries_and_alerts_core() -> None:
    client = _Rows(
        {
            "projects": [{"id": PROJECT, "workspace_id": WORKSPACE}],
            "action_proposals": [
                _action(action_id="66666666-6666-4666-8666-666666666666")
            ],
            "alerts": [
                {
                    "id": "44444444-4444-4444-8444-444444444444",
                    "workspace_id": WORKSPACE,
                    "project_id": PROJECT,
                    "severity": "warning",
                    "reason_code": "policy_conflict",
                    "message": "Project policy requires owner review",
                    "cause": "Policy conflict",
                    "status": "open",
                    "created_at": NOW.isoformat(),
                }
            ],
            "audit_events": [
                {
                    "id": "55555555-5555-4555-8555-555555555555",
                    "workspace_id": WORKSPACE,
                    "project_id": PROJECT,
                    "event_type": "action.approved",
                    "actor_type": "user",
                    "actor_id": "owner-a",
                    "explanation": "Owner approved the action",
                    "created_at": NOW.isoformat(),
                }
            ],
        }
    )
    store = Phase8Store(client)

    model = await store.project_today(
        workspace_id=UUID(WORKSPACE),
        project_id=UUID(PROJECT),
        auth_user_id="owner-a",
        trace_id="today-test",
    )

    assert model.recommendation is not None
    assert len(model.risk_alerts) == 1
    assert model.decision_audit[0].occurred_at == NOW
    assert model.decision_audit[0].actor_id == "owner-a"
    for table, params in client.calls:
        if table != "projects":
            assert ("workspace_id", f"eq.{WORKSPACE}") in params
            assert ("project_id", f"eq.{PROJECT}") in params


def test_dashboard_bff_exposes_typed_project_today_blocks_without_kpi_or_evidence() -> None:
    client, phase8, _ = _client()

    async def project_today(**_: Any):
        return build_today_read_model(
            workspace_id=WORKSPACE,
            project_id=PROJECT,
            action_rows=[_action(action_id="66666666-6666-4666-8666-666666666666")],
            alert_observations=[_alert_observation()],
            audit_rows=[
                {
                    "id": "77777777-7777-4777-8777-777777777777",
                    "workspace_id": WORKSPACE,
                    "project_id": PROJECT,
                    "event_type": "action.approved",
                    "actor_type": "user",
                    "actor_id": "owner-a",
                    "explanation": "Owner approved the action",
                    "occurred_at": NOW,
                }
            ],
            allowed_action_types={"task.create"},
        )

    phase8.project_today = project_today  # type: ignore[attr-defined]
    response = client.get(f"/api/v1/workspaces/{WORKSPACE}/projects/{PROJECT}/today")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["authorized"] is True
    assert body["recommendation"]["item"]["action_type"] == "task.create"
    assert body["risk_alerts"]["items"][0]["kind"] == "policy_conflict"
    assert body["decision_audit"]["items"][0]["actor_id"] == "owner-a"
    assert body["kpi"] == {
        "item": None,
        "unavailable": {
            "state": "unavailable",
            "reason_code": "canonical_kpi_model_unavailable",
        },
    }
    assert body["evidence"] == {
        "items": [],
        "unavailable": {
            "state": "unavailable",
            "reason_code": "canonical_evidence_model_unavailable",
        },
    }
