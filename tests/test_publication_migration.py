"""Static and PostgreSQL gates for canonical Publication Service Phase 6."""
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
ORCHESTRATOR_MIGRATION = ROOT / "deploy" / "18_orchestrator_control_plane.sql"
BRAIN_MIGRATION = ROOT / "deploy" / "19_project_brain.sql"
CONTENT_MIGRATION = ROOT / "deploy" / "20_content_v3.sql"
MIGRATION = ROOT / "deploy" / "21_publication_fleet.sql"
ROLLBACK = ROOT / "deploy" / "21_publication_fleet.rollback.sql"

BRAND_ID = "61000000-0000-4000-8000-000000000001"
PERSONA_ID = "61000000-0000-4000-8000-000000000002"
CLAIM_ID = "61000000-0000-4000-8000-000000000003"
EVIDENCE_ID = "61000000-0000-4000-8000-000000000004"
BLUEPRINT_ID = "61000000-0000-4000-8000-000000000005"
MASTER_ID = "61000000-0000-4000-8000-000000000006"
REVISION_ID = "61000000-0000-4000-8000-000000000007"
VARIANT_ID = "61000000-0000-4000-8000-000000000008"
EDITION_ID = "61000000-0000-4000-8000-000000000009"
CONNECTION_ID = "62000000-0000-4000-8000-000000000001"
ACCOUNT_ID = "62000000-0000-4000-8000-000000000002"
SLOT_ID = "62000000-0000-4000-8000-000000000003"
PUBLICATION_ID = "62000000-0000-4000-8000-000000000004"
JOB_ID = "62000000-0000-4000-8000-000000000005"
ATTEMPT_ID = "62000000-0000-4000-8000-000000000006"
POLL_ATTEMPT_ID = "62000000-0000-4000-8000-000000000007"
PLATFORM_POST_ROW_ID = "62000000-0000-4000-8000-000000000008"
FAILURE_SLOT_ID = "62000000-0000-4000-8000-000000000009"
FAILURE_PUBLICATION_ID = "62000000-0000-4000-8000-000000000010"
FAILURE_JOB_ID = "62000000-0000-4000-8000-000000000011"

PUBLICATION_TABLES = (
    "platform_connections",
    "fleet_accounts",
    "account_health_events",
    "calendar_slots",
    "publication_jobs",
    "publication_attempts",
    "platform_posts",
    "post_metric_snapshots",
    "alerts",
)


def test_publication_migration_is_additive_confirmed_and_guarded():
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")

    for table in PUBLICATION_TABLES:
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
        assert table in rollback
    for function in (
        "create_platform_connection_v6",
        "create_fleet_account_v6",
        "reserve_calendar_slot_v6",
        "create_publication_draft_v6",
        "approve_publication_v6",
        "claim_publication_job_v6",
        "defer_publication_job_v6",
        "confirm_publication_v6",
        "fail_publication_v6",
        "retry_publication_v6",
        "record_post_metrics_v6",
        "get_publication_job_v6",
    ):
        assert f"FUNCTION {function}" in migration
    assert "confirmed_platform_post_id IS NOT NULL" in migration
    assert "canary adapter must support idempotent publish" in migration
    assert "FOR UPDATE OF job SKIP LOCKED" in migration
    assert "account_auto_paused" in migration
    assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in migration
    assert "credential_reference" in migration
    assert "Legacy accounts/publications/direct_publish_*" in migration
    assert "contains history" in rollback
    assert "DROP TABLE IF EXISTS accounts" not in rollback
    assert "DROP TABLE IF EXISTS publications" not in rollback


def _one(
    connection: object,
    sql: str,
    parameters: tuple[object, ...],
) -> tuple[object, ...]:
    row = connection.execute(sql, parameters).fetchone()  # type: ignore[attr-defined]
    assert row is not None
    return row


def _seed_content(connection: object) -> None:
    calls: tuple[tuple[str, tuple[object, ...]], ...] = (
        (
            "SELECT id FROM create_brand_profile_v5(%s,%s,%s,%s,%s::jsonb)",
            (
                BRAND_ID,
                WORKSPACE_ID,
                PROJECT_ID,
                OWNER_ID,
                json.dumps(
                    {
                        "profile_key": "phase6_brand",
                        "name": "Phase 6 Brand",
                        "brand_rules": {"logo": "primary"},
                        "tone_of_voice": {"tone": "clear"},
                        "status": "active",
                    }
                ),
            ),
        ),
        (
            "SELECT id FROM create_persona_profile_v5(%s,%s,%s,%s,%s::jsonb)",
            (
                PERSONA_ID,
                WORKSPACE_ID,
                PROJECT_ID,
                OWNER_ID,
                json.dumps(
                    {
                        "profile_key": "phase6_guide",
                        "name": "Virtual guide",
                        "persona_rules": {"role": "travel guide"},
                        "tone_of_voice": {"tone": "helpful"},
                        "is_virtual": True,
                        "fictional_experience_allowed": False,
                        "required_disclosures": ["Virtual presenter"],
                        "status": "active",
                    }
                ),
            ),
        ),
        (
            "SELECT id FROM create_claim_v5(%s,%s,%s,%s,%s::jsonb)",
            (
                CLAIM_ID,
                WORKSPACE_ID,
                PROJECT_ID,
                OWNER_ID,
                json.dumps(
                    {
                        "claim_type": "FEATURE",
                        "claim_text": "Transfers are included",
                        "risk_level": "medium",
                        "required_disclosure": "Terms apply",
                        "allowed_scopes": ["PROJECT", "PLATFORM", "ACCOUNT"],
                        "status": "active",
                    }
                ),
            ),
        ),
        (
            "SELECT id FROM add_claim_evidence_v5(%s,%s,%s,%s,%s,%s::jsonb)",
            (
                EVIDENCE_ID,
                CLAIM_ID,
                WORKSPACE_ID,
                PROJECT_ID,
                OWNER_ID,
                json.dumps(
                    {
                        "source_type": "contract",
                        "source_reference": "contract://phase6-canary",
                        "title": "Tour contract",
                        "evidence_summary": "Transfer clause is active.",
                        "metadata": {"version": 1},
                        "status": "accepted",
                    }
                ),
            ),
        ),
        (
            "SELECT id FROM create_content_blueprint_v5(%s,%s,%s,%s,%s::jsonb)",
            (
                BLUEPRINT_ID,
                WORKSPACE_ID,
                PROJECT_ID,
                OWNER_ID,
                json.dumps(
                    {
                        "brand_profile_id": BRAND_ID,
                        "persona_profile_id": PERSONA_ID,
                        "business_objective": "Qualified tour leads",
                        "audience": {"segment": "families"},
                        "angle": "Simple transfer planning",
                        "hook_hypothesis": "Concrete benefits improve response",
                        "claim_ids": [CLAIM_ID],
                        "cta": "Request details",
                        "target_platforms": ["tiktok"],
                        "language": "en",
                        "geo": "RU",
                        "format": "short_video",
                        "experiment_definition": {"primary": "hook"},
                        "expected_cost_minor": 100,
                        "cost_currency": "RUB",
                    }
                ),
            ),
        ),
        (
            "SELECT id FROM create_master_creative_v5(%s,%s,%s,%s,%s,%s::jsonb)",
            (
                MASTER_ID,
                BLUEPRINT_ID,
                WORKSPACE_ID,
                PROJECT_ID,
                OWNER_ID,
                json.dumps(
                    {
                        "title": "Phase 6 transfer master",
                        "content_kind": "video",
                        "reuse_policy": "ACCOUNT_EDITION_REQUIRED",
                        "status": "active",
                    }
                ),
            ),
        ),
        (
            "SELECT id FROM append_creative_revision_v5(%s,%s,%s,%s,%s,%s::jsonb)",
            (
                REVISION_ID,
                MASTER_ID,
                WORKSPACE_ID,
                PROJECT_ID,
                OWNER_ID,
                json.dumps(
                    {
                        "copy_text": "Transfers are included for eligible bookings",
                        "media_references": [],
                        "destination_link": "https://example.com/tour",
                        "brand_profile_id": BRAND_ID,
                        "persona_profile_id": PERSONA_ID,
                        "claim_ids": [CLAIM_ID],
                        "generation_lineage": {
                            "provider": "fixture",
                            "model": "deterministic",
                            "prompt_hash": "a" * 32,
                        },
                        "generation_cost_minor": 25,
                        "cost_currency": "RUB",
                    }
                ),
            ),
        ),
        (
            "SELECT id FROM create_platform_variant_v5(%s,%s,%s,%s,%s,%s::jsonb)",
            (
                VARIANT_ID,
                REVISION_ID,
                WORKSPACE_ID,
                PROJECT_ID,
                OWNER_ID,
                json.dumps(
                    {
                        "platform": "tiktok",
                        "duration_seconds": 30,
                        "aspect_ratio": "9:16",
                        "safe_zones": {"bottom": 120},
                        "caption": "Transfers are included",
                        "cta": "Request details",
                        "disclosure": "Terms apply. Virtual presenter.",
                        "platform_constraints": {"max_seconds": 60},
                    }
                ),
            ),
        ),
        (
            "SELECT id FROM create_account_edition_v5(%s,%s,%s,%s,%s,%s::jsonb)",
            (
                EDITION_ID,
                VARIANT_ID,
                WORKSPACE_ID,
                PROJECT_ID,
                OWNER_ID,
                json.dumps(
                    {
                        "account_reference": "phase6-tiktok-account",
                        "changed_elements": ["hook"],
                        "edition_payload": {
                            "hook": "Airport transfer in one step"
                        },
                        "similarity_score": 0.85,
                        "technical_only": False,
                        "target_segment": "family travellers",
                    }
                ),
            ),
        ),
    )
    for sql, parameters in calls:
        _one(connection, sql, parameters)


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_publication_requires_real_post_id_and_preserves_idempotency():
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        connection.execute(ORCHESTRATOR_MIGRATION.read_text(encoding="utf-8"))
        connection.execute(BRAIN_MIGRATION.read_text(encoding="utf-8"))
        connection.execute(CONTENT_MIGRATION.read_text(encoding="utf-8"))
        migration = MIGRATION.read_text(encoding="utf-8")
        connection.execute(migration)
        connection.execute(migration)

        connection.execute("SET ROLE service_role")
        try:
            _seed_content(connection)
            connection_payload = json.dumps(
                {
                    "platform": "tiktok",
                    "adapter_key": "fixture.canary",
                    "external_connection_ref": "fixture-team-1",
                    "credential_reference": "vault://publication/fixture",
                    "capabilities": {
                        "idempotent_publish": True,
                        "asynchronous_confirmation": True,
                    },
                    "maturity": "CANARY",
                    "operational_status": "connected",
                    "token_status": "valid",
                }
            )
            connection_row = _one(
                connection,
                """
                SELECT id, maturity FROM create_platform_connection_v6(
                    %s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    CONNECTION_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    connection_payload,
                ),
            )
            duplicate_connection = _one(
                connection,
                """
                SELECT id, maturity FROM create_platform_connection_v6(
                    %s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    CONNECTION_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    connection_payload,
                ),
            )
            assert connection_row == duplicate_connection == (
                UUID(CONNECTION_ID),
                "CANARY",
            )

            _one(
                connection,
                """
                SELECT id FROM create_fleet_account_v6(
                    %s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    ACCOUNT_ID,
                    CONNECTION_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "external_account_id": "tiktok-fixture-1",
                            "display_name": "TikTok Phase 6 Canary",
                            "brand_profile_id": BRAND_ID,
                            "persona_profile_id": PERSONA_ID,
                            "account_mode": "PERSONA",
                            "risk_class": "white",
                            "status": "active",
                            "publish_daily_cap": 5,
                            "min_interval_seconds": 60,
                            "timezone": "Europe/Moscow",
                            "reuse_policy": "ACCOUNT_EDITION_REQUIRED",
                            "auto_pause_threshold": 3,
                        }
                    ),
                ),
            )
            requested_for = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
            _one(
                connection,
                """
                SELECT id FROM reserve_calendar_slot_v6(
                    %s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    SLOT_ID,
                    ACCOUNT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "requested_for": requested_for,
                            "slot_kind": "manual",
                        }
                    ),
                ),
            )
            connection.execute(
                "UPDATE calendar_slots SET scheduled_for=NOW() WHERE id=%s",
                (SLOT_ID,),
            )
            draft_payload = json.dumps(
                {
                    "content_snapshot": {
                        "caption": "Transfers are included",
                        "media_url": "https://media.example/video.mp4",
                    },
                    "policy_snapshot": {"decision": "allow"},
                    "max_attempts": 8,
                }
            )
            first_draft = _one(
                connection,
                """
                SELECT id, state FROM create_publication_draft_v6(
                    %s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    PUBLICATION_ID,
                    ACCOUNT_ID,
                    EDITION_ID,
                    SLOT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    "phase6-publication-key-1",
                    draft_payload,
                ),
            )
            duplicate_draft = _one(
                connection,
                """
                SELECT id, state FROM create_publication_draft_v6(
                    %s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    PUBLICATION_ID,
                    ACCOUNT_ID,
                    EDITION_ID,
                    SLOT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    "phase6-publication-key-1",
                    draft_payload,
                ),
            )
            assert first_draft == duplicate_draft == (
                UUID(PUBLICATION_ID),
                "draft",
            )
            _one(
                connection,
                """
                SELECT id FROM approve_publication_v6(%s,%s,%s,%s,%s,1)
                """,
                (
                    PUBLICATION_ID,
                    JOB_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                ),
            )
            claimed = _one(
                connection,
                """
                SELECT id, lease_token, attempts_count
                FROM claim_publication_job_v6(%s,60)
                """,
                ("phase6-worker",),
            )
            assert claimed[0] == UUID(JOB_ID)
            lease_token = claimed[1]
            _one(
                connection,
                """
                SELECT state FROM defer_publication_job_v6(
                    %s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s
                )
                """,
                (
                    ATTEMPT_ID,
                    PUBLICATION_ID,
                    JOB_ID,
                    lease_token,
                    "phase6-worker",
                    "submit",
                    "async-request-only-1",
                    json.dumps({"status": "accepted"}),
                    1,
                ),
            )
            pending = _one(
                connection,
                """
                SELECT state, remote_request_id,
                       confirmed_platform_post_id, published_at
                FROM publication_jobs WHERE id=%s
                """,
                (PUBLICATION_ID,),
            )
            assert pending == (
                "processing",
                "async-request-only-1",
                None,
                None,
            )
            assert _one(
                connection,
                "SELECT count(*) FROM platform_posts WHERE publication_job_id=%s",
                (PUBLICATION_ID,),
            ) == (0,)

            connection.execute(
                "UPDATE jobs SET available_at=NOW() WHERE id=%s",
                (JOB_ID,),
            )
            polled = _one(
                connection,
                """
                SELECT id, lease_token, attempts_count
                FROM claim_publication_job_v6(%s,60)
                """,
                ("phase6-worker",),
            )
            assert polled[2] == 2
            _one(
                connection,
                """
                SELECT state FROM confirm_publication_v6(
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    POLL_ATTEMPT_ID,
                    PLATFORM_POST_ROW_ID,
                    PUBLICATION_ID,
                    JOB_ID,
                    polled[1],
                    "phase6-worker",
                    "poll",
                    "real-platform-post-42",
                    "https://social.example/posts/42",
                    json.dumps({"status": "published"}),
                ),
            )
            published = _one(
                connection,
                """
                SELECT state, remote_request_id, confirmed_platform_post_id
                FROM publication_jobs WHERE id=%s
                """,
                (PUBLICATION_ID,),
            )
            assert published == (
                "published",
                "async-request-only-1",
                "real-platform-post-42",
            )
            assert _one(
                connection,
                """
                SELECT count(*), min(external_post_id)
                FROM platform_posts WHERE publication_job_id=%s
                """,
                (PUBLICATION_ID,),
            ) == (1, "real-platform-post-42")

            _one(
                connection,
                """
                SELECT id FROM reserve_calendar_slot_v6(
                    %s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    FAILURE_SLOT_ID,
                    ACCOUNT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "requested_for": (
                                datetime.now(UTC) - timedelta(seconds=5)
                            ).isoformat(),
                            "slot_kind": "manual",
                        }
                    ),
                ),
            )
            connection.execute(
                """
                UPDATE calendar_slots
                SET scheduled_for=NOW() + INTERVAL '1 second'
                WHERE id=%s
                """,
                (FAILURE_SLOT_ID,),
            )
            _one(
                connection,
                """
                SELECT id FROM create_publication_draft_v6(
                    %s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    FAILURE_PUBLICATION_ID,
                    ACCOUNT_ID,
                    EDITION_ID,
                    FAILURE_SLOT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    "phase6-publication-key-2",
                    draft_payload,
                ),
            )
            _one(
                connection,
                "SELECT id FROM approve_publication_v6(%s,%s,%s,%s,%s,1)",
                (
                    FAILURE_PUBLICATION_ID,
                    FAILURE_JOB_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                ),
            )
            connection.execute(
                """
                UPDATE jobs
                SET status='queued', available_at=NOW()
                WHERE id=%s
                """,
                (FAILURE_JOB_ID,),
            )
            for attempt in range(1, 4):
                failed_claim = _one(
                    connection,
                    """
                    SELECT id, lease_token, attempts_count
                    FROM claim_publication_job_v6(%s,60)
                    """,
                    ("phase6-worker",),
                )
                assert failed_claim[2] == attempt
                _one(
                    connection,
                    """
                    SELECT state FROM fail_publication_v6(
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb
                    )
                    """,
                    (
                        f"63000000-0000-4000-8000-{attempt:012d}",
                        FAILURE_PUBLICATION_ID,
                        FAILURE_JOB_ID,
                        failed_claim[1],
                        "phase6-worker",
                        "submit",
                        "provider_timeout",
                        "Provider timed out before confirmation",
                        True,
                        json.dumps({"status": "timeout"}),
                    ),
                )
                connection.execute(
                    "UPDATE jobs SET available_at=NOW() WHERE id=%s",
                    (FAILURE_JOB_ID,),
                )

            assert _one(
                connection,
                """
                SELECT status, consecutive_failures
                FROM fleet_accounts WHERE id=%s
                """,
                (ACCOUNT_ID,),
            ) == ("paused", 3)
            assert _one(
                connection,
                """
                SELECT count(*) FROM alerts
                WHERE entity_id=%s AND reason_code='account_auto_paused'
                """,
                (ACCOUNT_ID,),
            ) == (1,)

            connection.execute("RESET ROLE")
            connection.execute("SET ROLE authenticated")
            connection.execute(
                "SELECT set_config('request.jwt.claim.sub', %s, false)",
                (OUTSIDER_ID,),
            )
            assert connection.execute(
                "SELECT count(*) FROM publication_jobs"
            ).fetchone() == (0,)
            connection.execute("RESET ROLE")

            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(ROLLBACK.read_text(encoding="utf-8"))
            connection.rollback()
        finally:
            connection.execute("RESET ROLE")
