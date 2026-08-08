"""Real execution tests for the migration/rollback shell scripts C7 had only
proven by grepping their text, generalizing the gap
test_backup_restore_scripts.py closed for scripts/backup-before-migration.sh
(ARL-0104) and test_phase9_migration_scripts.py closed for Phase 9
specifically (ARL-0110) to the rest of the deploy/ migration history.

Every one of scripts/apply-*.sh and scripts/rollback-*.sh already has a
"the right guard phrase is present in the script's text" test
(test_domain_rollout.py, test_phase2_operations_rollout.py, ...) and most
already have a direct-psycopg proof that the underlying SQL applies and
rolls back correctly (test_domain_foundation_migration.py,
test_orchestrator_control_migration.py, ...). Neither kind had ever actually
run scripts/apply-*.sh or scripts/rollback-*.sh as a subprocess before this
file -- the guard phrase could be deleted from the script's actual
behavior (not just its text) and nothing would notice.

Twelve pairs are covered: rls (13) and integration-token (14) each need a
bespoke fixture (a synthetic RLS-protected table; an existing
direct_publish_accounts row) and get their own dedicated test functions.
The other ten (security-foundation 15, domain-foundation 16,
phase2-operations/server-tasks 17, phase3-orchestrator 18,
phase4-project-brain 19, phase5-content-v3 20, phase6-publication-fleet 21,
phase7-attribution-economics 22, phase8-telegram-dashboard 23,
phase10-expansion 25) share the identical additive-schema /
empty-only-rollback shape and are covered by one parametrized case table.
Phase 9 (white-pilot, 24) is already covered by
test_phase9_migration_scripts.py and is not repeated here.

These tests run against the same ephemeral Postgres 16 already in scope for
the RLS integration tests (RLS_TEST_DATABASE_URL) -- no new external
resource.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import psycopg
import pytest

from tests.test_server_tasks_durable_jobs_migration import _prepare_database

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "scripts"
DEPLOY = REPO_ROOT / "deploy"

pytestmark = pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)


def _run(script: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(script)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def _write_manifest(tmp_path: Path) -> Path:
    artifact = tmp_path / "backup.dump"
    artifact.write_bytes(b"fixture backup content, not a real dump")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    manifest = tmp_path / "backup.sha256"
    manifest.write_text(f"{digest}  {artifact.name}\n", encoding="utf-8")
    return manifest


def _tamper_manifested_artifact(tmp_path: Path) -> None:
    (tmp_path / "backup.dump").write_bytes(b"tampered after the manifest was written")


def _table_exists(database_url: str, table: str) -> bool:
    with psycopg.connect(database_url, autocommit=True) as connection:
        row = connection.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()
        return row[0] is not None


def _reset_schema_and_roles(connection: object) -> None:
    """The common prefix every one of the four pre-domain-foundation
    migrations' own real-Postgres tests uses: a bare schema plus the three
    Supabase-shaped roles, nothing from a later migration assumed."""
    connection.execute("DROP SCHEMA public CASCADE")  # type: ignore[attr-defined]
    connection.execute("CREATE SCHEMA public")  # type: ignore[attr-defined]
    connection.execute(  # type: ignore[attr-defined]
        """
        DO $roles$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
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
        GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
        """
    )


# ── the ten additive-schema / empty-only-rollback cases ─────────────────


@dataclass(frozen=True)
class ScriptCase:
    case_id: str
    apply_script: Path
    rollback_script: Path
    dependencies: tuple[Path, ...]  # applied after 16+17, before this migration
    migration: Path
    manifest_env: str
    apply_flags: dict[str, str] = field(default_factory=dict)
    rollback_flags: dict[str, str] = field(default_factory=dict)
    confirm_env: str = ""
    confirm_value: str = ""
    created_tables: tuple[str, ...] = ()
    needs_base_domain: bool = True  # False only for security-foundation (15)


def _dep(name: str) -> Path:
    return DEPLOY / name


CASES: tuple[ScriptCase, ...] = (
    ScriptCase(
        case_id="security-foundation",
        apply_script=SCRIPTS / "apply-security-foundation-migration.sh",
        rollback_script=SCRIPTS / "rollback-security-foundation-migration.sh",
        dependencies=(),
        migration=_dep("15_security_audit_telegram_identity.sql"),
        manifest_env="SECURITY_FOUNDATION_BACKUP_MANIFEST",
        rollback_flags={"SECURITY_AUDIT_V2": "false"},
        confirm_env="CONFIRM_SECURITY_FOUNDATION_ROLLBACK",
        confirm_value="drop-empty-security-foundation",
        created_tables=("security_audit_events", "telegram_identity_bindings"),
        needs_base_domain=False,
    ),
    ScriptCase(
        case_id="domain-foundation",
        apply_script=SCRIPTS / "apply-domain-foundation-migration.sh",
        rollback_script=SCRIPTS / "rollback-domain-foundation-migration.sh",
        dependencies=(),
        migration=_dep("16_domain_foundation.sql"),
        manifest_env="DOMAIN_FOUNDATION_BACKUP_MANIFEST",
        rollback_flags={"DOMAIN_V2": "false"},
        confirm_env="CONFIRM_DOMAIN_FOUNDATION_ROLLBACK",
        confirm_value="drop-empty-domain-foundation",
        created_tables=("workspaces", "roles"),
        needs_base_domain=False,
    ),
    ScriptCase(
        case_id="phase2-operations",
        apply_script=SCRIPTS / "apply-phase2-operations-migration.sh",
        rollback_script=SCRIPTS / "rollback-phase2-operations-migration.sh",
        # _prepare_database's own baseline already includes 17 (this
        # migration) -- use a lighter baseline of just 16 so the apply
        # script is genuinely creating tasks/jobs for the first time,
        # not idempotently re-applying them onto a DB that already has it.
        dependencies=(_dep("16_domain_foundation.sql"),),
        migration=_dep("17_server_tasks_durable_jobs.sql"),
        manifest_env="PHASE2_OPERATIONS_BACKUP_MANIFEST",
        rollback_flags={"DOMAIN_V2": "false"},
        confirm_env="CONFIRM_PHASE2_OPERATIONS_ROLLBACK",
        confirm_value="drop-empty-phase2-operations",
        created_tables=("tasks", "jobs"),
        needs_base_domain=False,
    ),
    ScriptCase(
        case_id="phase3-orchestrator",
        apply_script=SCRIPTS / "apply-phase3-orchestrator-migration.sh",
        rollback_script=SCRIPTS / "rollback-phase3-orchestrator-migration.sh",
        dependencies=(),
        migration=_dep("18_orchestrator_control_plane.sql"),
        manifest_env="PHASE3_BACKUP_MANIFEST",
        apply_flags={"ORCHESTRATOR_V3": "false"},
        rollback_flags={"ORCHESTRATOR_V3": "false"},
        confirm_env="CONFIRM_PHASE3_ROLLBACK",
        confirm_value="drop-empty-phase3-control-plane",
        created_tables=("conversation_threads", "action_proposals"),
    ),
    ScriptCase(
        case_id="phase4-project-brain",
        apply_script=SCRIPTS / "apply-phase4-project-brain-migration.sh",
        rollback_script=SCRIPTS / "rollback-phase4-project-brain-migration.sh",
        dependencies=(_dep("18_orchestrator_control_plane.sql"),),
        migration=_dep("19_project_brain.sql"),
        manifest_env="PHASE4_BACKUP_MANIFEST",
        apply_flags={"PROJECT_BRAIN_V4": "false"},
        rollback_flags={"PROJECT_BRAIN_V4": "false"},
        confirm_env="CONFIRM_PHASE4_ROLLBACK",
        confirm_value="drop-empty-phase4-project-brain",
        created_tables=("knowledge_sources", "knowledge_items"),
    ),
    ScriptCase(
        case_id="phase5-content-v3",
        apply_script=SCRIPTS / "apply-phase5-content-v3-migration.sh",
        rollback_script=SCRIPTS / "rollback-phase5-content-v3-migration.sh",
        dependencies=(
            _dep("18_orchestrator_control_plane.sql"),
            _dep("19_project_brain.sql"),
        ),
        migration=_dep("20_content_v3.sql"),
        manifest_env="PHASE5_BACKUP_MANIFEST",
        apply_flags={"CONTENT_V3": "false"},
        rollback_flags={"CONTENT_V3": "false"},
        confirm_env="CONFIRM_PHASE5_ROLLBACK",
        confirm_value="drop-empty-phase5-content-v3",
        created_tables=("brand_profiles", "claims"),
    ),
    ScriptCase(
        case_id="phase6-publication-fleet",
        apply_script=SCRIPTS / "apply-phase6-publication-fleet-migration.sh",
        rollback_script=SCRIPTS / "rollback-phase6-publication-fleet-migration.sh",
        dependencies=(
            _dep("18_orchestrator_control_plane.sql"),
            _dep("19_project_brain.sql"),
            _dep("20_content_v3.sql"),
        ),
        migration=_dep("21_publication_fleet.sql"),
        manifest_env="PHASE6_BACKUP_MANIFEST",
        apply_flags={"PUBLICATION_V6": "false"},
        rollback_flags={"PUBLICATION_V6": "false"},
        confirm_env="CONFIRM_PHASE6_ROLLBACK",
        confirm_value="drop-empty-phase6-publication-fleet",
        created_tables=("platform_connections", "fleet_accounts"),
    ),
    ScriptCase(
        case_id="phase7-attribution-economics",
        apply_script=SCRIPTS / "apply-phase7-attribution-economics-migration.sh",
        rollback_script=SCRIPTS / "rollback-phase7-attribution-economics-migration.sh",
        dependencies=(
            _dep("18_orchestrator_control_plane.sql"),
            _dep("19_project_brain.sql"),
            _dep("20_content_v3.sql"),
            _dep("21_publication_fleet.sql"),
        ),
        migration=_dep("22_attribution_economics.sql"),
        manifest_env="PHASE7_BACKUP_MANIFEST",
        apply_flags={"ATTRIBUTION_V7": "false"},
        rollback_flags={"ATTRIBUTION_V7": "false"},
        confirm_env="CONFIRM_PHASE7_ROLLBACK",
        confirm_value="drop-empty-phase7-attribution",
        created_tables=("tracking_domains", "tracking_links"),
    ),
    ScriptCase(
        case_id="phase8-telegram-dashboard",
        apply_script=SCRIPTS / "apply-phase8-telegram-dashboard-migration.sh",
        rollback_script=SCRIPTS / "rollback-phase8-telegram-dashboard-migration.sh",
        dependencies=(
            _dep("18_orchestrator_control_plane.sql"),
            _dep("19_project_brain.sql"),
            _dep("20_content_v3.sql"),
            _dep("21_publication_fleet.sql"),
            _dep("22_attribution_economics.sql"),
        ),
        migration=_dep("23_telegram_dashboard_reporting.sql"),
        manifest_env="PHASE8_BACKUP_MANIFEST",
        apply_flags={"TELEGRAM_V2": "false", "DASHBOARD_V3": "false"},
        rollback_flags={"TELEGRAM_V2": "false", "DASHBOARD_V3": "false"},
        confirm_env="CONFIRM_PHASE8_ROLLBACK",
        confirm_value="drop-empty-phase8-telegram-dashboard",
        created_tables=("telegram_contexts", "reports"),
    ),
    ScriptCase(
        case_id="phase10-expansion",
        apply_script=SCRIPTS / "apply-phase10-expansion-migration.sh",
        rollback_script=SCRIPTS / "rollback-phase10-expansion-migration.sh",
        dependencies=(
            _dep("18_orchestrator_control_plane.sql"),
            _dep("19_project_brain.sql"),
            _dep("20_content_v3.sql"),
            _dep("21_publication_fleet.sql"),
            _dep("22_attribution_economics.sql"),
            _dep("23_telegram_dashboard_reporting.sql"),
            _dep("24_white_pilot_canaries.sql"),
        ),
        migration=_dep("25_expansion_saas_hardening.sql"),
        manifest_env="PHASE10_BACKUP_MANIFEST",
        apply_flags={"EXPANSION_V10": "false"},
        rollback_flags={"EXPANSION_V10": "false"},
        confirm_env="CONFIRM_PHASE10_ROLLBACK",
        confirm_value="drop-empty-expansion-schema",
        created_tables=("workspace_risk_profiles", "usage_meter_events"),
    ),
)


def _prepare_schema_up_to(database_url: str, case: ScriptCase) -> None:
    with psycopg.connect(database_url, autocommit=True) as connection:
        if case.needs_base_domain:
            _prepare_database(connection)  # reset + roles + 16 + 17
        else:
            _reset_schema_and_roles(connection)
        for dependency in case.dependencies:
            connection.execute(dependency.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.case_id)
def test_postgres_apply_script_refuses_a_hot_flag_and_a_tampered_manifest(case, tmp_path):
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    _prepare_schema_up_to(database_url, case)
    manifest = _write_manifest(tmp_path)
    base_env = {**os.environ, "DATABASE_URL": database_url, case.manifest_env: str(manifest)}

    if case.apply_flags:
        hot_env = dict(base_env)
        # Flip exactly one guarded flag hot; the guard must refuse before psql runs.
        hot_flag_name = next(iter(case.apply_flags))
        hot_env.update(case.apply_flags)
        hot_env[hot_flag_name] = "true"
        hot = _run(case.apply_script, hot_env)
        assert hot.returncode != 0
        for table in case.created_tables:
            assert not _table_exists(database_url, table)

    cold_env = {**base_env, **case.apply_flags}
    _tamper_manifested_artifact(tmp_path)
    tampered = _run(case.apply_script, cold_env)
    assert tampered.returncode != 0
    for table in case.created_tables:
        assert not _table_exists(database_url, table)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.case_id)
def test_postgres_apply_script_applies_the_migration_for_real(case, tmp_path):
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    _prepare_schema_up_to(database_url, case)
    manifest = _write_manifest(tmp_path)
    env = {
        **os.environ,
        "DATABASE_URL": database_url,
        case.manifest_env: str(manifest),
        **case.apply_flags,
    }

    result = _run(case.apply_script, env)
    assert result.returncode == 0, result.stderr
    for table in case.created_tables:
        assert _table_exists(database_url, table)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.case_id)
def test_postgres_rollback_script_refuses_without_confirmation_or_a_hot_flag(case):
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    _prepare_schema_up_to(database_url, case)
    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute(case.migration.read_text(encoding="utf-8"))

    base_env = {**os.environ, "DATABASE_URL": database_url}

    missing_confirm = _run(case.rollback_script, {**base_env, **case.rollback_flags})
    assert missing_confirm.returncode != 0
    for table in case.created_tables:
        assert _table_exists(database_url, table)

    if case.rollback_flags:
        hot_env = dict(base_env)
        hot_flag_name = next(iter(case.rollback_flags))
        hot_env.update(case.rollback_flags)
        hot_env[hot_flag_name] = "true"
        hot_env[case.confirm_env] = case.confirm_value
        hot = _run(case.rollback_script, hot_env)
        assert hot.returncode != 0
        for table in case.created_tables:
            assert _table_exists(database_url, table)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.case_id)
def test_postgres_rollback_script_drops_the_empty_schema_for_real(case):
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    _prepare_schema_up_to(database_url, case)
    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute(case.migration.read_text(encoding="utf-8"))
    for table in case.created_tables:
        assert _table_exists(database_url, table)

    env = {
        **os.environ,
        "DATABASE_URL": database_url,
        **case.rollback_flags,
        case.confirm_env: case.confirm_value,
    }
    result = _run(case.rollback_script, env)
    assert result.returncode == 0, result.stderr
    for table in case.created_tables:
        assert not _table_exists(database_url, table)


# ── rls (13): grant-revert rollback, not a table-drop -- its own fixture ──


def test_postgres_rls_apply_script_refuses_a_tampered_manifest(tmp_path):
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    with psycopg.connect(database_url, autocommit=True) as connection:
        _reset_schema_and_roles(connection)
        connection.execute(
            "CREATE TABLE public.accounts (id BIGSERIAL PRIMARY KEY, secret TEXT NOT NULL)"
        )
        connection.execute(
            "GRANT ALL ON TABLE public.accounts TO anon, authenticated, service_role"
        )
    manifest = _write_manifest(tmp_path)
    _tamper_manifested_artifact(tmp_path)
    env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "RLS_BACKUP_MANIFEST": str(manifest),
    }
    result = _run(SCRIPTS / "apply-rls-migration.sh", env)
    assert result.returncode != 0
    with psycopg.connect(database_url, autocommit=True) as connection:
        flags = connection.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
            " WHERE oid = 'public.accounts'::regclass"
        ).fetchone()
    assert flags == (False, False)


def test_postgres_rls_apply_and_rollback_scripts_run_for_real(tmp_path):
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    with psycopg.connect(database_url, autocommit=True) as connection:
        _reset_schema_and_roles(connection)
        connection.execute(
            "CREATE TABLE public.accounts (id BIGSERIAL PRIMARY KEY, secret TEXT NOT NULL)"
        )
        connection.execute(
            "GRANT ALL ON TABLE public.accounts TO anon, authenticated, service_role"
        )
    manifest = _write_manifest(tmp_path)
    apply_env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "RLS_BACKUP_MANIFEST": str(manifest),
    }
    applied = _run(SCRIPTS / "apply-rls-migration.sh", apply_env)
    assert applied.returncode == 0, applied.stderr

    with psycopg.connect(database_url, autocommit=True) as connection:
        flags = connection.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
            " WHERE oid = 'public.accounts'::regclass"
        ).fetchone()
        assert flags == (True, True)
        for role in ("anon", "authenticated"):
            assert connection.execute(
                "SELECT has_table_privilege(%s, 'public.accounts', 'SELECT')", (role,)
            ).fetchone() == (False,)

    missing_confirm = _run(
        SCRIPTS / "rollback-rls-migration.sh", {**os.environ, "DATABASE_URL": database_url}
    )
    assert missing_confirm.returncode != 0
    with psycopg.connect(database_url, autocommit=True) as connection:
        flags = connection.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
            " WHERE oid = 'public.accounts'::regclass"
        ).fetchone()
        assert flags == (True, True)

    rollback_env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "CONFIRM_RLS_ROLLBACK": "restore-legacy-browser-access",
    }
    rolled_back = _run(SCRIPTS / "rollback-rls-migration.sh", rollback_env)
    assert rolled_back.returncode == 0, rolled_back.stderr
    with psycopg.connect(database_url, autocommit=True) as connection:
        flags = connection.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
            " WHERE oid = 'public.accounts'::regclass"
        ).fetchone()
        assert flags == (False, False)
        for role in ("anon", "authenticated"):
            assert connection.execute(
                "SELECT has_table_privilege(%s, 'public.accounts', 'SELECT')", (role,)
            ).fetchone() == (True,)


# ── integration-token (14): ADD COLUMN, not CREATE TABLE -- its own fixture ─


def _prepare_direct_publish_accounts(connection: object) -> None:
    _reset_schema_and_roles(connection)
    connection.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")  # type: ignore[attr-defined]
    connection.execute(  # type: ignore[attr-defined]
        """
        CREATE TABLE direct_publish_accounts (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            account_id TEXT,
            platform VARCHAR(50) NOT NULL,
            access_token TEXT,
            refresh_token TEXT,
            token_expires_at TIMESTAMPTZ,
            platform_user_id TEXT,
            platform_username TEXT,
            extra_data JSONB DEFAULT '{}',
            is_active BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMPTZ DEFAULT NOW(),
            updated_at TIMESTAMPTZ DEFAULT NOW()
        );
        INSERT INTO direct_publish_accounts (account_id, platform, access_token, extra_data)
        VALUES ('account-1', 'instagram', 'legacy-token', '{"ig_user_id":"ig-1"}');
        """
    )


def _credential_columns(database_url: str) -> set[str]:
    with psycopg.connect(database_url, autocommit=True) as connection:
        return {
            row[0]
            for row in connection.execute(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_schema = 'public' AND table_name = 'direct_publish_accounts'"
            ).fetchall()
        }


_TOKEN_COLUMNS = {
    "credentials_ciphertext",
    "credentials_key_id",
    "credentials_version",
    "credentials_encrypted_at",
    "credentials_legacy_compatible",
}


def test_postgres_integration_token_apply_script_refuses_a_hot_flag_and_a_tampered_manifest(
    tmp_path,
):
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_direct_publish_accounts(connection)
    manifest = _write_manifest(tmp_path)
    base_env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "INTEGRATION_TOKENS_BACKUP_MANIFEST": str(manifest),
    }

    _tamper_manifested_artifact(tmp_path)
    tampered = _run(SCRIPTS / "apply-integration-token-migration.sh", base_env)
    assert tampered.returncode != 0
    assert not (_TOKEN_COLUMNS <= _credential_columns(database_url))


def test_postgres_integration_token_apply_and_rollback_scripts_run_for_real(tmp_path):
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_direct_publish_accounts(connection)
    manifest = _write_manifest(tmp_path)
    apply_env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "INTEGRATION_TOKENS_BACKUP_MANIFEST": str(manifest),
    }
    applied = _run(SCRIPTS / "apply-integration-token-migration.sh", apply_env)
    assert applied.returncode == 0, applied.stderr
    assert _TOKEN_COLUMNS <= _credential_columns(database_url)

    missing_confirm = _run(
        SCRIPTS / "rollback-integration-token-migration.sh",
        {**os.environ, "DATABASE_URL": database_url, "ENCRYPTED_TOKENS_V2": "false"},
    )
    assert missing_confirm.returncode != 0
    assert _TOKEN_COLUMNS <= _credential_columns(database_url)

    hot_flag = _run(
        SCRIPTS / "rollback-integration-token-migration.sh",
        {
            **os.environ,
            "DATABASE_URL": database_url,
            "ENCRYPTED_TOKENS_V2": "true",
            "CONFIRM_INTEGRATION_TOKEN_ROLLBACK": "drop-encrypted-token-columns",
        },
    )
    assert hot_flag.returncode != 0
    assert _TOKEN_COLUMNS <= _credential_columns(database_url)

    rollback_env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "ENCRYPTED_TOKENS_V2": "false",
        "CONFIRM_INTEGRATION_TOKEN_ROLLBACK": "drop-encrypted-token-columns",
    }
    rolled_back = _run(SCRIPTS / "rollback-integration-token-migration.sh", rollback_env)
    assert rolled_back.returncode == 0, rolled_back.stderr
    assert not (_TOKEN_COLUMNS & _credential_columns(database_url))
