"""Static and PostgreSQL end-to-end gates for Phase 9 white pilots."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest

from tests.test_publication_migration import (
    EDITION_ID,
    MASTER_ID,
    REVISION_ID,
    VARIANT_ID,
    _seed_content,
)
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
    )
)
MIGRATION = ROOT / "deploy" / "24_white_pilot_canaries.sql"
ROLLBACK = ROOT / "deploy" / "24_white_pilot_canaries.rollback.sql"
STOP_RULE_MIGRATION = ROOT / "deploy" / "29_white_pilot_stop_rules.sql"
STOP_RULE_ROLLBACK = ROOT / "deploy" / "29_white_pilot_stop_rules.rollback.sql"
TEST_MARKING_MIGRATION = ROOT / "deploy" / "30_white_pilot_test_marking.sql"
TEST_MARKING_ROLLBACK = ROOT / "deploy" / "30_white_pilot_test_marking.rollback.sql"

AUTO_PROJECT_ID = "90000000-0000-4000-8000-000000000002"
DOMAIN_ID = "90000000-0000-4000-8000-000000000003"
BACKUP_ID = "90000000-0000-4000-8000-000000000004"

PILOTS = (
    {
        "name": "tourism",
        "project_id": PROJECT_ID,
        "market_id": "91000000-0000-4000-8000-000000000001",
        "campaign_id": "91000000-0000-4000-8000-000000000002",
        "connection_id": "91000000-0000-4000-8000-000000000003",
        "account_id": "91000000-0000-4000-8000-000000000004",
        "slot_id": "91000000-0000-4000-8000-000000000005",
        "publication_id": "91000000-0000-4000-8000-000000000006",
        "post_id": "91000000-0000-4000-8000-000000000007",
        "definition_id": "91000000-0000-4000-8000-000000000008",
        "link_id": "91000000-0000-4000-8000-000000000009",
        "click_id": "91000000-0000-4000-8000-000000000010",
        "profile_id": "91000000-0000-4000-8000-000000000011",
        "lead_id": "91000000-0000-4000-8000-000000000012",
        "unknown_lead_id": "91000000-0000-4000-8000-000000000019",
        "cost_id": "91000000-0000-4000-8000-000000000013",
        "daily_id": "91000000-0000-4000-8000-000000000014",
        "daily_job_id": "91000000-0000-4000-8000-000000000015",
        "weekly_id": "91000000-0000-4000-8000-000000000016",
        "weekly_job_id": "91000000-0000-4000-8000-000000000017",
        "run_id": "91000000-0000-4000-8000-000000000018",
        "event": "INBOUND_MESSAGE_RECEIVED",
        "pilot_type": "tourism",
        "feedback_key": "quality_feedback_enabled",
    },
    {
        "name": "korea-auto",
        "project_id": AUTO_PROJECT_ID,
        "market_id": "92000000-0000-4000-8000-000000000001",
        "campaign_id": "92000000-0000-4000-8000-000000000002",
        "connection_id": "92000000-0000-4000-8000-000000000003",
        "account_id": "92000000-0000-4000-8000-000000000004",
        "slot_id": "92000000-0000-4000-8000-000000000005",
        "publication_id": "92000000-0000-4000-8000-000000000006",
        "post_id": "92000000-0000-4000-8000-000000000007",
        "definition_id": "92000000-0000-4000-8000-000000000008",
        "link_id": "92000000-0000-4000-8000-000000000009",
        "click_id": "92000000-0000-4000-8000-000000000010",
        "profile_id": "92000000-0000-4000-8000-000000000011",
        "lead_id": "92000000-0000-4000-8000-000000000012",
        "unknown_lead_id": "92000000-0000-4000-8000-000000000019",
        "cost_id": "92000000-0000-4000-8000-000000000013",
        "daily_id": "92000000-0000-4000-8000-000000000014",
        "daily_job_id": "92000000-0000-4000-8000-000000000015",
        "weekly_id": "92000000-0000-4000-8000-000000000016",
        "weekly_job_id": "92000000-0000-4000-8000-000000000017",
        "run_id": "92000000-0000-4000-8000-000000000018",
        "event": "APPLICATION_RECEIVED",
        "pilot_type": "korea_auto",
        "feedback_key": "deal_status_enabled",
    },
)


def _one(
    connection: object,
    sql: str,
    parameters: tuple[object, ...],
) -> tuple[object, ...]:
    row = connection.execute(sql, parameters).fetchone()  # type: ignore[attr-defined]
    assert row is not None
    return row


def test_white_pilot_migration_is_additive_evidence_based_and_guarded():
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")

    for table in (
        "white_pilot_profiles",
        "backup_restore_rehearsals",
        "white_pilot_canary_runs",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
        assert table in rollback
    for function in (
        "configure_white_pilot_v9",
        "ingest_white_pilot_lead_v9",
        "record_backup_restore_rehearsal_v9",
        "enhance_white_pilot_report_v9",
        "evaluate_white_pilot_v9",
        "get_white_pilot_program_gate_v9",
    ):
        assert f"FUNCTION {function}" in migration
    assert "INBOUND_MESSAGE_RECEIVED" in migration
    assert "APPLICATION_RECEIVED" in migration
    assert "content_publication_lead" in migration
    assert "attribution_coverage_reported" in migration
    assert "cost_per_lead_by_currency" in migration
    assert "tenant_rls_verified" in migration
    assert "member.role_key" in migration
    assert "member.role IN" not in migration
    assert "event.created_at >= selected_profile.created_at" in migration
    assert "FORCE ROW LEVEL SECURITY" in migration
    assert "contains history" in rollback
    assert "DROP TABLE IF EXISTS lead_events" not in rollback
    assert "DROP TABLE IF EXISTS reports" not in rollback


def _insert_project_market_campaign(
    connection: object,
    pilot: dict[str, str],
) -> None:
    if pilot["project_id"] == PROJECT_ID:
        connection.execute(
            "UPDATE projects SET status='active' WHERE id=%s",
            (PROJECT_ID,),
        )
    else:
        connection.execute(
            """
            INSERT INTO projects (
                id, workspace_id, slug, name, description, status,
                created_by_auth_user_id
            ) VALUES (%s,%s,%s,%s,%s,'active',%s)
            """,
            (
                pilot["project_id"],
                WORKSPACE_ID,
                "korea-auto",
                "Авто из Кореи",
                "White application pilot",
                OWNER_ID,
            ),
        )
    connection.execute(
        """
        INSERT INTO markets (
            id, workspace_id, project_id, name, geo_country_codes,
            languages, timezone, local_policy, status
        ) VALUES (%s,%s,%s,%s,%s,%s,'Europe/Moscow','{}','active')
        """,
        (
            pilot["market_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            f"{pilot['name']}-market",
            ["RU"],
            ["ru"],
        ),
    )
    connection.execute(
        """
        INSERT INTO campaigns (
            id, workspace_id, project_id, market_id,
            monetization_model_key, name, objective,
            primary_conversion_key, conversion_schema,
            budget_minor, budget_currency, status
        ) VALUES (
            %s,%s,%s,%s,'DIRECT_LEAD',%s,%s,%s,%s::jsonb,100000,'RUB','active'
        )
        """,
        (
            pilot["campaign_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            pilot["market_id"],
            f"{pilot['name']} canary",
            "Validated direct lead",
            pilot["event"],
            json.dumps({"required": ["external_event_id"]}),
        ),
    )


def _insert_confirmed_publication(
    connection: object,
    pilot: dict[str, str],
    now: datetime,
) -> None:
    connection.execute(
        """
        INSERT INTO platform_connections (
            id, workspace_id, project_id, platform, adapter_key,
            external_connection_ref, capabilities, maturity,
            operational_status, token_status, created_by_auth_user_id
        ) VALUES (
            %s,%s,%s,'tiktok','fixture.canary',%s,
            '{"idempotent_publish":true,"asynchronous_confirmation":true}',
            'CANARY','connected','valid',%s
        )
        """,
        (
            pilot["connection_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            f"{pilot['name']}-connection",
            OWNER_ID,
        ),
    )
    connection.execute(
        """
        INSERT INTO fleet_accounts (
            id, workspace_id, project_id, connection_id, platform,
            external_account_id, display_name, market_id, account_mode,
            risk_class, status, timezone, reuse_policy,
            created_by_auth_user_id
        ) VALUES (
            %s,%s,%s,%s,'tiktok',%s,%s,%s,'THEMATIC_PAGE',
            'white','active','Europe/Moscow','ACCOUNT_EDITION_REQUIRED',%s
        )
        """,
        (
            pilot["account_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            pilot["connection_id"],
            f"{pilot['name']}-account",
            f"{pilot['name']} account",
            pilot["market_id"],
            OWNER_ID,
        ),
    )
    connection.execute(
        """
        INSERT INTO calendar_slots (
            id, workspace_id, project_id, account_id, platform,
            slot_kind, requested_for, scheduled_for, local_date,
            timezone, status, constraints_snapshot,
            created_by_auth_user_id
        ) VALUES (
            %s,%s,%s,%s,'tiktok','manual',%s,%s,%s,
            'Europe/Moscow','consumed','{}',%s
        )
        """,
        (
            pilot["slot_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            pilot["account_id"],
            now,
            now,
            now.date(),
            OWNER_ID,
        ),
    )
    connection.execute(
        """
        INSERT INTO publication_jobs (
            id, workspace_id, project_id, account_id, connection_id,
            calendar_slot_id, master_creative_id, revision_id,
            platform_variant_id, account_edition_id, platform, state,
            content_snapshot, policy_snapshot, idempotency_key,
            remote_idempotency_key, confirmed_platform_post_id,
            scheduled_for, published_at, created_by_auth_user_id
        ) VALUES (
            %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'tiktok','published',
            '{"caption":"white pilot"}','{"decision":"allow"}',
            %s,%s,%s,%s,%s,%s
        )
        """,
        (
            pilot["publication_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            pilot["account_id"],
            pilot["connection_id"],
            pilot["slot_id"],
            MASTER_ID,
            REVISION_ID,
            VARIANT_ID,
            EDITION_ID,
            f"{pilot['name']}.publication",
            f"{pilot['name']}.remote",
            f"real-{pilot['name']}-post",
            now,
            now,
            OWNER_ID,
        ),
    )
    connection.execute(
        """
        INSERT INTO platform_posts (
            id, workspace_id, project_id, publication_job_id,
            account_id, connection_id, platform, external_post_id,
            post_url, status, confirmation_snapshot, confirmed_at
        ) VALUES (
            %s,%s,%s,%s,%s,%s,'tiktok',%s,%s,
            'published','{"status":"published"}',%s
        )
        """,
        (
            pilot["post_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            pilot["publication_id"],
            pilot["account_id"],
            pilot["connection_id"],
            f"real-{pilot['name']}-post",
            f"https://social.example/{pilot['name']}",
            now,
        ),
    )


def _create_tracking_and_profile(
    connection: object,
    pilot: dict[str, str],
    now: datetime,
) -> None:
    _one(
        connection,
        """
        SELECT id FROM create_conversion_definition_v7(
            %s,%s,%s,%s,%s::jsonb
        )
        """,
        (
            pilot["definition_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            OWNER_ID,
            json.dumps(
                {
                    "campaign_id": pilot["campaign_id"],
                    "event_key": pilot["event"],
                    "display_name": f"{pilot['name']} primary lead",
                    "validation_schema": {"required": ["external_event_id"]},
                    "is_primary": True,
                    "is_monetary": False,
                }
            ),
        ),
    )
    _one(
        connection,
        """
        SELECT id FROM create_tracking_link_v7(
            %s,%s,%s,%s,%s::jsonb
        )
        """,
        (
            pilot["link_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            OWNER_ID,
            json.dumps(
                {
                    "domain_id": DOMAIN_ID,
                    "market_id": pilot["market_id"],
                    "campaign_id": pilot["campaign_id"],
                    "publication_job_id": pilot["publication_id"],
                    "slug": pilot["name"],
                    "destination_url": (
                        f"https://landing.example/{pilot['name']}"
                    ),
                    "risk_class": "white_general",
                    "status": "active",
                    "attribution_window_days": 30,
                    "allowed_subids": ["keyword"],
                    "max_clicks_per_minute": 120,
                }
            ),
        ),
    )
    digest = hashlib.sha256(pilot["name"].encode()).hexdigest()
    click = _one(
        connection,
        """
        SELECT click_id, qualified
        FROM record_tracking_click_v7(
            %s,%s,%s,%s,%s,%s,%s,
            %s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb
        )
        """,
        (
            pilot["click_id"],
            "white.example.com",
            pilot["name"],
            now,
            digest,
            None,
            hashlib.sha256(f"dedupe-{pilot['name']}".encode()).hexdigest(),
            json.dumps(
                {"is_test": False, "is_bot": False, "is_internal": False}
            ),
            json.dumps({"utm_source": "canary"}),
            json.dumps({"platform": "fixture"}),
            json.dumps({"privacy_schema": "hmac-v1"}),
        ),
    )
    assert click == (UUID(pilot["click_id"]), True)
    profile_payload: dict[str, object] = {
        "pilot_type": pilot["pilot_type"],
        "market_id": pilot["market_id"],
        "campaign_id": pilot["campaign_id"],
        "conversion_definition_id": pilot["definition_id"],
        "tracking_link_id": pilot["link_id"],
        "default_currency": "RUB",
        "quality_feedback_enabled": False,
        "deal_status_enabled": False,
        "status": "canary",
    }
    profile_payload[pilot["feedback_key"]] = True
    _one(
        connection,
        """
        SELECT id FROM configure_white_pilot_v9(
            %s,%s,%s,%s,NULL,%s::jsonb
        )
        """,
        (
            pilot["profile_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            OWNER_ID,
            json.dumps(profile_payload),
        ),
    )


def _capture_lead_cost_and_reports(
    connection: object,
    pilot: dict[str, str],
    now: datetime,
) -> None:
    lead = _one(
        connection,
        """
        SELECT id, event_type, status, attribution_status
        FROM ingest_white_pilot_lead_v9(
            %s,%s,%s,'adapter','pilot.form',%s,%s::jsonb
        )
        """,
        (
            pilot["lead_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            f"{pilot['name']}.lead.1",
            json.dumps(
                {
                    "campaign_id": pilot["campaign_id"],
                    "definition_id": pilot["definition_id"],
                    "click_id": pilot["click_id"],
                    "external_event_id": f"{pilot['name']}-lead-1",
                    "adapter_type": "form",
                    "event_type": pilot["event"],
                    "status": "received",
                    "contact_reference_hash": hashlib.sha256(
                        f"contact-{pilot['name']}".encode()
                    ).hexdigest(),
                    "occurred_at": now.isoformat(),
                    "metadata": {"canary": True},
                }
            ),
        ),
    )
    assert lead == (
        UUID(pilot["lead_id"]),
        pilot["event"],
        "received",
        "attributed",
    )
    unknown_lead = _one(
        connection,
        """
        SELECT id, attribution_status
        FROM ingest_white_pilot_lead_v9(
            %s,%s,%s,'adapter','pilot.telegram',%s,%s::jsonb
        )
        """,
        (
            pilot["unknown_lead_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            f"{pilot['name']}.lead.unknown",
            json.dumps(
                {
                    "campaign_id": pilot["campaign_id"],
                    "definition_id": pilot["definition_id"],
                    "external_event_id": f"{pilot['name']}-lead-unknown",
                    "adapter_type": "telegram",
                    "event_type": pilot["event"],
                    "status": "received",
                    "contact_reference_hash": hashlib.sha256(
                        f"unknown-contact-{pilot['name']}".encode()
                    ).hexdigest(),
                    "occurred_at": now.isoformat(),
                    "metadata": {"generic_dm": True},
                }
            ),
        ),
    )
    assert unknown_lead == (
        UUID(pilot["unknown_lead_id"]),
        "attribution_unknown",
    )
    _one(
        connection,
        """
        SELECT id FROM record_cost_event_v7(
            %s,%s,%s,%s,%s,%s::jsonb
        )
        """,
        (
            pilot["cost_id"],
            WORKSPACE_ID,
            pilot["project_id"],
            OWNER_ID,
            f"{pilot['name']}.cost.1",
            json.dumps(
                {
                    "operation": "pilot.content",
                    "units": "1",
                    "unit": "campaign",
                    "amount": "1200",
                    "currency": "RUB",
                    "exchange_rate_snapshot": {
                        "base_currency": "RUB",
                        "rate": 1,
                    },
                    "base_amount": "1200",
                    "base_currency": "RUB",
                    "status": "incurred",
                    "event_kind": "source",
                    "occurred_at": now.isoformat(),
                    "metadata": {"pilot": pilot["pilot_type"]},
                }
            ),
        ),
    )
    for report_type, report_id, job_id, days in (
        ("daily", pilot["daily_id"], pilot["daily_job_id"], 1),
        ("weekly", pilot["weekly_id"], pilot["weekly_job_id"], 7),
    ):
        _one(
            connection,
            """
            SELECT id FROM schedule_report_v8(
                %s,%s,NULL,%s,%s,%s,%s,%s,%s,'UTC',
                'dashboard',%s,%s::jsonb
            )
            """,
            (
                report_id,
                job_id,
                WORKSPACE_ID,
                pilot["project_id"],
                OWNER_ID,
                report_type,
                now - timedelta(days=days),
                now + timedelta(minutes=5),
                f"{pilot['name']}.{report_type}.report",
                json.dumps({}),
            ),
        )
        claimed = _one(
            connection,
            "SELECT id, lease_token FROM claim_job_v2(%s,60,%s)",
            (f"{pilot['name']}-report-worker", "reporting.generate"),
        )
        assert claimed[0] == UUID(job_id)
        generated = _one(
            connection,
            "SELECT id FROM generate_report_v8(%s,%s,%s)",
            (claimed[0], claimed[1], f"{pilot['name']}-report-worker"),
        )
        assert generated == (UUID(report_id),)
        enhanced = _one(
            connection,
            """
            SELECT
                id,
                payload->'direct_leads'->>'total',
                payload->'economics'->'cost_per_lead_by_currency'->>'RUB'
            FROM enhance_white_pilot_report_v9(%s)
            """,
            (report_id,),
        )
        assert enhanced == (UUID(report_id), "2", "600.000000")


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_two_white_pilots_e2e_gate_rls_and_rollback_guard():
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        for migration in DEPENDENCIES:
            connection.execute(migration.read_text(encoding="utf-8"))
        sql = MIGRATION.read_text(encoding="utf-8")
        connection.execute(sql)
        connection.execute(sql)

        connection.execute("SET ROLE service_role")
        try:
            _seed_content(connection)
            connection.execute(
                """
                INSERT INTO tracking_domains (
                    id, workspace_id, group_key, hostname, risk_class,
                    status, tls_verified, created_by_auth_user_id
                ) VALUES (
                    %s,%s,'white-pilots','white.example.com',
                    'white_general','active',TRUE,%s
                )
                """,
                (DOMAIN_ID, WORKSPACE_ID, OWNER_ID),
            )
            for pilot in PILOTS:
                now = datetime.now(UTC)
                _insert_project_market_campaign(connection, pilot)
                _insert_confirmed_publication(connection, pilot, now)
                _create_tracking_and_profile(connection, pilot, now)
                _capture_lead_cost_and_reports(connection, pilot, now)

            rehearsal_started = datetime.now(UTC) - timedelta(minutes=5)
            rehearsal = _one(
                connection,
                """
                SELECT id, status FROM record_backup_restore_rehearsal_v9(
                    %s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    BACKUP_ID,
                    WORKSPACE_ID,
                    OWNER_ID,
                    "phase9.backup.rehearsal",
                    json.dumps(
                        {
                            "backup_reference": (
                                "archive://phase9/verified-backup.dump"
                            ),
                            "backup_sha256": "a" * 64,
                            "source_schema_version": 24,
                            "restored_schema_version": 24,
                            "rpo_seconds": 120,
                            "rto_seconds": 240,
                            "verification": {
                                "artifact_checksum_verified": True,
                                "independent_restore_target": True,
                                "schema_version_verified": True,
                                "row_counts_verified": True,
                                "tenant_rls_verified": True,
                                "source_untouched": True,
                            },
                            "status": "passed",
                            "started_at": rehearsal_started.isoformat(),
                            "completed_at": datetime.now(UTC).isoformat(),
                        }
                    ),
                ),
            )
            assert rehearsal == (UUID(BACKUP_ID), "passed")

            for pilot in PILOTS:
                run = _one(
                    connection,
                    """
                    SELECT
                        status, total_leads, attributed_leads,
                        attribution_unknown, attribution_coverage,
                        costs_by_currency->>'RUB',
                        cost_per_lead_by_currency->>'RUB',
                        checks->>'content_publication_lead',
                        checks->>'backup_restore_rehearsal'
                    FROM evaluate_white_pilot_v9(%s,%s,%s,%s,%s)
                    """,
                    (
                        pilot["run_id"],
                        WORKSPACE_ID,
                        pilot["project_id"],
                        OWNER_ID,
                        f"{pilot['name']}.canary.1",
                    ),
                )
                assert run == (
                    "passed",
                    2,
                    1,
                    1,
                    Decimal("0.500000"),
                    "1200.000000",
                    "600.000000",
                    "true",
                    "true",
                )

            gate = _one(
                connection,
                "SELECT gate FROM get_white_pilot_program_gate_v9(%s,%s)",
                (WORKSPACE_ID, OWNER_ID),
            )[0]
            assert gate["tourism_canary_passed"] is True
            assert gate["korea_auto_canary_passed"] is True
            assert gate["two_end_to_end_canaries"] is True

            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    """
                    UPDATE white_pilot_canary_runs
                    SET status='failed' WHERE id=%s
                    """,
                    (PILOTS[0]["run_id"],),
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
                "SELECT count(*) FROM white_pilot_profiles"
            ).fetchone() == (0,)
            assert connection.execute(
                "SELECT count(*) FROM white_pilot_canary_runs"
            ).fetchone() == (0,)
        finally:
            connection.execute("RESET ROLE")

        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
        connection.rollback()


def test_postgres_configure_white_pilot_rejects_a_cross_project_campaign():
    """C8/C9 E1 acceptance criterion 2: cross-project data is rejected.

    The end-to-end gate above proves two pilots in different projects can
    each configure their own profile and that RLS keeps an outsider from
    seeing either. Neither of those is the same claim as this one: that
    `configure_white_pilot_v9` itself refuses to let one project's profile
    be configured against *another* project's campaign/market/definition/
    link. Isolation here was previously implied by the composite foreign
    keys and the function's own project-matching checks, never directly
    attempted.
    """
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        for migration in DEPENDENCIES:
            connection.execute(migration.read_text(encoding="utf-8"))
        connection.execute(MIGRATION.read_text(encoding="utf-8"))

        connection.execute("SET ROLE service_role")
        try:
            _seed_content(connection)
            connection.execute(
                """
                INSERT INTO tracking_domains (
                    id, workspace_id, group_key, hostname, risk_class,
                    status, tls_verified, created_by_auth_user_id
                ) VALUES (
                    %s,%s,'white-pilots','white.example.com',
                    'white_general','active',TRUE,%s
                )
                """,
                (DOMAIN_ID, WORKSPACE_ID, OWNER_ID),
            )
            for pilot in PILOTS:
                now = datetime.now(UTC)
                _insert_project_market_campaign(connection, pilot)
                _insert_confirmed_publication(connection, pilot, now)
                _create_tracking_and_profile(connection, pilot, now)

            tourism, korea_auto = PILOTS
            assert tourism["project_id"] != korea_auto["project_id"]

            forged_payload = {
                "pilot_type": tourism["pilot_type"],
                # Every one of these four belongs to korea_auto's project,
                # not tourism's — the exact shape a forged or buggy client
                # request could take.
                "market_id": korea_auto["market_id"],
                "campaign_id": korea_auto["campaign_id"],
                "conversion_definition_id": korea_auto["definition_id"],
                "tracking_link_id": korea_auto["link_id"],
                "default_currency": "RUB",
                "status": "canary",
            }
            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    """
                    SELECT id FROM configure_white_pilot_v9(
                        %s,%s,%s,%s,NULL,%s::jsonb
                    )
                    """,
                    (
                        "90000000-0000-4000-8000-000000000099",
                        WORKSPACE_ID,
                        tourism["project_id"],
                        OWNER_ID,
                        json.dumps(forged_payload),
                    ),
                )
            connection.rollback()

            # The forged attempt must not have created or altered anything:
            # tourism's own, correctly-scoped profile is still exactly what
            # `_create_tracking_and_profile` configured for it above.
            assert connection.execute(
                "SELECT count(*) FROM white_pilot_profiles WHERE project_id = %s",
                (tourism["project_id"],),
            ).fetchone() == (1,)
            still_tourism_campaign = connection.execute(
                "SELECT campaign_id FROM white_pilot_profiles WHERE project_id = %s",
                (tourism["project_id"],),
            ).fetchone()
            assert still_tourism_campaign == (UUID(tourism["campaign_id"]),)
        finally:
            connection.execute("RESET ROLE")


def test_stop_rule_migration_never_computes_a_budget_verdict():
    """Static gate: the follow-up migration stays read-only and does not
    invent a scale bridge between minor-unit budgets and decimal spend."""
    migration = STOP_RULE_MIGRATION.read_text(encoding="utf-8")
    rollback = STOP_RULE_ROLLBACK.read_text(encoding="utf-8")

    # No comparison of spend against budget_minor anywhere in the function
    # body — only the explanatory comment mentions the words at all.
    assert ">= selected_campaign.budget_minor" not in migration
    assert "<= selected_campaign.budget_minor" not in migration
    assert "UPDATE white_pilot_profiles" not in migration
    assert "DROP FUNCTION IF EXISTS get_white_pilot_stop_rule_status_v9" in rollback


def test_postgres_stop_rule_status_reports_spend_and_observation_window():
    """The function reports raw numbers rather than a computed verdict.

    `campaigns.budget_minor` is 100000 (integer minor units) in this
    fixture; the recorded cost event is 1200.000000 RUB. Comparing those
    two numbers directly, without knowing the intended minor-unit scale,
    would silently misread a pilot that is actually over budget as
    comfortably under it — exactly the failure mode this function's
    docstring in the migration explains why it refuses to do.
    """
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        for migration in DEPENDENCIES:
            connection.execute(migration.read_text(encoding="utf-8"))
        connection.execute(MIGRATION.read_text(encoding="utf-8"))
        connection.execute(STOP_RULE_MIGRATION.read_text(encoding="utf-8"))
        connection.execute(STOP_RULE_MIGRATION.read_text(encoding="utf-8"))

        connection.execute("SET ROLE service_role")
        try:
            _seed_content(connection)
            connection.execute(
                """
                INSERT INTO tracking_domains (
                    id, workspace_id, group_key, hostname, risk_class,
                    status, tls_verified, created_by_auth_user_id
                ) VALUES (
                    %s,%s,'white-pilots','white.example.com',
                    'white_general','active',TRUE,%s
                )
                """,
                (DOMAIN_ID, WORKSPACE_ID, OWNER_ID),
            )
            pilot = PILOTS[0]
            now = datetime.now(UTC)
            _insert_project_market_campaign(connection, pilot)
            _insert_confirmed_publication(connection, pilot, now)
            _create_tracking_and_profile(connection, pilot, now)
            _capture_lead_cost_and_reports(connection, pilot, now)

            status = _one(
                connection,
                """
                SELECT
                    profile_id, budget_minor, budget_currency,
                    spend_by_currency->>'RUB', observation_window_days,
                    days_since_start, observation_window_status
                FROM get_white_pilot_stop_rule_status_v9(%s,%s,%s)
                """,
                (WORKSPACE_ID, pilot["project_id"], OWNER_ID),
            )
            assert status == (
                UUID(pilot["profile_id"]),
                100000,
                "RUB",
                "1200.000000",
                14,
                0,
                "in_window",
            )

            # A pilot old enough to have crossed the fixed window reports
            # window_elapsed — proving both branches, not just the fresh one.
            connection.execute(
                "UPDATE white_pilot_profiles SET created_at = %s WHERE id = %s",
                (now - timedelta(days=20), pilot["profile_id"]),
            )
            aged_status = _one(
                connection,
                """
                SELECT days_since_start, observation_window_status
                FROM get_white_pilot_stop_rule_status_v9(%s,%s,%s)
                """,
                (WORKSPACE_ID, pilot["project_id"], OWNER_ID),
            )
            assert aged_status == (20, "window_elapsed")

            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    "SELECT * FROM get_white_pilot_stop_rule_status_v9(%s,%s,%s)",
                    (WORKSPACE_ID, PILOTS[1]["project_id"], OWNER_ID),
                )
            connection.rollback()
        finally:
            connection.execute("RESET ROLE")

        # The stop-rule function is stateless, so its own rollback never
        # needs to guard against existing history — unlike the main
        # migration's rollback, which must still refuse while the profile
        # row from this test remains.
        connection.execute(STOP_RULE_ROLLBACK.read_text(encoding="utf-8"))
        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
        connection.rollback()


def test_test_marking_migration_never_computes_a_budget_verdict():
    """Static gate: the test-marking migration only touches the two named
    functions and does not alter lead_events/click_events schema."""
    migration = TEST_MARKING_MIGRATION.read_text(encoding="utf-8")
    assert "ALTER TABLE" not in migration
    assert "CREATE TABLE" not in migration
    assert migration.count("CREATE OR REPLACE FUNCTION") == 2
    assert "ingest_white_pilot_lead_v9" in migration
    assert "evaluate_white_pilot_v9" in migration


def test_postgres_a_test_marked_click_no_longer_inflates_a_white_pilots_total_leads():
    """C8/C9 E1 acceptance criterion 3, closed: a lead ingested against an
    is_test click no longer counts toward the pilot's own total_leads.

    Same scenario ARL-0106/#103 proved as a gap: a real lead plus one
    unknown-attribution lead from the base fixture (total_leads=2), then a
    third lead submitted against an is_test:true click. Before migration 30
    that third lead pushed total_leads to 3. After it, total_leads stays at
    2 — the test lead is excluded, not merely uncounted by accident: its
    attribution_status is still 'attribution_unknown' (attribution itself
    is unchanged), but evaluate_white_pilot_v9's own count now excludes it
    specifically because of the metadata this migration adds, verified
    directly below.
    """
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        for migration in DEPENDENCIES:
            connection.execute(migration.read_text(encoding="utf-8"))
        connection.execute(MIGRATION.read_text(encoding="utf-8"))
        connection.execute(TEST_MARKING_MIGRATION.read_text(encoding="utf-8"))
        connection.execute(TEST_MARKING_MIGRATION.read_text(encoding="utf-8"))

        connection.execute("SET ROLE service_role")
        try:
            _seed_content(connection)
            connection.execute(
                """
                INSERT INTO tracking_domains (
                    id, workspace_id, group_key, hostname, risk_class,
                    status, tls_verified, created_by_auth_user_id
                ) VALUES (
                    %s,%s,'white-pilots','white.example.com',
                    'white_general','active',TRUE,%s
                )
                """,
                (DOMAIN_ID, WORKSPACE_ID, OWNER_ID),
            )
            pilot = PILOTS[0]
            now = datetime.now(UTC)
            _insert_project_market_campaign(connection, pilot)
            _insert_confirmed_publication(connection, pilot, now)
            _create_tracking_and_profile(connection, pilot, now)
            _capture_lead_cost_and_reports(connection, pilot, now)

            before_run_id = "91000000-0000-4000-8000-000000000021"
            before = _one(
                connection,
                "SELECT total_leads, attribution_unknown FROM evaluate_white_pilot_v9(%s,%s,%s,%s,%s)",
                (before_run_id, WORKSPACE_ID, pilot["project_id"], OWNER_ID, f"{pilot['name']}.probe.before"),
            )
            assert before == (2, 1)

            test_click_id = "91000000-0000-4000-8000-000000000022"
            test_click = _one(
                connection,
                """
                SELECT click_id, qualified
                FROM record_tracking_click_v7(
                    %s,%s,%s,%s,%s,%s,%s,
                    %s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb
                )
                """,
                (
                    test_click_id,
                    "white.example.com",
                    pilot["name"],
                    now,
                    hashlib.sha256(f"{pilot['name']}-test-click".encode()).hexdigest(),
                    None,
                    hashlib.sha256(f"dedupe-{pilot['name']}-test-click".encode()).hexdigest(),
                    json.dumps({"is_test": True, "is_bot": False, "is_internal": False}),
                    json.dumps({"utm_source": "qa"}),
                    json.dumps({"platform": "fixture"}),
                    json.dumps({"privacy_schema": "hmac-v1"}),
                ),
            )
            assert test_click == (UUID(test_click_id), False)

            test_lead_id = "91000000-0000-4000-8000-000000000023"
            test_lead = _one(
                connection,
                """
                SELECT id, attribution_status, click_id, metadata->>'is_test'
                FROM ingest_white_pilot_lead_v9(
                    %s,%s,%s,'adapter','pilot.form',%s,%s::jsonb
                )
                """,
                (
                    test_lead_id,
                    WORKSPACE_ID,
                    pilot["project_id"],
                    f"{pilot['name']}.lead.test-click",
                    json.dumps(
                        {
                            "campaign_id": pilot["campaign_id"],
                            "definition_id": pilot["definition_id"],
                            "click_id": test_click_id,
                            "external_event_id": f"{pilot['name']}-lead-test-click",
                            "adapter_type": "form",
                            "event_type": pilot["event"],
                            "status": "received",
                            "contact_reference_hash": hashlib.sha256(
                                f"contact-{pilot['name']}-test".encode()
                            ).hexdigest(),
                            "occurred_at": now.isoformat(),
                            "metadata": {"canary": True},
                        }
                    ),
                ),
            )
            # Attribution itself is unchanged (still attribution_unknown,
            # still click_id NULL) — only the pilot's own KPI count changed.
            # The lead's own metadata now records why it should be excluded.
            assert test_lead == (UUID(test_lead_id), "attribution_unknown", None, "true")

            after_run_id = "91000000-0000-4000-8000-000000000024"
            after = _one(
                connection,
                "SELECT total_leads, attribution_unknown FROM evaluate_white_pilot_v9(%s,%s,%s,%s,%s)",
                (after_run_id, WORKSPACE_ID, pilot["project_id"], OWNER_ID, f"{pilot['name']}.probe.after"),
            )
            # Fixed: the test-marked click's lead is no longer counted.
            assert after == before

            # A lead with no click at all still defaults to not-test and is
            # still counted — this migration only affects leads that trace
            # back to a click this system itself marked as a test.
            direct_lead_id = "91000000-0000-4000-8000-000000000025"
            direct_lead = _one(
                connection,
                """
                SELECT metadata->>'is_test'
                FROM ingest_white_pilot_lead_v9(
                    %s,%s,%s,'adapter','pilot.form',%s,%s::jsonb
                )
                """,
                (
                    direct_lead_id,
                    WORKSPACE_ID,
                    pilot["project_id"],
                    f"{pilot['name']}.lead.direct",
                    json.dumps(
                        {
                            "campaign_id": pilot["campaign_id"],
                            "definition_id": pilot["definition_id"],
                            "external_event_id": f"{pilot['name']}-lead-direct",
                            "adapter_type": "form",
                            "event_type": pilot["event"],
                            "status": "received",
                            "contact_reference_hash": hashlib.sha256(
                                f"contact-{pilot['name']}-direct".encode()
                            ).hexdigest(),
                            "occurred_at": now.isoformat(),
                            "metadata": {},
                        }
                    ),
                ),
            )
            assert direct_lead == ("false",)
            final_run_id = "91000000-0000-4000-8000-000000000026"
            final = _one(
                connection,
                "SELECT total_leads FROM evaluate_white_pilot_v9(%s,%s,%s,%s,%s)",
                (final_run_id, WORKSPACE_ID, pilot["project_id"], OWNER_ID, f"{pilot['name']}.probe.final"),
            )
            assert final == (3,)
        finally:
            connection.execute("RESET ROLE")

        connection.execute(TEST_MARKING_ROLLBACK.read_text(encoding="utf-8"))
