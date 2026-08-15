"""Static and PostgreSQL integration tests for the Phase 1 RLS boundary."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
ENABLE_SQL = REPO_ROOT / "deploy" / "13_enable_rls.sql"
ROLLBACK_SQL = REPO_ROOT / "deploy" / "13_enable_rls.rollback.sql"


def _schema_object_names(kind: str) -> set[str]:
    pattern = re.compile(
        rf"CREATE\s+(?:OR\s+REPLACE\s+)?{kind}"
        r"(?:\s+IF\s+NOT\s+EXISTS)?\s+([a-z_][a-z0-9_]*)",
        re.IGNORECASE,
    )
    names: set[str] = set()
    for path in (REPO_ROOT / "deploy").glob("*.sql"):
        if path in {ENABLE_SQL, ROLLBACK_SQL}:
            continue
        names.update(pattern.findall(path.read_text(encoding="utf-8")))
    return names


def test_schema_inventory_is_nonempty_and_rls_migration_is_future_safe():
    tables = _schema_object_names("TABLE")
    views = _schema_object_names("VIEW")

    # R1 adds isolated subprojects; R2 adds the Project Brain Core ledger.
    # Migration 36 adds the canonical Account Edition binding table and its
    # guarded identity objects; migration 40 adds the durable control-surface
    # state store (control_surface_state, control_surface_reservations); the
    # inventory therefore grows with the additive schema rather than silently
    # hiding it.
    assert len(tables) == 147
    assert {
        "accounts",
        "vertical_configs",
        "chat_messages",
        "revenue_events",
        "post_metrics",
        "creative_assets",
        "security_audit_events",
        "telegram_identity_bindings",
        "workspaces",
        "workspace_members",
        "projects",
        "markets",
        "campaigns",
        "sources",
        "offers",
        "policy_versions",
        "tasks",
        "jobs",
        "job_attempts",
        "dead_letter_jobs",
        "conversation_threads",
        "conversation_messages",
        "action_proposals",
        "approvals",
        "action_executions",
        "audit_events",
        "orchestrator_control_state",
        "workspace_learning_settings",
        "knowledge_sources",
        "knowledge_items",
        "knowledge_relations",
        "knowledge_conflicts",
        "knowledge_snapshots",
        "learning_runs",
        "research_queue",
        "experiment_learning_events",
        "r2_migration_28_ownership",
        "brain_documents",
        "brain_candidates",
        "brain_data_gaps",
        "brain_runs",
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
        "platform_connections",
        "fleet_accounts",
        "account_health_events",
        "calendar_slots",
        "publication_jobs",
        "publication_attempts",
        "platform_posts",
        "post_metric_snapshots",
        "alerts",
        "telegram_contexts",
        "telegram_interactions",
        "telegram_confirmations",
        "reports",
        "report_deliveries",
        "integration_health",
        "white_pilot_profiles",
        "backup_restore_rehearsals",
        "white_pilot_canary_runs",
        "platform_capability_catalog",
        "workspace_platform_profiles",
        "domain_groups",
        "workspace_risk_profiles",
        "usage_meter_events",
        "tariff_catalog",
        "saas_hardening_assessments",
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
        "r1_migration_27_ownership",
        "control_surface_state",
        "control_surface_reservations",
    } <= tables
    assert {
        "v_platform_engagement",
        "v_pending_publish_jobs",
        "system_health_summary",
    } <= views

    migration = ENABLE_SQL.read_text(encoding="utf-8")
    assert "class.relkind IN ('r', 'p')" in migration
    assert "class.relkind IN ('v', 'm')" in migration
    assert "class.relkind = 'S'" in migration
    assert "procedure.prokind IN ('f', 'p', 'a', 'w')" in migration
    assert "dependency.deptype = 'e'" in migration
    assert "ENABLE ROW LEVEL SECURITY" in migration
    assert "FORCE ROW LEVEL SECURITY" in migration
    assert "FROM PUBLIC" in migration
    assert "ARRAY['anon', 'authenticated']" in migration
    assert "TO service_role" in migration
    assert "CREATE POLICY" not in migration


def test_rls_rollback_is_explicit_and_restores_only_legacy_browser_roles():
    rollback = ROLLBACK_SQL.read_text(encoding="utf-8")

    assert "NO FORCE ROW LEVEL SECURITY" in rollback
    assert "DISABLE ROW LEVEL SECURITY" in rollback
    assert "ARRAY['anon', 'authenticated']" in rollback
    assert "GRANT SELECT, INSERT, UPDATE, DELETE" in rollback
    assert "GRANT USAGE, SELECT ON SEQUENCE" in rollback
    assert "GRANT EXECUTE" in rollback
    assert " TO PUBLIC" not in rollback


def test_backup_and_apply_scripts_require_encryption_and_verified_artifacts():
    backup = (
        REPO_ROOT / "scripts" / "backup-before-migration.sh"
    ).read_text(encoding="utf-8")
    apply = (
        REPO_ROOT / "scripts" / "apply-rls-migration.sh"
    ).read_text(encoding="utf-8")
    rollback = (
        REPO_ROOT / "scripts" / "rollback-rls-migration.sh"
    ).read_text(encoding="utf-8")

    assert "BACKUP_ENCRYPTION_PASSPHRASE" in backup
    assert "-aes-256-cbc" in backup
    assert "-pbkdf2" in backup
    assert "pg_restore --list" in backup
    assert "sha256sum" in backup
    assert "RLS_BACKUP_MANIFEST" in apply
    assert "sha256sum --check" in apply
    assert "13_enable_rls.sql" in apply
    assert "CONFIRM_RLS_ROLLBACK" in rollback
    assert "13_enable_rls.rollback.sql" in rollback


def _query_as_role(connection: object, role: str, query: str) -> object:
    connection.execute(f"SET ROLE {role}")  # type: ignore[attr-defined]
    try:
        return connection.execute(query)  # type: ignore[attr-defined]
    finally:
        connection.execute("RESET ROLE")  # type: ignore[attr-defined]


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_rls_denies_browser_roles_and_preserves_service_role():
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute("DROP SCHEMA public CASCADE")
        connection.execute("CREATE SCHEMA public")
        connection.execute(
            """
            DO $roles$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_roles WHERE rolname = 'anon'
                ) THEN
                    CREATE ROLE anon NOLOGIN;
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM pg_roles WHERE rolname = 'authenticated'
                ) THEN
                    CREATE ROLE authenticated NOLOGIN;
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM pg_roles WHERE rolname = 'service_role'
                ) THEN
                    CREATE ROLE service_role NOLOGIN BYPASSRLS;
                ELSE
                    ALTER ROLE service_role BYPASSRLS;
                END IF;
            END
            $roles$;
            """
        )
        connection.execute(
            "GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role"
        )
        connection.execute(
            """
            CREATE TABLE public.accounts (
                id BIGSERIAL PRIMARY KEY,
                secret TEXT NOT NULL
            );
            CREATE VIEW public.account_secrets AS
                SELECT id, secret FROM public.accounts;
            CREATE FUNCTION public.dashboard_secret()
            RETURNS TEXT
            LANGUAGE SQL
            STABLE
            AS $function$
                SELECT max(secret) FROM public.accounts
            $function$;
            INSERT INTO public.accounts(secret) VALUES ('server-only');
            GRANT ALL ON TABLE public.accounts
                TO anon, authenticated, service_role;
            GRANT SELECT ON TABLE public.account_secrets
                TO anon, authenticated, service_role;
            GRANT USAGE, SELECT ON SEQUENCE public.accounts_id_seq
                TO anon, authenticated, service_role;
            GRANT EXECUTE ON FUNCTION public.dashboard_secret()
                TO anon, authenticated, service_role;
            """
        )

        migration = ENABLE_SQL.read_text(encoding="utf-8")
        connection.execute(migration)
        connection.execute(migration)

        flags = connection.execute(
            """
            SELECT relrowsecurity, relforcerowsecurity
            FROM pg_class
            WHERE oid = 'public.accounts'::regclass
            """
        ).fetchone()
        assert flags == (True, True)

        for role in ("anon", "authenticated"):
            assert connection.execute(
                "SELECT has_table_privilege(%s, 'public.accounts', 'SELECT')",
                (role,),
            ).fetchone() == (False,)
            assert connection.execute(
                """
                SELECT has_table_privilege(
                    %s,
                    'public.account_secrets',
                    'SELECT'
                )
                """,
                (role,),
            ).fetchone() == (False,)
            assert connection.execute(
                """
                SELECT has_function_privilege(
                    %s,
                    'public.dashboard_secret()',
                    'EXECUTE'
                )
                """,
                (role,),
            ).fetchone() == (False,)

            connection.execute(f"SET ROLE {role}")
            try:
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    connection.execute("SELECT * FROM public.accounts")
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    connection.execute(
                        "INSERT INTO public.accounts(secret) VALUES ('blocked')"
                    )
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    connection.execute("SELECT public.dashboard_secret()")
            finally:
                connection.execute("RESET ROLE")

        service_rows = _query_as_role(
            connection,
            "service_role",
            "SELECT secret FROM public.accounts ORDER BY id",
        ).fetchall()
        assert service_rows == [("server-only",)]
        _query_as_role(
            connection,
            "service_role",
            "INSERT INTO public.accounts(secret) VALUES ('service-write')",
        )
        service_secret = _query_as_role(
            connection,
            "service_role",
            "SELECT public.dashboard_secret()",
        ).fetchone()
        assert service_secret == ("service-write",)

        connection.execute(ROLLBACK_SQL.read_text(encoding="utf-8"))
        rollback_flags = connection.execute(
            """
            SELECT relrowsecurity, relforcerowsecurity
            FROM pg_class
            WHERE oid = 'public.accounts'::regclass
            """
        ).fetchone()
        assert rollback_flags == (False, False)
        anon_rows = _query_as_role(
            connection,
            "anon",
            "SELECT secret FROM public.accounts ORDER BY id",
        ).fetchall()
        assert anon_rows == [("server-only",), ("service-write",)]
        _query_as_role(
            connection,
            "authenticated",
            "INSERT INTO public.accounts(secret) VALUES ('legacy-write')",
        )
        assert _query_as_role(
            connection,
            "anon",
            "SELECT public.dashboard_secret()",
        ).fetchone() == ("service-write",)
