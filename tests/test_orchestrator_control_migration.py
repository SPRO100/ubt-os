"""Static and PostgreSQL gates for the Phase 3 control plane."""
from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import UUID

import pytest

from tests.test_server_tasks_durable_jobs_migration import (
    OWNER_ID,
    PROJECT_ID,
    WORKSPACE_ID,
    _create_domain,
    _prepare_database,
)

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "deploy" / "18_orchestrator_control_plane.sql"
ROLLBACK = ROOT / "deploy" / "18_orchestrator_control_plane.rollback.sql"
POLICY_VERSION_ID = "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa"
THREAD_ID = "bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb"
LAB_ID = "cccccccc-3333-4333-8333-cccccccccccc"
ACTION_ID = "dddddddd-4444-4444-8444-dddddddddddd"
JOB_ID = "eeeeeeee-5555-4555-8555-eeeeeeeeeeee"
APPROVAL_ID = "ffffffff-6666-4666-8666-ffffffffffff"
APPROVAL_JOB_ID = "11111111-7777-4777-8777-111111111111"


def test_migration_contains_control_plane_safety_boundaries():
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")
    for table in (
        "conversation_threads",
        "conversation_messages",
        "action_proposals",
        "approvals",
        "action_executions",
        "audit_events",
        "orchestrator_control_state",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
        assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in migration
    assert "claim_orchestrator_action_v3" in migration
    assert "COALESCE(control.paused, FALSE) = FALSE" in migration
    assert "action_is_prohibited" in migration
    assert "runbook_approval_required" in migration
    assert "within_bounded_autonomy" in migration
    assert "append-only" in migration
    assert "refusing Phase 3 compensation" in rollback
    assert "DROP TABLE IF EXISTS tasks" not in rollback
    assert rollback.index("DROP TABLE IF EXISTS approvals") < rollback.index(
        "DROP FUNCTION IF EXISTS prevent_orchestrator_history_mutation_v3"
    )


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_policy_approval_pause_execution_and_rollback():
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    policy = {
        "goal": "Safe execution",
        "autonomy_levels": {
            "content": "L1_APPROVED_RUNBOOK",
            "spending": "L2_BOUNDED_AUTONOMY",
            "emergency": "L3_EMERGENCY_CONTROL",
        },
        "budget_envelope": {"limit_minor": 5000, "currency": "RUB"},
        "expensive_action_threshold_minor": 1000,
        "prohibited_actions": ["publication.delete"],
    }

    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        migration = MIGRATION.read_text(encoding="utf-8")
        connection.execute(migration)
        connection.execute(migration)
        connection.execute("SET ROLE service_role")
        try:
            connection.execute(
                """
                SELECT id FROM append_project_policy_v2(
                    %s, %s, %s, %s, %s::jsonb, %s, false
                )
                """,
                (
                    POLICY_VERSION_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(policy),
                    "Phase 3 policy",
                ),
            ).fetchone()
            connection.execute(
                "SELECT id FROM create_conversation_thread_v3(%s,%s,%s,%s,%s,%s)",
                (THREAD_ID, WORKSPACE_ID, PROJECT_ID, "project", "Runbook", OWNER_ID),
            )
            connection.execute(
                "SELECT id FROM create_conversation_thread_v3(%s,%s,%s,%s,%s,%s)",
                (LAB_ID, WORKSPACE_ID, None, "strategy_lab", "Ideas", OWNER_ID),
            )
            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    """
                    SELECT id FROM propose_action_v3(
                        gen_random_uuid(), gen_random_uuid(), %s, %s, %s,
                        'content', 'runbook.checklist', 'Invalid lab action',
                        '{}'::jsonb, 0, NULL, 10, %s, 'lab-action-key'
                    )
                    """,
                    (WORKSPACE_ID, PROJECT_ID, LAB_ID, OWNER_ID),
                )
            connection.rollback()

            proposed = connection.execute(
                """
                SELECT status, autonomy_level, policy_decision->>'reason'
                FROM propose_action_v3(
                    %s, %s, %s, %s, %s, 'content', 'runbook.checklist',
                    'Execute approved checklist', '{"steps":["validate"]}'::jsonb,
                    500, 'RUB', 20, %s, 'action-proposal-key'
                )
                """,
                (ACTION_ID, JOB_ID, WORKSPACE_ID, PROJECT_ID, THREAD_ID, OWNER_ID),
            ).fetchone()
            assert proposed == (
                "needs_approval",
                "L1_APPROVED_RUNBOOK",
                "runbook_approval_required",
            )
            assert connection.execute(
                "SELECT id FROM claim_orchestrator_action_v3(%s, 60)",
                ("worker-before-approval",),
            ).fetchone() is None

            approved = connection.execute(
                """
                SELECT status FROM decide_action_v3(
                    %s,%s,%s,%s,%s,'approved','Operator approved',
                    'needs_approval','approval-key'
                )
                """,
                (
                    ACTION_ID,
                    APPROVAL_JOB_ID,
                    APPROVAL_ID,
                    WORKSPACE_ID,
                    OWNER_ID,
                ),
            ).fetchone()
            assert approved == ("queued",)

            connection.execute(
                "SELECT * FROM set_orchestrator_pause_v3(%s,%s,true,%s)",
                (WORKSPACE_ID, OWNER_ID, "Critical anomaly"),
            )
            assert connection.execute(
                "SELECT id FROM claim_orchestrator_action_v3(%s, 60)",
                ("worker-paused",),
            ).fetchone() is None
            connection.execute(
                "SELECT * FROM set_orchestrator_pause_v3(%s,%s,false,%s)",
                (WORKSPACE_ID, OWNER_ID, "Incident cleared"),
            )
            claimed = connection.execute(
                """
                SELECT id, lease_token
                FROM claim_orchestrator_action_v3(%s, 60)
                """,
                ("worker-active",),
            ).fetchone()
            assert claimed is not None
            assert claimed[0] == UUID(APPROVAL_JOB_ID)

            execution_id = "22222222-8888-4888-8888-222222222222"
            connection.execute(
                "SELECT id FROM start_action_execution_v3(%s,%s,%s,%s)",
                (ACTION_ID, execution_id, APPROVAL_JOB_ID, "worker-active"),
            )
            connection.execute(
                """
                SELECT id FROM finish_action_execution_v3(
                    %s,%s,'succeeded','{"completed_steps":1}'::jsonb,NULL
                )
                """,
                (ACTION_ID, execution_id),
            )
            connection.execute(
                "SELECT status FROM complete_job_v2(%s,%s,%s::jsonb)",
                (APPROVAL_JOB_ID, claimed[1], '{"completed_steps":1}'),
            )
            assert connection.execute(
                "SELECT status FROM action_proposals WHERE id=%s", (ACTION_ID,)
            ).fetchone() == ("succeeded",)
            assert connection.execute(
                "SELECT count(*) FROM audit_events WHERE action_proposal_id=%s",
                (ACTION_ID,),
            ).fetchone()[0] >= 4
        finally:
            connection.execute("RESET ROLE")

        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
        connection.rollback()
        connection.execute(
            """
            TRUNCATE conversation_messages, approvals, action_executions,
                audit_events, orchestrator_control_state, action_proposals,
                conversation_threads CASCADE
            """
        )
        rollback = ROLLBACK.read_text(encoding="utf-8")
        connection.execute(rollback)
        connection.execute(rollback)
        assert connection.execute(
            "SELECT to_regclass('public.action_proposals')"
        ).fetchone() == (None,)
