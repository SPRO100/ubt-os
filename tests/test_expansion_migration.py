"""Static and PostgreSQL gates for Phase 10 controlled expansion."""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from decimal import Decimal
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
DEPENDENCIES = tuple(
    ROOT / "deploy" / name
    for name in (
        "18_orchestrator_control_plane.sql",
        "19_project_brain.sql",
        "20_content_v3.sql",
        "21_publication_fleet.sql",
        "22_attribution_economics.sql",
        "23_telegram_dashboard_reporting.sql",
        "24_white_pilot_canaries.sql",
    )
)
MIGRATION = ROOT / "deploy" / "25_expansion_saas_hardening.sql"
ROLLBACK = ROOT / "deploy" / "25_expansion_saas_hardening.rollback.sql"

DOMAIN_ID = "a1000000-0000-4000-8000-000000000001"
HIGH_GROUP_ID = "a1000000-0000-4000-8000-000000000002"
HIGH_PROFILE_ID = "a1000000-0000-4000-8000-000000000003"
USAGE_EVENT_ID = "a1000000-0000-4000-8000-000000000004"
ASSESSMENT_ID = "a1000000-0000-4000-8000-000000000005"
NEW_ADMIN_ID = "a1000000-0000-4000-8000-000000000006"
NO_ACCESS_ID = "a1000000-0000-4000-8000-000000000007"
HIGH_DOMAIN_ID = "a1000000-0000-4000-8000-000000000008"


def _one(
    connection: object,
    sql: str,
    parameters: tuple[object, ...],
) -> tuple[object, ...]:
    row = connection.execute(sql, parameters).fetchone()  # type: ignore[attr-defined]
    assert row is not None
    return row


def test_expansion_migration_is_additive_bounded_and_default_closed():
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")

    for table in (
        "platform_capability_catalog",
        "workspace_platform_profiles",
        "domain_groups",
        "workspace_risk_profiles",
        "usage_meter_events",
        "tariff_catalog",
        "saas_hardening_assessments",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
        assert f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY" in migration
        assert table in rollback
    for function in (
        "manage_workspace_member_v10",
        "configure_workspace_platform_v10",
        "configure_domain_group_v10",
        "configure_risk_profile_v10",
        "record_usage_event_v10",
        "evaluate_saas_hardening_v10",
        "get_expansion_overview_v10",
    ):
        assert f"FUNCTION {function}" in migration

    for platform in (
        "threads",
        "twitter",
        "linkedin",
        "vk",
        "dzen",
        "rutube",
    ):
        assert f"'{platform}'" in migration
    for model in (
        "HYBRID",
        "USAGE_BASED",
        "LICENSE",
        "RENTAL",
        "DONATION",
    ):
        assert f"'{model}'" in migration

    assert "HIGH_RISK_PROFILE_APPROVED" in migration
    assert "account_farming" in migration
    assert "ban_circumvention" in migration
    assert "cloaking" in migration
    assert "NOT public_launch_allowed" in migration
    assert "CHECK (NOT billing_enabled)" in migration
    assert "'external_security_probe_required'" in migration
    assert "contains history" in rollback
    assert "DROP TABLE IF EXISTS campaigns" not in rollback
    assert "DROP TABLE IF EXISTS tracking_domains" not in rollback
    assert "DROP TABLE IF EXISTS workspace_members" not in rollback
    assert "DROP TABLE IF EXISTS white_pilot_profiles" not in rollback


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_expansion_staff_metering_risk_rls_and_rollback_guard():
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        for dependency in DEPENDENCIES:
            connection.execute(dependency.read_text(encoding="utf-8"))

        connection.execute("SET ROLE service_role")
        try:
            connection.execute(
                """
                INSERT INTO tracking_domains (
                    id, workspace_id, group_key, hostname, risk_class,
                    status, tls_verified, created_by_auth_user_id
                ) VALUES (
                    %s,%s,'white-main','white-main.example.com',
                    'white_general','active',TRUE,%s
                )
                """,
                (DOMAIN_ID, WORKSPACE_ID, OWNER_ID),
            )
            connection.execute(
                """
                INSERT INTO usage_quotas (
                    workspace_id, quota_key, limit_value, period
                ) VALUES (%s,'publications.monthly',10,'monthly')
                """,
                (WORKSPACE_ID,),
            )
        finally:
            connection.execute("RESET ROLE")

        sql = MIGRATION.read_text(encoding="utf-8")
        connection.execute(sql)
        connection.execute(sql)

        connection.execute("SET ROLE service_role")
        try:
            assert connection.execute(
                """
                SELECT count(*), count(*) FILTER (
                    WHERE maturity = 'STABLE'
                )
                FROM platform_capability_catalog
                """
            ).fetchone() == (12, 0)
            assert connection.execute(
                """
                SELECT count(*), bool_and(NOT billing_enabled)
                FROM tariff_catalog
                """
            ).fetchone() == (3, True)
            assert connection.execute(
                """
                SELECT risk_class, status, derived_from_existing
                FROM domain_groups
                WHERE workspace_id=%s AND group_key='white-main'
                """,
                (WORKSPACE_ID,),
            ).fetchone() == ("white_general", "active", True)
            adopted_group = _one(
                connection,
                """
                SELECT group_key, version, derived_from_existing
                FROM configure_domain_group_v10(
                    gen_random_uuid(),%s,%s,1,%s::jsonb
                )
                """,
                (
                    WORKSPACE_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "group_key": "white-main",
                            "risk_class": "white_general",
                            "ownership_mode": "workspace",
                            "status": "active",
                            "custom_hostname_required": False,
                        }
                    ),
                ),
            )
            assert adopted_group == ("white-main", 2, False)

            staff = _one(
                connection,
                """
                SELECT role_key, status
                FROM manage_workspace_member_v10(
                    %s,%s,%s,'admin','active',NULL
                )
                """,
                (WORKSPACE_ID, OWNER_ID, OUTSIDER_ID),
            )
            assert staff == ("admin", "active")

            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    """
                    SELECT * FROM manage_workspace_member_v10(
                        %s,%s,%s,'viewer','active',NULL
                    )
                    """,
                    (WORKSPACE_ID, OWNER_ID, OWNER_ID),
                )
            connection.rollback()
            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    """
                    SELECT * FROM manage_workspace_member_v10(
                        %s,%s,%s,'admin','active',NULL
                    )
                    """,
                    (WORKSPACE_ID, OUTSIDER_ID, NEW_ADMIN_ID),
                )
            connection.rollback()

            platform = _one(
                connection,
                """
                SELECT platform_key, rollout_mode, daily_publication_cap
                FROM configure_workspace_platform_v10(
                    %s,%s,'tiktok',NULL,%s::jsonb
                )
                """,
                (
                    WORKSPACE_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "rollout_mode": "canary",
                            "allowed_risk_classes": ["high_risk"],
                            "daily_publication_cap": 5,
                            "configuration": {"mode": "bounded"},
                        }
                    ),
                ),
            )
            assert platform == ("tiktok", "canary", 5)

            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    """
                    SELECT * FROM configure_workspace_platform_v10(
                        %s,%s,'threads',NULL,%s::jsonb
                    )
                    """,
                    (
                        WORKSPACE_ID,
                        OWNER_ID,
                        json.dumps(
                            {
                                "rollout_mode": "enabled",
                                "allowed_risk_classes": ["white_general"],
                                "daily_publication_cap": 1,
                                "configuration": {},
                            }
                        ),
                    ),
                )
            connection.rollback()

            group = _one(
                connection,
                """
                SELECT id, risk_class, status
                FROM configure_domain_group_v10(
                    %s,%s,%s,NULL,%s::jsonb
                )
                """,
                (
                    HIGH_GROUP_ID,
                    WORKSPACE_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "group_key": "high-risk-main",
                            "risk_class": "high_risk",
                            "ownership_mode": "workspace",
                            "status": "active",
                            "custom_hostname_required": False,
                        }
                    ),
                ),
            )
            assert group == (UUID(HIGH_GROUP_ID), "high_risk", "active")

            connection.execute(
                """
                INSERT INTO tracking_domains (
                    id, workspace_id, group_key, hostname, risk_class,
                    status, tls_verified, created_by_auth_user_id
                ) VALUES (
                    %s,%s,'high-risk-main','high-risk.example.com',
                    'high_risk','active',TRUE,%s
                )
                """,
                (HIGH_DOMAIN_ID, WORKSPACE_ID, OWNER_ID),
            )

            profile = _one(
                connection,
                """
                SELECT id, autonomy_ceiling, max_daily_publications, status
                FROM configure_risk_profile_v10(
                    %s,%s,%s,NULL,'HIGH_RISK_PROFILE_APPROVED',%s::jsonb
                )
                """,
                (
                    HIGH_PROFILE_ID,
                    WORKSPACE_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "profile_key": "bounded-high-risk",
                            "title": "Bounded high-risk",
                            "risk_class": "high_risk",
                            "domain_group_id": HIGH_GROUP_ID,
                            "allowed_platforms": ["tiktok"],
                            "autonomy_ceiling": "L1_APPROVED_RUNBOOK",
                            "manual_approval_required": True,
                            "max_daily_publications": 5,
                            "prohibited_actions": [
                                "account_farming",
                                "ban_circumvention",
                                "cloaking",
                            ],
                            "status": "canary",
                        }
                    ),
                ),
            )
            assert profile == (
                UUID(HIGH_PROFILE_ID),
                "L1_APPROVED_RUNBOOK",
                5,
                "canary",
            )

            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    """
                    INSERT INTO tracking_domains (
                        id, workspace_id, group_key, hostname, risk_class,
                        status, tls_verified, created_by_auth_user_id
                    ) VALUES (
                        gen_random_uuid(),%s,'high-risk-main',
                        'mixed-risk.example.com','white_general',
                        'active',TRUE,%s
                    )
                    """,
                    (WORKSPACE_ID, OWNER_ID),
                )
            connection.rollback()

            usage_payload = {
                "metric_key": "publications.monthly",
                "quantity": "2.000000",
                "unit": "publication",
                "source_type": "publication",
                "source_reference_hash": "a" * 64,
                "occurred_at": datetime.now(UTC).isoformat(),
                "metadata": {"adapter": "tiktok"},
            }
            usage = _one(
                connection,
                """
                SELECT id, quantity, source_reference_hash
                FROM record_usage_event_v10(
                    %s,%s,%s,'service','meter.worker',
                    'usage.monthly.001',%s::jsonb
                )
                """,
                (
                    USAGE_EVENT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    json.dumps(usage_payload),
                ),
            )
            duplicate = _one(
                connection,
                """
                SELECT id, quantity
                FROM record_usage_event_v10(
                    %s,%s,%s,'service','meter.worker',
                    'usage.monthly.001',%s::jsonb
                )
                """,
                (
                    USAGE_EVENT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    json.dumps(usage_payload),
                ),
            )
            assert usage == (
                UUID(USAGE_EVENT_ID),
                Decimal("2.000000"),
                "a" * 64,
            )
            assert duplicate == (
                UUID(USAGE_EVENT_ID),
                Decimal("2.000000"),
            )
            assert connection.execute(
                "SELECT count(*) FROM usage_meter_events"
            ).fetchone() == (1,)

            assessment = _one(
                connection,
                """
                SELECT status, public_launch_allowed,
                       'external_security_probe_required'=ANY(blockers)
                FROM evaluate_saas_hardening_v10(
                    %s,%s,%s,'saas.assessment.001'
                )
                """,
                (ASSESSMENT_ID, WORKSPACE_ID, OWNER_ID),
            )
            assert assessment == ("blocked", False, True)

            overview = _one(
                connection,
                "SELECT overview FROM get_expansion_overview_v10(%s,%s)",
                (WORKSPACE_ID, OWNER_ID),
            )[0]
            assert overview["public_saas_launch_allowed"] is False
            assert len(overview["platform_catalog"]) == 12
            assert len(overview["tariff_previews"]) == 3
            assert len(overview["members"]) == 2
            assert overview["members"][0]["workspace_id"] == WORKSPACE_ID
            quota = overview["usage"]["quotas"][0]
            assert quota["quota_key"] == "publications.monthly"
            assert Decimal(str(quota["used_value"])) == Decimal("2.000000")
            assert Decimal(str(quota["remaining_value"])) == Decimal("8.000000")

            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    """
                    UPDATE usage_meter_events
                    SET quantity=3 WHERE id=%s
                    """,
                    (USAGE_EVENT_ID,),
                )
            connection.rollback()
        finally:
            connection.execute("RESET ROLE")

        connection.execute("SET ROLE authenticated")
        try:
            connection.execute(
                "SELECT set_config('request.jwt.claim.sub', %s, false)",
                (OWNER_ID,),
            )
            assert connection.execute(
                "SELECT count(*) FROM workspace_risk_profiles"
            ).fetchone() == (1,)

            connection.execute(
                "SELECT set_config('request.jwt.claim.sub', %s, false)",
                (NO_ACCESS_ID,),
            )
            assert connection.execute(
                "SELECT count(*) FROM workspace_risk_profiles"
            ).fetchone() == (0,)
            assert connection.execute(
                "SELECT count(*) FROM usage_meter_events"
            ).fetchone() == (0,)
            assert connection.execute(
                "SELECT count(*) FROM platform_capability_catalog"
            ).fetchone() == (12,)
        finally:
            connection.execute("RESET ROLE")

        connection.execute("SET ROLE anon")
        try:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute(
                    "SELECT count(*) FROM platform_capability_catalog"
                )
            connection.rollback()
        finally:
            connection.execute("RESET ROLE")

        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
        connection.rollback()
