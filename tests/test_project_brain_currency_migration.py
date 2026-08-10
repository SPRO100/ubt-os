from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from ubt_os.api.project_brain_contracts import LearningSettingsRequest
from tests.test_server_tasks_durable_jobs_migration import (
    OWNER_ID,
    PROJECT_ID,
    WORKSPACE_ID,
    _create_domain,
    _prepare_database,
)

ROOT = Path(__file__).resolve().parents[1]
PREREQUISITE = ROOT / "deploy" / "19_project_brain.sql"
MIGRATION = ROOT / "deploy" / "31_project_brain_currency_codes.sql"
ROLLBACK = ROOT / "deploy" / "31_project_brain_currency_codes.rollback.sql"
ORCHESTRATOR_MIGRATION = ROOT / "deploy" / "18_orchestrator_control_plane.sql"
EXPERIMENT_ID = "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa"
EXPERIMENT_SOURCE_ID = "bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb"
EXPERIMENT_ITEM_ID = "cccccccc-3333-4333-8333-cccccccccccc"
LEARNING_RUN_IDS = (
    "dddddddd-4444-4444-8444-dddddddddddd",
    "eeeeeeee-5555-4555-8555-eeeeeeeeeeee",
)
LEARNING_JOB_IDS = (
    "ffffffff-6666-4666-8666-ffffffffffff",
    "11111111-7777-4777-8777-111111111111",
)


def test_project_brain_currency_migration_is_guarded_and_shared_contract_aligned() -> None:
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")

    for table, column in (
        ("workspace_learning_settings", "currency"),
        ("learning_runs", "currency"),
        ("experiment_learning_events", "cost_currency"),
    ):
        assert f"ALTER TABLE {table}" in migration
        assert f"ALTER COLUMN {column} TYPE VARCHAR(12)" in migration
        assert f"ALTER COLUMN {column} TYPE CHAR(3)" in rollback
    assert "^[A-Z0-9]{3,12}$" in migration
    assert "record_experiment_learning_v4" in migration
    assert "pg_get_functiondef" in migration
    assert "pg_get_functiondef" in rollback
    assert "extended currency code" in rollback


@pytest.mark.parametrize("currency", ["USDT", "USD", "RUB"])
def test_project_brain_learning_settings_accepts_base_currency_codes(currency: str) -> None:
    settings = LearningSettingsRequest(
        max_seconds=60,
        max_cost_minor=100,
        currency=currency,
    )
    assert settings.currency == currency


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_project_brain_currency_migration_accepts_usdt_and_guarded_rollback() -> None:
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        connection.execute(ORCHESTRATOR_MIGRATION.read_text(encoding="utf-8"))
        connection.execute(PREREQUISITE.read_text(encoding="utf-8"))
        connection.execute(MIGRATION.read_text(encoding="utf-8"))
        connection.execute(MIGRATION.read_text(encoding="utf-8"))
        connection.execute("SET ROLE service_role")
        try:
            for table, column in (
                ("workspace_learning_settings", "currency"),
                ("learning_runs", "currency"),
                ("experiment_learning_events", "cost_currency"),
            ):
                assert connection.execute(
                    "SELECT character_maximum_length FROM information_schema.columns "
                    "WHERE table_schema='public' AND table_name=%s AND column_name=%s",
                    (table, column),
                ).fetchone() == (12,)

            connection.execute(
                """
                INSERT INTO workspace_learning_settings
                    (workspace_id, max_cost_minor, currency, updated_by_auth_user_id)
                VALUES (%s, 1000, 'USDT', %s)
                """,
                (WORKSPACE_ID, OWNER_ID),
            )
            assert connection.execute(
                "SELECT currency FROM workspace_learning_settings WHERE workspace_id=%s",
                (WORKSPACE_ID,),
            ).fetchone() == ("USDT",)

            for job_id, run_id, currency, suffix in zip(
                LEARNING_JOB_IDS,
                LEARNING_RUN_IDS,
                ("USD", "RUB"),
                ("usd", "rub"),
            ):
                connection.execute(
                    """
                    INSERT INTO jobs (
                        id, workspace_id, project_id, job_type, payload,
                        status, idempotency_key
                    )
                    VALUES (%s, %s, %s, 'project_brain.currency-test',
                            '{}'::jsonb, 'queued', %s)
                    """,
                    (job_id, WORKSPACE_ID, PROJECT_ID, f"currency-{suffix}-test"),
                )
                connection.execute(
                    """
                    INSERT INTO learning_runs (
                        id, workspace_id, project_id, job_id, run_kind, status,
                        scheduled_for, time_cap_seconds, cost_cap_minor,
                        currency, created_by_type, created_by_id
                    )
                    VALUES (%s, %s, %s, %s, 'manual', 'scheduled', NOW(),
                            60, 100, %s, 'user', %s)
                    """,
                    (run_id, WORKSPACE_ID, PROJECT_ID, job_id, currency, OWNER_ID),
                )
            assert connection.execute(
                "SELECT currency FROM learning_runs WHERE workspace_id=%s ORDER BY currency",
                (WORKSPACE_ID,),
            ).fetchall() == [("RUB",), ("USD",)]

            experiment = connection.execute(
                """
                SELECT cost_currency
                FROM record_experiment_learning_v4(%s,%s,%s,%s,%s,%s,%s::jsonb)
                """,
                (
                    EXPERIMENT_ID,
                    EXPERIMENT_SOURCE_ID,
                    EXPERIMENT_ITEM_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "experiment_reference": "project-brain-usdt-contract",
                            "hypothesis": "USDT is accepted by the Project Brain RPC",
                            "control_definition": {"baseline": "known"},
                            "variants": [{"name": "usdt", "value": "accepted"}],
                            "changed_variable": "cost_currency",
                            "sample_size": 1,
                            "social_metrics": {},
                            "conversion_metrics": {},
                            "cost_minor": 10,
                            "cost_currency": "USDT",
                            "confirmed_result": True,
                            "conclusion": "USDT accepted",
                            "outcome": "winner",
                            "limitations": [],
                            "confidence": 1,
                            "decision": "retain",
                        }
                    ),
                ),
            ).fetchone()
            assert experiment == ("USDT",)

            with pytest.raises(psycopg.Error, match="extended currency code"):
                connection.execute(ROLLBACK.read_text(encoding="utf-8"))
            connection.rollback()

            # experiment_learning_events, knowledge_items and knowledge_sources
            # are migration 19's own append-only tables (a BEFORE UPDATE OR
            # DELETE trigger unconditionally rejects both) -- by design, once
            # a USDT record lands there it can never be edited or deleted, only
            # TRUNCATEd (a fixture reset, not a code path migration 31 or real
            # usage relies on). DELETE would raise "is append-only" here.
            connection.execute(
                "TRUNCATE experiment_learning_events, knowledge_items, knowledge_sources CASCADE"
            )
            connection.execute(
                "DELETE FROM learning_runs WHERE id = ANY(%s::uuid[])",
                (list(LEARNING_RUN_IDS),),
            )
            connection.execute(
                "DELETE FROM jobs WHERE id = ANY(%s::uuid[])",
                (list(LEARNING_JOB_IDS),),
            )
            connection.execute(
                "DELETE FROM workspace_learning_settings WHERE workspace_id=%s",
                (WORKSPACE_ID,),
            )
            # The rollback's function_restore step does CREATE OR REPLACE
            # FUNCTION, which service_role (least-privilege, no schema-level
            # CREATE on public -- matching real RLS grants) cannot run;
            # migrations/rollbacks are always applied by the privileged
            # connection role, never the app role, so drop back to it here.
            connection.execute("RESET ROLE")
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
            assert connection.execute(
                "SELECT character_maximum_length FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='workspace_learning_settings' "
                "AND column_name='currency'",
            ).fetchone() == (3,)
            connection.execute("SET ROLE service_role")

            with pytest.raises(psycopg.Error, match="experiment learning values are invalid"):
                connection.execute(
                    """
                    SELECT cost_currency
                    FROM record_experiment_learning_v4(%s,%s,%s,%s,%s,%s,%s::jsonb)
                    """,
                    (
                        EXPERIMENT_ID,
                        EXPERIMENT_SOURCE_ID,
                        EXPERIMENT_ITEM_ID,
                        WORKSPACE_ID,
                        PROJECT_ID,
                        OWNER_ID,
                        json.dumps(
                            {
                                "control_definition": {},
                                "variants": [],
                                "social_metrics": {},
                                "conversion_metrics": {},
                                "limitations": [],
                                "outcome": "winner",
                                "cost_minor": 10,
                                "cost_currency": "USDT",
                                "confidence": 1,
                                "decision": "rollback check",
                            }
                        ),
                    ),
                )
            connection.rollback()
        finally:
            connection.execute("RESET ROLE")
            connection.execute(
                "DROP TABLE IF EXISTS experiment_learning_events, learning_runs, "
                "knowledge_conflicts, knowledge_relations, knowledge_snapshots, "
                "research_queue, knowledge_items, knowledge_sources, "
                "workspace_learning_settings CASCADE"
            )
