"""Статические и PostgreSQL-гейты для канонического Content 3.0 Phase 5."""
from __future__ import annotations

import json
import os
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
MIGRATION = ROOT / "deploy" / "20_content_v3.sql"
ROLLBACK = ROOT / "deploy" / "20_content_v3.rollback.sql"

BRAND_ID = "10000000-0000-4000-8000-000000000001"
PERSONA_ID = "10000000-0000-4000-8000-000000000002"
SUPPORTED_CLAIM_ID = "10000000-0000-4000-8000-000000000003"
REWRITE_CLAIM_ID = "10000000-0000-4000-8000-000000000004"
BLOCKED_CLAIM_ID = "10000000-0000-4000-8000-000000000005"
EVIDENCE_ID = "10000000-0000-4000-8000-000000000006"
BLUEPRINT_ID = "10000000-0000-4000-8000-000000000007"
MASTER_ID = "10000000-0000-4000-8000-000000000008"
REWRITE_REVISION_ID = "10000000-0000-4000-8000-000000000009"
BLOCKED_REVISION_ID = "10000000-0000-4000-8000-000000000010"
PASSED_REVISION_ID = "10000000-0000-4000-8000-000000000011"
TIKTOK_VARIANT_ID = "10000000-0000-4000-8000-000000000012"
INSTAGRAM_VARIANT_ID = "10000000-0000-4000-8000-000000000013"
EDITION_A_ID = "10000000-0000-4000-8000-000000000014"
EDITION_B_ID = "10000000-0000-4000-8000-000000000015"
EXPERIMENT_ID = "10000000-0000-4000-8000-000000000016"
EXPERIMENT_VARIANT_ID = "10000000-0000-4000-8000-000000000017"
INVALID_EXPERIMENT_VARIANT_ID = "10000000-0000-4000-8000-000000000018"
RESULT_ID = "10000000-0000-4000-8000-000000000019"
INVALID_RESULT_ID = "10000000-0000-4000-8000-000000000020"
SOURCE_COST_ID = "10000000-0000-4000-8000-000000000021"
ALLOCATION_A_ID = "10000000-0000-4000-8000-000000000022"
ALLOCATION_OVER_ID = "10000000-0000-4000-8000-000000000023"
ALLOCATION_B_ID = "10000000-0000-4000-8000-000000000024"

CONTENT_TABLES = (
    "brand_profiles",
    "persona_profiles",
    "claims",
    "claim_evidence",
    "content_blueprints",
    "content_blueprint_claims",
    "master_creatives",
    "creative_revisions",
    "creative_revision_claims",
    "platform_variants",
    "account_editions",
    "experiments",
    "experiment_variants",
    "experiment_results",
    "content_cost_events",
)


def test_content_migration_is_additive_immutable_and_guarded():
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")

    for table in CONTENT_TABLES:
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
        assert table in rollback
    for function in (
        "create_content_blueprint_v5",
        "create_master_creative_v5",
        "append_creative_revision_v5",
        "create_platform_variant_v5",
        "create_account_edition_v5",
        "create_experiment_v5",
        "add_experiment_variant_v5",
        "record_experiment_result_v5",
        "record_content_cost_v5",
        "get_content_lineage_v5",
    ):
        assert f"FUNCTION {function}" in migration
    assert "prevent_content_history_mutation_v5" in migration
    assert "technical-only uniqueness is prohibited" in migration
    assert "experiment variant must change only its declared variable" in migration
    assert "experiment decision threshold is not reached" in migration
    assert "content cost allocation exceeds source event" in migration
    assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in migration
    assert "content_plans" not in rollback
    assert "creative_assets" not in rollback
    assert "contains history" in rollback


def _call(
    connection: object,
    sql: str,
    parameters: tuple[object, ...],
) -> tuple[object, ...]:
    row = connection.execute(sql, parameters).fetchone()  # type: ignore[attr-defined]
    assert row is not None
    return row


def _claim_payload(
    text: str,
    *,
    replacement: str | None = None,
    disclosure: str | None = None,
) -> dict[str, object]:
    return {
        "claim_type": "FEATURE",
        "claim_text": text,
        "risk_level": "medium",
        "required_disclosure": disclosure,
        "replacement_wording": replacement,
        "allowed_scopes": ["PROJECT", "PLATFORM", "ACCOUNT"],
        "status": "active",
    }


def _revision_payload(claim_id: str, copy_text: str) -> dict[str, object]:
    return {
        "script": None,
        "copy_text": copy_text,
        "media_references": [],
        "destination_link": "https://example.com/tour",
        "brand_profile_id": BRAND_ID,
        "persona_profile_id": PERSONA_ID,
        "claim_ids": [claim_id],
        "generation_lineage": {
            "provider": "fixture",
            "model": "deterministic",
            "prompt_hash": "a" * 32,
        },
        "generation_cost_minor": 25,
        "cost_currency": "RUB",
    }


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_content_lineage_claims_experiment_cost_and_rollback():
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        connection.execute(ORCHESTRATOR_MIGRATION.read_text(encoding="utf-8"))
        connection.execute(BRAIN_MIGRATION.read_text(encoding="utf-8"))
        migration = MIGRATION.read_text(encoding="utf-8")
        connection.execute(migration)
        connection.execute(migration)

        connection.execute("SET ROLE service_role")
        try:
            brand = _call(
                connection,
                """
                SELECT version, profile_key
                FROM create_brand_profile_v5(%s,%s,%s,%s,%s::jsonb)
                """,
                (
                    BRAND_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "profile_key": "ubt_tours",
                            "name": "UBT Tours",
                            "brand_rules": {"logo": "primary"},
                            "tone_of_voice": {"tone": "clear"},
                            "status": "active",
                        }
                    ),
                ),
            )
            assert brand == (1, "ubt_tours")

            persona = _call(
                connection,
                """
                SELECT version, is_virtual
                FROM create_persona_profile_v5(%s,%s,%s,%s,%s::jsonb)
                """,
                (
                    PERSONA_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "profile_key": "guide",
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
            )
            assert persona == (1, True)

            for claim_id, payload in (
                (
                    SUPPORTED_CLAIM_ID,
                    _claim_payload(
                        "Transfers are included",
                        disclosure="Terms apply",
                    ),
                ),
                (
                    REWRITE_CLAIM_ID,
                    _claim_payload(
                        "Best price",
                        replacement="Competitive price",
                    ),
                ),
                (
                    BLOCKED_CLAIM_ID,
                    _claim_payload("Guaranteed upgrade"),
                ),
            ):
                _call(
                    connection,
                    """
                    SELECT id
                    FROM create_claim_v5(%s,%s,%s,%s,%s::jsonb)
                    """,
                    (
                        claim_id,
                        WORKSPACE_ID,
                        PROJECT_ID,
                        OWNER_ID,
                        json.dumps(payload),
                    ),
                )

            _call(
                connection,
                """
                SELECT status
                FROM add_claim_evidence_v5(%s,%s,%s,%s,%s,%s::jsonb)
                """,
                (
                    EVIDENCE_ID,
                    SUPPORTED_CLAIM_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "source_type": "contract",
                            "source_reference": "contract://tour-2026",
                            "title": "Tour contract",
                            "evidence_summary": "Transfer clause is active.",
                            "metadata": {"version": 1},
                            "status": "accepted",
                        }
                    ),
                ),
            )

            blueprint = _call(
                connection,
                """
                SELECT target_platforms
                FROM create_content_blueprint_v5(%s,%s,%s,%s,%s::jsonb)
                """,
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
                            "hook_hypothesis": "A concrete benefit improves response",
                            "claim_ids": [
                                SUPPORTED_CLAIM_ID,
                                REWRITE_CLAIM_ID,
                                BLOCKED_CLAIM_ID,
                            ],
                            "cta": "Request details",
                            "target_platforms": ["tiktok", "instagram"],
                            "language": "en",
                            "geo": "RU",
                            "format": "short_video",
                            "experiment_definition": {"primary": "hook"},
                            "expected_cost_minor": 1000,
                            "cost_currency": "RUB",
                        }
                    ),
                ),
            )
            assert blueprint[0] == ["tiktok", "instagram"]

            _call(
                connection,
                """
                SELECT reuse_policy
                FROM create_master_creative_v5(%s,%s,%s,%s,%s,%s::jsonb)
                """,
                (
                    MASTER_ID,
                    BLUEPRINT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "title": "Transfer master",
                            "content_kind": "video",
                            "reuse_policy": "ACCOUNT_EDITION_REQUIRED",
                            "status": "active",
                        }
                    ),
                ),
            )

            rewrite = _call(
                connection,
                """
                SELECT revision_number, compliance_status
                FROM append_creative_revision_v5(%s,%s,%s,%s,%s,%s::jsonb)
                """,
                (
                    REWRITE_REVISION_ID,
                    MASTER_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        _revision_payload(REWRITE_CLAIM_ID, "Best price for this tour")
                    ),
                ),
            )
            assert rewrite == (1, "rewrite_required")

            blocked = _call(
                connection,
                """
                SELECT revision_number, compliance_status
                FROM append_creative_revision_v5(%s,%s,%s,%s,%s,%s::jsonb)
                """,
                (
                    BLOCKED_REVISION_ID,
                    MASTER_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        _revision_payload(
                            BLOCKED_CLAIM_ID,
                            "A room upgrade may be available",
                        )
                    ),
                ),
            )
            assert blocked == (2, "blocked")

            with pytest.raises(psycopg.errors.RaiseException):
                _call(
                    connection,
                    """
                    SELECT id FROM create_platform_variant_v5(
                        %s,%s,%s,%s,%s,%s::jsonb
                    )
                    """,
                    (
                        TIKTOK_VARIANT_ID,
                        REWRITE_REVISION_ID,
                        WORKSPACE_ID,
                        PROJECT_ID,
                        OWNER_ID,
                        json.dumps(
                            {
                                "platform": "tiktok",
                                "safe_zones": {},
                                "platform_constraints": {},
                            }
                        ),
                    ),
                )
            connection.rollback()

            passed = _call(
                connection,
                """
                SELECT revision_number, compliance_status
                FROM append_creative_revision_v5(%s,%s,%s,%s,%s,%s::jsonb)
                """,
                (
                    PASSED_REVISION_ID,
                    MASTER_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        _revision_payload(
                            SUPPORTED_CLAIM_ID,
                            "Transfers are included for eligible bookings",
                        )
                    ),
                ),
            )
            assert passed == (3, "passed")

            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute(
                    "UPDATE creative_revisions SET copy_text='mutated' WHERE id=%s",
                    (PASSED_REVISION_ID,),
                )
            connection.rollback()

            for variant_id, platform in (
                (TIKTOK_VARIANT_ID, "tiktok"),
                (INSTAGRAM_VARIANT_ID, "instagram"),
            ):
                row = _call(
                    connection,
                    """
                    SELECT platform
                    FROM create_platform_variant_v5(
                        %s,%s,%s,%s,%s,%s::jsonb
                    )
                    """,
                    (
                        variant_id,
                        PASSED_REVISION_ID,
                        WORKSPACE_ID,
                        PROJECT_ID,
                        OWNER_ID,
                        json.dumps(
                            {
                                "platform": platform,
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
                )
                assert row == (platform,)

            for edition_id, variant_id, account, hook in (
                (
                    EDITION_A_ID,
                    TIKTOK_VARIANT_ID,
                    "tiktok-account-a",
                    "Airport transfer in one step",
                ),
                (
                    EDITION_B_ID,
                    INSTAGRAM_VARIANT_ID,
                    "instagram-account-b",
                    "Plan your transfer before departure",
                ),
            ):
                edition = _call(
                    connection,
                    """
                    SELECT account_reference, changed_elements
                    FROM create_account_edition_v5(
                        %s,%s,%s,%s,%s,%s::jsonb
                    )
                    """,
                    (
                        edition_id,
                        variant_id,
                        WORKSPACE_ID,
                        PROJECT_ID,
                        OWNER_ID,
                        json.dumps(
                            {
                                "account_reference": account,
                                "changed_elements": ["hook"],
                                "edition_payload": {"hook": hook},
                                "similarity_score": 0.85,
                                "technical_only": False,
                                "target_segment": "family travellers",
                            }
                        ),
                    ),
                )
                assert edition == (account, ["hook"])

            with pytest.raises(psycopg.errors.RaiseException):
                _call(
                    connection,
                    """
                    SELECT id FROM create_account_edition_v5(
                        %s,%s,%s,%s,%s,%s::jsonb
                    )
                    """,
                    (
                        "10000000-0000-4000-8000-000000000025",
                        TIKTOK_VARIANT_ID,
                        WORKSPACE_ID,
                        PROJECT_ID,
                        OWNER_ID,
                        json.dumps(
                            {
                                "account_reference": "technical-copy",
                                "changed_elements": [],
                                "edition_payload": {},
                                "similarity_score": 1,
                                "technical_only": True,
                            }
                        ),
                    ),
                )
            connection.rollback()

            _call(
                connection,
                """
                SELECT primary_variable
                FROM create_experiment_v5(%s,%s,%s,%s,%s::jsonb)
                """,
                (
                    EXPERIMENT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "blueprint_id": BLUEPRINT_ID,
                            "master_creative_id": MASTER_ID,
                            "name": "Hook test",
                            "hypothesis": "Specific benefit improves qualified leads",
                            "control_payload": {"hook": "Generic", "cta": "Details"},
                            "primary_variable": "hook",
                            "kpi": "QUALIFIED_LEADS",
                            "minimum_sample": 100,
                            "decision_window_hours": 72,
                            "stop_conditions": {"max_cpl_minor": 1000},
                            "budget_minor": 1000,
                            "currency": "RUB",
                            "status": "active",
                        }
                    ),
                ),
            )
            variant = _call(
                connection,
                """
                SELECT changed_keys
                FROM add_experiment_variant_v5(%s,%s,%s,%s,%s,%s::jsonb)
                """,
                (
                    EXPERIMENT_VARIANT_ID,
                    EXPERIMENT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "label": "B",
                            "variant_payload": {
                                "hook": "Transfer included",
                                "cta": "Details",
                            },
                            "changed_variable": "hook",
                        }
                    ),
                ),
            )
            assert variant == (["hook"],)

            with pytest.raises(psycopg.errors.RaiseException):
                _call(
                    connection,
                    """
                    SELECT id FROM add_experiment_variant_v5(
                        %s,%s,%s,%s,%s,%s::jsonb
                    )
                    """,
                    (
                        INVALID_EXPERIMENT_VARIANT_ID,
                        EXPERIMENT_ID,
                        WORKSPACE_ID,
                        PROJECT_ID,
                        OWNER_ID,
                        json.dumps(
                            {
                                "label": "invalid",
                                "variant_payload": {
                                    "hook": "Changed",
                                    "cta": "Changed too",
                                },
                                "changed_variable": "hook",
                            }
                        ),
                    ),
                )
            connection.rollback()

            result_payload = {
                "sample_size": 10,
                "social_metrics": {"views": 100},
                "conversion_metrics": {"qualified_leads": 1},
                "cost_minor": 100,
                "critical_anomaly": False,
                "explicit_human_decision": False,
                "conclusion": "Not enough data",
                "decision": "Continue",
                "result": {"winner": None},
            }
            with pytest.raises(psycopg.errors.RaiseException):
                _call(
                    connection,
                    """
                    SELECT id FROM record_experiment_result_v5(
                        %s,%s,%s,%s,%s,%s::jsonb
                    )
                    """,
                    (
                        INVALID_RESULT_ID,
                        EXPERIMENT_ID,
                        WORKSPACE_ID,
                        PROJECT_ID,
                        OWNER_ID,
                        json.dumps(result_payload),
                    ),
                )
            connection.rollback()
            result_payload["sample_size"] = 100
            result_payload["conclusion"] = "Variant B improved qualified leads"
            result_payload["decision"] = "Retest in a second market"
            result_payload["result"] = {"winner": "B"}
            result = _call(
                connection,
                """
                SELECT sample_size
                FROM record_experiment_result_v5(
                    %s,%s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    RESULT_ID,
                    EXPERIMENT_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(result_payload),
                ),
            )
            assert result == (100,)

            _call(
                connection,
                """
                SELECT amount_minor FROM record_content_cost_v5(
                    %s,%s,%s,%s,%s::jsonb
                )
                """,
                (
                    SOURCE_COST_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    json.dumps(
                        {
                            "entity_type": "master",
                            "entity_id": MASTER_ID,
                            "event_kind": "incurred",
                            "component": "video_generation",
                            "provider": "fixture",
                            "quantity": 1,
                            "unit": "operation",
                            "amount_minor": 1000,
                            "currency": "RUB",
                            "idempotency_key": "phase5-source-cost",
                            "metadata": {},
                        }
                    ),
                ),
            )

            def allocate(event_id: str, edition_id: str, amount: int, key: str) -> None:
                _call(
                    connection,
                    """
                    SELECT amount_minor FROM record_content_cost_v5(
                        %s,%s,%s,%s,%s::jsonb
                    )
                    """,
                    (
                        event_id,
                        WORKSPACE_ID,
                        PROJECT_ID,
                        OWNER_ID,
                        json.dumps(
                            {
                                "entity_type": "account_edition",
                                "entity_id": edition_id,
                                "event_kind": "allocated",
                                "component": "video_generation",
                                "quantity": 1,
                                "unit": "operation",
                                "amount_minor": amount,
                                "currency": "RUB",
                                "source_event_id": SOURCE_COST_ID,
                                "idempotency_key": key,
                                "metadata": {},
                            }
                        ),
                    ),
                )

            allocate(ALLOCATION_A_ID, EDITION_A_ID, 600, "phase5-allocation-a")
            with pytest.raises(psycopg.errors.RaiseException):
                allocate(
                    ALLOCATION_OVER_ID,
                    EDITION_B_ID,
                    500,
                    "phase5-allocation-over",
                )
            connection.rollback()
            allocate(ALLOCATION_B_ID, EDITION_B_ID, 400, "phase5-allocation-b")

            lineage = _call(
                connection,
                "SELECT lineage FROM get_content_lineage_v5(%s,%s,%s,%s)",
                (WORKSPACE_ID, PROJECT_ID, MASTER_ID, OWNER_ID),
            )[0]
            assert isinstance(lineage, dict)
            assert lineage["master"]["id"] == MASTER_ID
            assert len(lineage["revisions"]) == 3
            assert len(lineage["platform_variants"]) == 2
            assert len(lineage["account_editions"]) == 2
            assert len(lineage["cost_events"]) == 3

            with pytest.raises(psycopg.errors.RaiseException):
                _call(
                    connection,
                    "SELECT lineage FROM get_content_lineage_v5(%s,%s,%s,%s)",
                    (WORKSPACE_ID, PROJECT_ID, MASTER_ID, OUTSIDER_ID),
                )
            connection.rollback()
        finally:
            connection.execute("RESET ROLE")

        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
        connection.rollback()
        connection.execute(
            "TRUNCATE " + ", ".join(CONTENT_TABLES) + " CASCADE"
        )
        rollback = ROLLBACK.read_text(encoding="utf-8")
        connection.execute(rollback)
        connection.execute(rollback)
        assert connection.execute(
            "SELECT to_regclass('public.creative_revisions')"
        ).fetchone() == (None,)
        assert connection.execute(
            "SELECT to_regprocedure("
            "'public.append_creative_revision_v5("
            "uuid,uuid,uuid,uuid,uuid,jsonb)')"
        ).fetchone() == (None,)

