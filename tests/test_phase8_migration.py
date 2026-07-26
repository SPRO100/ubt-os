"""Static and PostgreSQL gates for Telegram V2, reports and Dashboard V3."""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from tests.test_server_tasks_durable_jobs_migration import (
    OUTSIDER_ID,
    OWNER_ID,
    PROJECT_ID,
    WORKSPACE_ID,
    _create_domain,
    _prepare_database,
)

ROOT = Path(__file__).resolve().parents[1]
SECURITY_MIGRATION = ROOT / "deploy" / "15_security_audit_telegram_identity.sql"
DEPENDENCIES = tuple(
    ROOT / "deploy" / name
    for name in (
        "18_orchestrator_control_plane.sql",
        "19_project_brain.sql",
        "20_content_v3.sql",
        "21_publication_fleet.sql",
        "22_attribution_economics.sql",
    )
)
MIGRATION = ROOT / "deploy" / "23_telegram_dashboard_reporting.sql"
ROLLBACK = ROOT / "deploy" / "23_telegram_dashboard_reporting.rollback.sql"

TELEGRAM_USER_ID = 123456789
THREAD_ID = "81000000-0000-4000-8000-000000000001"
IDEA_THREAD_ID = "81000000-0000-4000-8000-000000000002"
INTERACTION_ID = "81000000-0000-4000-8000-000000000003"
MESSAGE_INTERACTION_ID = "81000000-0000-4000-8000-000000000004"
MESSAGE_ID = "81000000-0000-4000-8000-000000000005"
IDEA_INTERACTION_ID = "81000000-0000-4000-8000-000000000006"
REPORT_ID = "82000000-0000-4000-8000-000000000001"
REPORT_JOB_ID = "82000000-0000-4000-8000-000000000002"
ALERT_ID = "83000000-0000-4000-8000-000000000001"

TABLES = (
    "telegram_contexts",
    "telegram_interactions",
    "telegram_confirmations",
    "reports",
    "report_deliveries",
    "integration_health",
)


def _one(
    connection: object,
    sql: str,
    parameters: tuple[object, ...],
) -> tuple[object, ...]:
    row = connection.execute(sql, parameters).fetchone()  # type: ignore[attr-defined]
    assert row is not None
    return row


def test_phase8_migration_is_additive_context_safe_and_guarded():
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")

    for table in TABLES:
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
        assert table in rollback
    for function in (
        "switch_telegram_context_v8",
        "append_telegram_message_v8",
        "create_telegram_confirmation_v8",
        "confirm_telegram_action_v8",
        "open_alert_v8",
        "transition_alert_v8",
        "schedule_report_v8",
        "generate_report_v8",
        "get_today_v8",
        "get_project_360_v8",
    ):
        assert f"FUNCTION {function}" in migration
    assert "Context captured atomically with canonical message" in migration
    assert "context_changed" in migration
    assert "FOR UPDATE OF candidate SKIP LOCKED" in migration
    assert "attribution_unknown" in migration
    assert "sample_sufficient" in migration
    assert "FORCE ROW LEVEL SECURITY" in migration
    assert "contains history" in rollback
    assert "DROP TABLE IF EXISTS alerts" not in rollback
    assert "DROP TABLE IF EXISTS conversation_messages" not in rollback


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_phase8_context_report_dashboard_rls_and_rollback_guard():
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        connection.execute(SECURITY_MIGRATION.read_text(encoding="utf-8"))
        _create_domain(connection)
        for dependency in DEPENDENCIES:
            connection.execute(dependency.read_text(encoding="utf-8"))
        sql = MIGRATION.read_text(encoding="utf-8")
        connection.execute(sql)
        connection.execute(sql)

        connection.execute("SET ROLE service_role")
        try:
            connection.execute(
                """
                INSERT INTO telegram_identity_bindings (
                    telegram_user_id, auth_user_id
                ) VALUES (%s, %s)
                """,
                (TELEGRAM_USER_ID, OWNER_ID),
            )
            context = _one(
                connection,
                """
                SELECT context FROM switch_telegram_context_v8(
                    %s,%s,%s,%s,%s,%s,%s,%s,%s
                )
                """,
                (
                    INTERACTION_ID,
                    THREAD_ID,
                    TELEGRAM_USER_ID,
                    TELEGRAM_USER_ID,
                    1,
                    100,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    "a" * 64,
                ),
            )[0]
            assert context["project_id"] == PROJECT_ID
            assert context["context_version"] == 1

            message = _one(
                connection,
                """
                SELECT result FROM append_telegram_message_v8(
                    %s,%s,%s,%s,%s,%s,%s,%s
                )
                """,
                (
                    MESSAGE_INTERACTION_ID,
                    MESSAGE_ID,
                    TELEGRAM_USER_ID,
                    TELEGRAM_USER_ID,
                    2,
                    101,
                    "Keep this in the selected project",
                    "b" * 64,
                ),
            )[0]
            assert message["project_id"] == PROJECT_ID

            idea_context = _one(
                connection,
                """
                SELECT context FROM switch_telegram_context_v8(
                    %s,%s,%s,%s,%s,%s,%s,%s,%s
                )
                """,
                (
                    IDEA_INTERACTION_ID,
                    IDEA_THREAD_ID,
                    TELEGRAM_USER_ID,
                    TELEGRAM_USER_ID,
                    3,
                    102,
                    WORKSPACE_ID,
                    None,
                    "c" * 64,
                ),
            )[0]
            assert idea_context["project_id"] is None
            assert idea_context["context_version"] == 2
            captured = _one(
                connection,
                """
                SELECT project_id, thread_id, context_version
                FROM telegram_interactions WHERE update_id=101
                """,
                (),
            )
            assert captured == (UUID(PROJECT_ID), UUID(THREAD_ID), 1)

            period_end = datetime.now(UTC)
            period_start = period_end - timedelta(days=1)
            scheduled = _one(
                connection,
                """
                SELECT id, status FROM schedule_report_v8(
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    REPORT_ID,
                    REPORT_JOB_ID,
                    None,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    "daily",
                    period_start,
                    period_end,
                    "UTC",
                    "dashboard",
                    "phase8-report-idempotency",
                    json.dumps({}),
                ),
            )
            assert scheduled == (UUID(REPORT_ID), "queued")
            claimed = _one(
                connection,
                """
                SELECT id, lease_token FROM claim_job_v2(%s,60,%s)
                """,
                ("phase8-report-worker", "reporting.generate"),
            )
            generated = _one(
                connection,
                """
                SELECT id, status, confidence, payload->'quality'
                FROM generate_report_v8(%s,%s,%s)
                """,
                (
                    claimed[0],
                    claimed[1],
                    "phase8-report-worker",
                ),
            )
            assert generated[0:3] == (
                UUID(REPORT_ID),
                "generated",
                "low",
            )
            assert generated[3]["sample_sufficient"] is False
            assert generated[3]["attribution_unknown"] == 0

            alert = _one(
                connection,
                """
                SELECT id, cause, recommended_action, version
                FROM open_alert_v8(
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    ALERT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    "warning",
                    "budget",
                    "project",
                    PROJECT_ID,
                    "budget_threshold",
                    "Budget threshold reached",
                    "Daily spend reached the configured threshold",
                    "Review spend and pause the campaign if needed",
                    "budget-threshold:phase8",
                    json.dumps({"threshold_percent": 90}),
                ),
            )
            assert alert == (
                UUID(ALERT_ID),
                "Daily spend reached the configured threshold",
                "Review spend and pause the campaign if needed",
                1,
            )
            transitioned = _one(
                connection,
                """
                SELECT status, version FROM transition_alert_v8(
                    %s,%s,%s,1,%s
                )
                """,
                (
                    ALERT_ID,
                    WORKSPACE_ID,
                    OWNER_ID,
                    "acknowledged",
                ),
            )
            assert transitioned == ("acknowledged", 2)

            today = _one(
                connection,
                "SELECT snapshot FROM get_today_v8(%s,%s)",
                (WORKSPACE_ID, OWNER_ID),
            )[0]
            assert today["budget_alerts"] == 1
            assert today["alerts"][0]["cause"]
            project = _one(
                connection,
                "SELECT snapshot FROM get_project_360_v8(%s,%s,%s)",
                (WORKSPACE_ID, PROJECT_ID, OWNER_ID),
            )[0]
            assert project["project"]["id"] == PROJECT_ID
            assert project["reports"][0]["id"] == REPORT_ID
        finally:
            connection.execute("RESET ROLE")

        connection.execute("SET ROLE authenticated")
        try:
            connection.execute(
                "SELECT set_config('request.jwt.claim.sub', %s, false)",
                (OUTSIDER_ID,),
            )
            assert connection.execute(
                "SELECT count(*) FROM reports"
            ).fetchone() == (0,)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute("SELECT count(*) FROM telegram_interactions")
        finally:
            connection.execute("RESET ROLE")

        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
        connection.rollback()
