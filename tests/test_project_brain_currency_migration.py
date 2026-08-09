from __future__ import annotations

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

            with pytest.raises(psycopg.Error, match="extended currency code"):
                connection.execute(ROLLBACK.read_text(encoding="utf-8"))

            connection.execute(
                "DELETE FROM workspace_learning_settings WHERE workspace_id=%s",
                (WORKSPACE_ID,),
            )
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
            assert connection.execute(
                "SELECT character_maximum_length FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='workspace_learning_settings' "
                "AND column_name='currency'",
            ).fetchone() == (3,)
        finally:
            connection.execute("RESET ROLE")
            connection.execute(
                "DROP TABLE IF EXISTS experiment_learning_events, learning_runs, "
                "knowledge_conflicts, knowledge_relations, knowledge_snapshots, "
                "research_queue, knowledge_items, knowledge_sources, "
                "workspace_learning_settings CASCADE"
            )
