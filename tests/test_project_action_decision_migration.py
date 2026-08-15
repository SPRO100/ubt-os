"""Static and optional PostgreSQL gates for migration 32."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from ubt_os.api.errors import ApiProblem
from ubt_os.services.orchestrator_control import OrchestratorControlStore

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "deploy" / "32_project_action_decision.sql"
ROLLBACK = ROOT / "deploy" / "32_project_action_decision.rollback.sql"


def test_migration_is_additive_guarded_and_never_enqueues() -> None:
    migration = MIGRATION.read_text(encoding="utf-8")
    assert "BEGIN;" in migration and "COMMIT;" in migration
    assert "to_regclass('public.action_proposals')" in migration
    assert "revision_requested" in migration
    assert "decision IN ('approved', 'rejected', 'revised')" in migration
    function = migration.split("CREATE OR REPLACE FUNCTION decide_project_scoped_action_v1", 1)[1]
    assert "FOR UPDATE" in function
    assert "AND project_id = p_project_id" in function
    assert "INSERT INTO jobs" not in function
    assert "enqueue_action_job_c1" not in function
    assert "INSERT INTO audit_events" in function
    assert "p_decision_id" in function
    assert "decision_idempotency_conflict" in function
    assert "action_status_changed" in function
    assert "WHEN 'revised' THEN 'revise'" in function
    assert "decision_value TEXT := (CASE" in function
    assert "existing_approval.decision <> (CASE" in function
    assert "END;\n$function$;" in function


def test_rollback_refuses_revision_data_before_constraint_restore() -> None:
    rollback = ROLLBACK.read_text(encoding="utf-8")
    assert "rollback 32 refused" in rollback
    assert "status = 'revision_requested'" in rollback
    assert "decision = 'revised'" in rollback
    assert rollback.index("rollback 32 refused") < rollback.index(
        "DROP FUNCTION IF EXISTS decide_project_scoped_action_v1"
    )
    assert "CHECK (decision IN ('approved', 'rejected'))" in rollback


class RpcClient:
    def __init__(self, row: dict[str, Any]) -> None:
        self.row = row
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call_rpc(self, name: str, arguments: dict[str, Any], *, trace_id: str) -> list[dict[str, Any]]:
        self.calls.append((name, {**arguments, "trace_id": trace_id}))
        return [self.row]


@pytest.mark.asyncio
async def test_store_forwards_all_scopes_and_maps_rpc_conflict() -> None:
    client = RpcClient(
        {
            "error_code": "decision_idempotency_conflict",
            "error_message": "conflicting decision",
        }
    )
    store = OrchestratorControlStore(client)
    with pytest.raises(ApiProblem) as exc_info:
        await store.decide_project_scoped_action(
            decision_id=UUID("55555555-5555-4555-8555-555555555555"),
            workspace_id=UUID("11111111-1111-4111-8111-111111111111"),
            project_id=UUID("22222222-2222-4222-8222-222222222222"),
            action_id=UUID("44444444-4444-4444-8444-444444444444"),
            auth_user_id="8b58fd08-4b75-46b9-965d-c61c4c4dce8a",
            decision="revised",
            reason="same key, different details",
            expected_status="needs_approval",
            trace_id="trace-32",
        )
    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "decision_idempotency_conflict"
    name, args = client.calls[0]
    assert name == "decide_project_scoped_action_v1"
    assert args["p_workspace_id"] != args["p_project_id"]
    assert args["p_action_id"]
    assert args["p_expected_status"] == "needs_approval"


@pytest.mark.asyncio
async def test_store_maps_locked_race_to_stale_status_conflict() -> None:
    client = RpcClient(
        {
            "action_id": "44444444-4444-4444-8444-444444444444",
            "workspace_id": "11111111-1111-4111-8111-111111111111",
            "project_id": "22222222-2222-4222-8222-222222222222",
            "status": "approved",
            "previous_status": "approved",
            "decided_by_auth_user_id": "8b58fd08-4b75-46b9-965d-c61c4c4dce8a",
            "decided_at": "2026-08-10T00:00:00Z",
            "reason": None,
            "replayed": False,
            "error_code": "action_status_changed",
            "error_message": "Action status changed",
        }
    )
    store = OrchestratorControlStore(client)
    with pytest.raises(ApiProblem, match="Action status changed") as exc_info:
        await store.decide_project_scoped_action(
            decision_id=UUID("55555555-5555-4555-8555-555555555555"),
            workspace_id=UUID("11111111-1111-4111-8111-111111111111"),
            project_id=UUID("22222222-2222-4222-8222-222222222222"),
            action_id=UUID("44444444-4444-4444-8444-444444444444"),
            auth_user_id="8b58fd08-4b75-46b9-965d-c61c4c4dce8a",
            decision="approved",
            reason="stale",
            expected_status="needs_approval",
            trace_id="trace-race",
        )
    assert exc_info.value.status_code == 409
