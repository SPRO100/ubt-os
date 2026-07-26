"""Static and PostgreSQL gates for Phase 4 Project Brain."""
from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import UUID

import pytest

from tests.test_server_tasks_durable_jobs_migration import (
    OWNER_ID,
    OUTSIDER_ID,
    POLICY_VERSION_ID,
    PROJECT_ID,
    WORKSPACE_ID,
    _create_domain,
    _prepare_database,
)

ROOT = Path(__file__).resolve().parents[1]
ORCHESTRATOR_MIGRATION = ROOT / "deploy" / "18_orchestrator_control_plane.sql"
MIGRATION = ROOT / "deploy" / "19_project_brain.sql"
ROLLBACK = ROOT / "deploy" / "19_project_brain.rollback.sql"

SOURCE_ID = "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa"
ITEM_ID = "bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb"
STALE_SOURCE_ID = "cccccccc-3333-4333-8333-cccccccccccc"
STALE_ITEM_ID = "dddddddd-4444-4444-8444-dddddddddddd"
CRITICAL_SOURCE_ID = "eeeeeeee-5555-4555-8555-eeeeeeeeeeee"
CRITICAL_ITEM_ID = "ffffffff-6666-4666-8666-ffffffffffff"
VERIFIED_ITEM_ID = "11111111-7777-4777-8777-111111111111"
SNAPSHOT_ID = "22222222-8888-4888-8888-222222222222"
RUN_ID = "33333333-9999-4999-8999-333333333333"
JOB_ID = "44444444-aaaa-4aaa-8aaa-444444444444"
EXPERIMENT_ID = "55555555-bbbb-4bbb-8bbb-555555555555"
EXPERIMENT_SOURCE_ID = "66666666-cccc-4ccc-8ccc-666666666666"
EXPERIMENT_ITEM_ID = "77777777-dddd-4ddd-8ddd-777777777777"


def test_migration_contains_project_brain_safety_boundaries():
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")

    for table in (
        "workspace_learning_settings",
        "knowledge_sources",
        "knowledge_items",
        "knowledge_relations",
        "knowledge_conflicts",
        "knowledge_snapshots",
        "learning_runs",
        "research_queue",
        "experiment_learning_events",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
        assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in migration
    for scope in (
        "GLOBAL",
        "NICHE",
        "WORKSPACE",
        "PROJECT",
        "MARKET",
        "CAMPAIGN",
        "PLATFORM",
        "SOURCE",
        "ACCOUNT",
    ):
        assert f"'{scope}'" in migration
    for knowledge_type in (
        "FACT",
        "RULE",
        "HYPOTHESIS",
        "OBSERVATION",
        "DECISION",
        "FAILURE",
        "PATTERN",
        "PLAYBOOK",
        "TERM",
        "CLAIM_EVIDENCE",
    ):
        assert f"'{knowledge_type}'" in migration
    assert "policy_critical_value" in migration
    assert "status_value := 'candidate'" in migration
    assert "max_seconds BETWEEN 1 AND 3600" in migration
    assert "max_cost_minor BETWEEN 1 AND 100000000" in migration
    assert "FOR UPDATE OF job SKIP LOCKED" in migration
    assert "Project Brain jobs contain history" in rollback
    assert "DROP TABLE IF EXISTS kb_entries" not in rollback
    assert rollback.index("DROP FUNCTION IF EXISTS record_knowledge_item_v4") < (
        rollback.index("DROP TABLE IF EXISTS knowledge_items")
    )


def _knowledge_payload(
    *,
    title: str,
    review_at: str | None = None,
    policy_critical: bool = False,
) -> dict[str, object]:
    return {
        "project_id": PROJECT_ID,
        "scope": "PROJECT",
        "scope_ref": PROJECT_ID,
        "knowledge_type": "RULE",
        "title": title,
        "normalized_content": "Safe publishing cadence for tourism offers",
        "captured_at": "2026-01-01T00:00:00+00:00",
        "review_at": review_at,
        "confidence": 0.9,
        "status": "active",
        "language": "en",
        "geo": "RU",
        "tags": ["tourism", "publishing"],
        "related_entities": {"project_id": PROJECT_ID},
        "policy_critical": policy_critical,
        "source": {
            "source_type": "official_page",
            "source_reference": "https://example.com/official-policy",
            "title": "Official publishing policy",
            "metadata": {"retrieved_at": "2026-01-01T00:00:00Z"},
        },
    }


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_project_brain_provenance_policy_budget_and_rollback():
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        connection.execute(ORCHESTRATOR_MIGRATION.read_text(encoding="utf-8"))
        migration = MIGRATION.read_text(encoding="utf-8")
        connection.execute(migration)
        connection.execute(migration)
        connection.execute("SET ROLE service_role")
        try:
            active = connection.execute(
                """
                SELECT status, source_id
                FROM record_knowledge_item_v4(
                    %s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    ITEM_ID,
                    SOURCE_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(_knowledge_payload(title="Active rule")),
                ),
            ).fetchone()
            assert active == ("active", UUID(SOURCE_ID))

            connection.execute(
                """
                SELECT id FROM record_knowledge_item_v4(
                    %s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    STALE_ITEM_ID,
                    STALE_SOURCE_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        _knowledge_payload(
                            title="Stale rule",
                            review_at="2026-02-01T00:00:00+00:00",
                        )
                    ),
                ),
            )
            critical = connection.execute(
                """
                SELECT status, approved_by_auth_user_id
                FROM record_knowledge_item_v4(
                    %s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    CRITICAL_ITEM_ID,
                    CRITICAL_SOURCE_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        _knowledge_payload(
                            title="Critical policy candidate",
                            policy_critical=True,
                        )
                    ),
                ),
            ).fetchone()
            assert critical == ("candidate", None)
            assert connection.execute(
                """
                SELECT count(*) FROM search_project_knowledge_v4(
                    %s,%s,%s,'publishing',false,40
                )
                """,
                (WORKSPACE_ID, PROJECT_ID, OWNER_ID),
            ).fetchone() == (1,)
            stale = connection.execute(
                """
                SELECT source_reference
                FROM search_project_knowledge_v4(
                    %s,%s,%s,'publishing',true,40
                )
                ORDER BY id
                """,
                (WORKSPACE_ID, PROJECT_ID, OWNER_ID),
            ).fetchall()
            assert len(stale) == 2
            assert all(row[0] == "https://example.com/official-policy" for row in stale)

            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    """
                    SELECT id FROM search_project_knowledge_v4(
                        %s,%s,%s,'publishing',false,40
                    )
                    """,
                    (WORKSPACE_ID, PROJECT_ID, OUTSIDER_ID),
                ).fetchone()
            connection.rollback()

            verified = connection.execute(
                """
                SELECT status, approved_by_auth_user_id, supersedes_id
                FROM verify_knowledge_item_v4(%s,%s,%s,%s,%s)
                """,
                (
                    VERIFIED_ITEM_ID,
                    CRITICAL_ITEM_ID,
                    WORKSPACE_ID,
                    OWNER_ID,
                    "Owner approved the official critical source",
                ),
            ).fetchone()
            assert verified == (
                "verified",
                UUID(OWNER_ID),
                UUID(CRITICAL_ITEM_ID),
            )
            assert connection.execute(
                "SELECT count(*) FROM policy_versions"
            ).fetchone() == (1,)
            assert connection.execute(
                "SELECT id FROM policy_versions"
            ).fetchone() == (UUID(POLICY_VERSION_ID),)

            passport = connection.execute(
                """
                SELECT snapshot_type, version, snapshot->>'generated_at'
                FROM bootstrap_project_brain_v4(%s,%s,%s,%s)
                """,
                (SNAPSHOT_ID, WORKSPACE_ID, PROJECT_ID, OWNER_ID),
            ).fetchone()
            assert passport[0:2] == ("niche_passport", 1)
            assert passport[2]

            settings = {
                "enabled": True,
                "schedule_time": "00:00:00",
                "timezone": "Europe/Moscow",
                "max_seconds": 60,
                "max_cost_minor": 10,
                "currency": "USD",
                "digest_min_changes": 1,
            }
            connection.execute(
                "SELECT workspace_id FROM upsert_learning_settings_v4(%s,%s,%s::jsonb)",
                (WORKSPACE_ID, OWNER_ID, json.dumps(settings)),
            )
            connection.execute(
                """
                SELECT id FROM schedule_learning_run_v4(
                    %s,%s,%s,%s,%s,%s
                )
                """,
                (
                    RUN_ID,
                    JOB_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    "manual-project-brain-canary",
                ),
            )
            claimed = connection.execute(
                "SELECT id, lease_token FROM claim_project_brain_job_v4(%s,60)",
                ("phase4-test-worker",),
            ).fetchone()
            assert claimed[0] == UUID(JOB_ID)
            connection.execute(
                "SELECT id FROM start_learning_run_v4(%s,%s,%s)",
                (RUN_ID, JOB_ID, "phase4-test-worker"),
            )
            queue_ids = connection.execute(
                """
                SELECT id FROM research_queue
                WHERE run_id=%s ORDER BY priority, created_at, id
                """,
                (RUN_ID,),
            ).fetchall()
            assert len(queue_ids) >= 5
            connection.execute(
                """
                SELECT id FROM finish_research_item_v4(
                    %s,%s,'succeeded',10,%s
                )
                """,
                (queue_ids[0][0], RUN_ID, "Bounded internal snapshot reviewed"),
            )
            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    """
                    SELECT id FROM finish_research_item_v4(
                        %s,%s,'succeeded',1,%s
                    )
                    """,
                    (queue_ids[1][0], RUN_ID, "Would exceed cap"),
                )
            connection.rollback()
            finished = connection.execute(
                """
                SELECT elapsed_seconds, spent_minor, digest
                FROM finish_learning_run_v4(%s,'succeeded',60,0,NULL,NULL)
                """,
                (RUN_ID,),
            ).fetchone()
            assert finished == (60, 10, None)
            connection.execute(
                "SELECT status FROM complete_job_v2(%s,%s,%s::jsonb)",
                (JOB_ID, claimed[1], '{"bounded":true}'),
            )

            experiment = {
                "experiment_reference": "tourism-hook-a-b",
                "hypothesis": "A concrete opening increases qualified messages",
                "control_definition": {"hook": "generic"},
                "variants": [{"name": "A"}, {"name": "B"}],
                "changed_variable": "opening_hook",
                "sample_size": 200,
                "social_metrics": {"views": 10000},
                "conversion_metrics": {"inbound_messages": 20},
                "cost_minor": 2500,
                "cost_currency": "RUB",
                "confirmed_result": True,
                "conclusion": "Variant B improved qualified inbound messages",
                "outcome": "winner",
                "limitations": ["single market", "short observation window"],
                "confidence": 0.8,
                "decision": "Retest in a second market before promotion",
                "language": "en",
                "geo": "RU",
            }
            learned = connection.execute(
                """
                SELECT cost_minor, cost_currency, confirmed_result, confidence
                FROM record_experiment_learning_v4(
                    %s,%s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    EXPERIMENT_ID,
                    EXPERIMENT_SOURCE_ID,
                    EXPERIMENT_ITEM_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(experiment),
                ),
            ).fetchone()
            assert learned[0:3] == (2500, "RUB", True)
            assert float(learned[3]) == pytest.approx(0.8)
            assert connection.execute(
                "SELECT scope, knowledge_type FROM knowledge_items WHERE id=%s",
                (EXPERIMENT_ITEM_ID,),
            ).fetchone() == ("PROJECT", "OBSERVATION")

            assert connection.execute(
                """
                SELECT scheduled_count
                FROM schedule_due_learning_runs_v4(
                    '2026-07-26T12:00:00+00:00',100
                )
                """
            ).fetchone() == (1,)
            assert connection.execute(
                """
                SELECT scheduled_count
                FROM schedule_due_learning_runs_v4(
                    '2026-07-26T12:05:00+00:00',100
                )
                """
            ).fetchone() == (0,)
        finally:
            connection.execute("RESET ROLE")

        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
        connection.rollback()
        connection.execute(
            """
            TRUNCATE workspace_learning_settings, knowledge_relations,
                knowledge_conflicts, knowledge_snapshots, research_queue,
                learning_runs, experiment_learning_events, knowledge_items,
                knowledge_sources CASCADE
            """
        )
        connection.execute(
            """
            DELETE FROM job_attempts
            WHERE job_id IN (
                SELECT id FROM jobs WHERE job_type='project_brain.nightly'
            )
            """
        )
        connection.execute(
            "DELETE FROM jobs WHERE job_type='project_brain.nightly'"
        )
        rollback = ROLLBACK.read_text(encoding="utf-8")
        connection.execute(rollback)
        connection.execute(rollback)
        assert connection.execute(
            "SELECT to_regclass('public.knowledge_items')"
        ).fetchone() == (None,)
