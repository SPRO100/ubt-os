"""Static and PostgreSQL gates for Phase 7 attribution and economics."""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from tests.test_publication_migration import REVISION_ID, _seed_content
from tests.test_server_tasks_durable_jobs_migration import (
    OUTSIDER_ID,
    OWNER_ID,
    PROJECT_ID,
    WORKSPACE_ID,
    _create_domain,
    _prepare_database,
)

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = tuple(
    ROOT / "deploy" / name
    for name in (
        "18_orchestrator_control_plane.sql",
        "19_project_brain.sql",
        "20_content_v3.sql",
        "21_publication_fleet.sql",
    )
)
MIGRATION = ROOT / "deploy" / "22_attribution_economics.sql"
ROLLBACK = ROOT / "deploy" / "22_attribution_economics.rollback.sql"

DOMAIN_ID = "70000000-0000-4000-8000-000000000001"
LINK_ID = "70000000-0000-4000-8000-000000000002"
CLICK_ID = "70000000-0000-4000-8000-000000000003"
DEFINITION_ID = "70000000-0000-4000-8000-000000000004"
PENDING_ID = "70000000-0000-4000-8000-000000000005"
PENDING_ATTRIBUTION_ID = "70000000-0000-4000-8000-000000000006"
PENDING_PAYOUT_ID = "70000000-0000-4000-8000-000000000007"
PAID_ID = "70000000-0000-4000-8000-000000000008"
PAID_ATTRIBUTION_ID = "70000000-0000-4000-8000-000000000009"
PAID_PAYOUT_ID = "70000000-0000-4000-8000-000000000010"
REVERSED_ID = "70000000-0000-4000-8000-000000000011"
REVERSED_ATTRIBUTION_ID = "70000000-0000-4000-8000-000000000012"
REVERSED_PAYOUT_ID = "70000000-0000-4000-8000-000000000013"
LEAD_ID = "70000000-0000-4000-8000-000000000014"
PROVIDER_ID = "70000000-0000-4000-8000-000000000015"
COST_ID = "70000000-0000-4000-8000-000000000016"
SNAPSHOT_ID = "70000000-0000-4000-8000-000000000017"

TABLES = (
    "tracking_domains",
    "tracking_links",
    "tracking_rate_buckets",
    "click_events",
    "conversion_event_definitions",
    "conversion_events",
    "attribution_results",
    "payout_events",
    "lead_events",
    "provider_catalog",
    "provider_benchmarks",
    "exchange_rates",
    "cost_events",
    "project_economics_snapshots",
)


def _one(
    connection: object,
    sql: str,
    parameters: tuple[object, ...],
) -> tuple[object, ...]:
    row = connection.execute(sql, parameters).fetchone()  # type: ignore[attr-defined]
    assert row is not None
    return row


def test_attribution_migration_is_additive_private_and_tracker_independent():
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")

    for table in TABLES:
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
        assert table in rollback
    for function in (
        "record_tracking_click_v7",
        "ingest_conversion_v7",
        "ingest_lead_v7",
        "record_cost_event_v7",
        "capture_project_economics_v7",
        "get_attribution_economics_report_v7",
    ):
        assert f"FUNCTION {function}" in migration
    assert "LAST_QUALIFIED_CLICK" in migration
    assert "attribution_unknown" in migration
    assert "source_conflict" in migration
    assert "fingerprint_hash CHAR(64)" in migration
    assert "raw_ip" not in migration
    assert "user_agent TEXT" not in migration
    assert "core_independent_of_external_tracker" in migration
    assert "FORCE ROW LEVEL SECURITY" in migration
    assert "contains history" in rollback
    assert "DROP TABLE IF EXISTS revenue_events" not in rollback
    assert "DROP TABLE IF EXISTS publications" not in rollback


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_attribution_lifecycle_costs_reports_rls_and_rollback_guard():
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        for migration in MIGRATIONS:
            connection.execute(migration.read_text(encoding="utf-8"))
        sql = MIGRATION.read_text(encoding="utf-8")
        connection.execute(sql)
        connection.execute(sql)

        connection.execute("SET ROLE service_role")
        try:
            _seed_content(connection)
            _one(
                connection,
                """
                SELECT id, status FROM create_tracking_domain_v7(
                    %s,%s,%s,%s::jsonb
                )
                """,
                (
                    DOMAIN_ID,
                    WORKSPACE_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "group_key": "white-general",
                            "hostname": "track.example.com",
                            "risk_class": "white_general",
                            "status": "active",
                            "tls_verified": True,
                        }
                    ),
                ),
            )
            _one(
                connection,
                """
                SELECT id, status FROM create_tracking_link_v7(
                    %s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    LINK_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "domain_id": DOMAIN_ID,
                            "revision_id": REVISION_ID,
                            "slug": "tour-offer",
                            "destination_url": "https://offer.example/tour",
                            "risk_class": "white_general",
                            "status": "active",
                            "attribution_window_days": 30,
                            "allowed_subids": ["subid"],
                            "max_clicks_per_minute": 1,
                        }
                    ),
                ),
            )
            click_time = datetime.now(UTC) - timedelta(minutes=1)
            click_args = (
                CLICK_ID,
                "track.example.com",
                "tour-offer",
                click_time,
                "a" * 64,
                "b" * 64,
                "c" * 64,
                json.dumps(
                    {
                        "is_test": False,
                        "is_bot": False,
                        "is_internal": False,
                    }
                ),
                json.dumps({"utm_source": "tiktok"}),
                json.dumps({"agent_family": "chrome"}),
                json.dumps({"privacy_schema": "hmac-v1"}),
            )
            click = _one(
                connection,
                """
                SELECT click_id, qualified, rate_limited, duplicate
                FROM record_tracking_click_v7(
                    %s,%s,%s,%s,%s,%s,%s,
                    %s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb
                )
                """,
                click_args,
            )
            duplicate = _one(
                connection,
                """
                SELECT click_id, qualified, rate_limited, duplicate
                FROM record_tracking_click_v7(
                    %s,%s,%s,%s,%s,%s,%s,
                    %s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb
                )
                """,
                click_args,
            )
            rate_limited = _one(
                connection,
                """
                SELECT click_id, qualified, rate_limited, duplicate
                FROM record_tracking_click_v7(
                    %s,%s,%s,%s,%s,%s,%s,
                    %s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb
                )
                """,
                (
                    "70000000-0000-4000-8000-000000000099",
                    *click_args[1:6],
                    "d" * 64,
                    *click_args[7:],
                ),
            )
            assert click == (UUID(CLICK_ID), True, False, False)
            assert duplicate == (UUID(CLICK_ID), True, False, True)
            assert rate_limited == (None, False, True, False)

            _one(
                connection,
                """
                SELECT id FROM create_conversion_definition_v7(
                    %s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    DEFINITION_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "event_key": "APPLICATION_RECEIVED",
                            "display_name": "Korea auto application",
                            "validation_schema": {
                                "required_fields": ["lead_id"]
                            },
                            "is_primary": True,
                            "is_monetary": True,
                            "default_currency": "RUB",
                        }
                    ),
                ),
            )
            occurred_at = datetime.now(UTC)

            def conversion(
                conversion_id: str,
                attribution_id: str,
                payout_id: str,
                key: str,
                status: str,
                supersedes_id: str | None,
            ) -> tuple[object, ...]:
                payload = {
                    "definition_id": DEFINITION_ID,
                    "external_event_id": "application-42",
                    "source_key": "canonical.s2s",
                    "click_id": CLICK_ID,
                    "event_key": "APPLICATION_RECEIVED",
                    "status": status,
                    "value_amount": "50000",
                    "currency": "RUB",
                    "occurred_at": occurred_at.isoformat(),
                    "ingestion_method": "signed_postback",
                    "event_data": {"lead_id": "privacy-safe-reference"},
                }
                if supersedes_id is not None:
                    payload["supersedes_id"] = supersedes_id
                return _one(
                    connection,
                    """
                    SELECT
                        conversion->>'id',
                        conversion->>'status',
                        attribution->>'attribution_status',
                        payout->>'direction'
                    FROM ingest_conversion_v7(
                        %s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb
                    )
                    """,
                    (
                        conversion_id,
                        attribution_id,
                        payout_id,
                        WORKSPACE_ID,
                        PROJECT_ID,
                        "adapter",
                        "canonical.s2s",
                        key,
                        json.dumps(payload),
                    ),
                )

            pending = conversion(
                PENDING_ID,
                PENDING_ATTRIBUTION_ID,
                PENDING_PAYOUT_ID,
                "conversion-pending-1",
                "pending",
                None,
            )
            replay = conversion(
                PENDING_ID,
                PENDING_ATTRIBUTION_ID,
                PENDING_PAYOUT_ID,
                "conversion-pending-1",
                "pending",
                None,
            )
            paid = conversion(
                PAID_ID,
                PAID_ATTRIBUTION_ID,
                PAID_PAYOUT_ID,
                "conversion-paid-1",
                "paid",
                PENDING_ID,
            )
            reversed_event = conversion(
                REVERSED_ID,
                REVERSED_ATTRIBUTION_ID,
                REVERSED_PAYOUT_ID,
                "conversion-reversed-1",
                "reversed",
                PAID_ID,
            )
            assert pending == replay == (
                PENDING_ID,
                "pending",
                "attributed",
                None,
            )
            assert paid == (PAID_ID, "paid", "attributed", "credit")
            assert reversed_event == (
                REVERSED_ID,
                "reversed",
                "attributed",
                "debit",
            )

            lead = _one(
                connection,
                """
                SELECT id, attribution_status FROM ingest_lead_v7(
                    %s,%s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    LEAD_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    "adapter",
                    "telegram.bot",
                    "direct-lead-event-1",
                    json.dumps(
                        {
                            "external_event_id": "telegram-message-1",
                            "adapter_type": "telegram",
                            "event_type": "INBOUND_MESSAGE_RECEIVED",
                            "status": "received",
                            "contact_reference_hash": "e" * 64,
                            "keyword_hash": "f" * 64,
                            "occurred_at": occurred_at.isoformat(),
                            "metadata": {"channel": "telegram"},
                        }
                    ),
                ),
            )
            assert lead == (UUID(LEAD_ID), "attribution_unknown")

            _one(
                connection,
                """
                SELECT id FROM create_provider_v7(
                    %s,%s,%s,%s::jsonb
                )
                """,
                (
                    PROVIDER_ID,
                    WORKSPACE_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "provider_key": "fixture.llm",
                            "category": "llm",
                            "display_name": "Fixture LLM",
                            "price_per_unit": "1",
                            "currency": "RUB",
                            "unit": "request",
                            "quality_score": "90",
                            "latency_ms": 100,
                            "success_rate": "0.99",
                            "supported_formats": ["json"],
                            "limits": {"max_units": 1000},
                            "health": "healthy",
                            "maturity": "STABLE",
                        }
                    ),
                ),
            )
            cost = _one(
                connection,
                """
                SELECT id, revision_id, amount FROM record_cost_event_v7(
                    %s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    COST_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    "creative-cost-event-1",
                    json.dumps(
                        {
                            "revision_id": REVISION_ID,
                            "provider_id": PROVIDER_ID,
                            "operation": "llm.generate",
                            "units": "100",
                            "unit": "request",
                            "amount": "100",
                            "currency": "RUB",
                            "exchange_rate_snapshot": {
                                "base_currency": "RUB",
                                "rate": 1,
                            },
                            "base_amount": "100",
                            "base_currency": "RUB",
                            "status": "incurred",
                            "event_kind": "source",
                            "occurred_at": occurred_at.isoformat(),
                            "metadata": {"lineage": "revision"},
                        }
                    ),
                ),
            )
            assert cost == (UUID(COST_ID), UUID(REVISION_ID), 100)

            period_start = occurred_at - timedelta(days=1)
            period_end = occurred_at + timedelta(days=1)
            report = _one(
                connection,
                """
                SELECT report FROM get_attribution_economics_report_v7(
                    %s,%s,%s,%s,%s,%s
                )
                """,
                (
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    period_start,
                    period_end,
                    "RUB",
                ),
            )[0]
            assert report["clicks"] == 1
            assert report["conversions"] == 1
            assert report["conversion_statuses"]["reversed"] == 1
            assert report["revenue"] == 0
            assert report["cost"] == 100
            assert report["net"] == -100
            assert report["creative_costs"][0]["revision_id"] == REVISION_ID
            assert report["core_independent_of_external_tracker"] is True

            snapshot = _one(
                connection,
                """
                SELECT id, revenue_amount, cost_amount, net_amount
                FROM capture_project_economics_v7(
                    %s,%s,%s,%s,%s,%s,%s
                )
                """,
                (
                    SNAPSHOT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    period_start,
                    period_end,
                    "RUB",
                ),
            )
            assert snapshot == (UUID(SNAPSHOT_ID), 0, 100, -100)

            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    "UPDATE conversion_events SET status='paid' WHERE id=%s",
                    (PENDING_ID,),
                )
            connection.rollback()
        finally:
            connection.execute("RESET ROLE")

        connection.execute("SET ROLE authenticated")
        try:
            connection.execute(
                "SELECT set_config('request.jwt.claim.sub', %s, false)",
                (OUTSIDER_ID,),
            )
            assert connection.execute(
                "SELECT count(*) FROM conversion_events"
            ).fetchone() == (0,)
            assert connection.execute(
                "SELECT count(*) FROM cost_events"
            ).fetchone() == (0,)
        finally:
            connection.execute("RESET ROLE")

        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
        connection.rollback()
