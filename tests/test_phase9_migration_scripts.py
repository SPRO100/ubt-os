"""Real execution tests for the Phase 9 migration/rollback shell scripts.

test_white_pilot_rollout.py checks scripts/apply-phase9-white-pilot-migration.sh
and scripts/rollback-phase9-white-pilot-migration.sh by grepping their *text*
for the right guard phrases -- catches a deleted guard, proves nothing about
what the script does when it runs. test_white_pilot_migration.py proves the
underlying SQL's own behavior (migration 24 applies; its rollback SQL raises
when history exists) but always executes that SQL directly through psycopg,
never through the two shell scripts that gate it behind WHITE_PILOTS_V9, a
checksummed backup manifest, and an explicit rollback confirmation. Nothing in
this repository had ever actually run either script before this file --
the same gap test_backup_restore_scripts.py closed for
scripts/backup-before-migration.sh (C7, ARL-0104).

These tests run against the same ephemeral Postgres 16 already in scope for
the RLS integration tests (RLS_TEST_DATABASE_URL) -- no new external resource.
The "rollback refuses when history exists" property is deliberately left to
test_white_pilot_migration.py's direct-SQL assertion rather than duplicated
here: reproducing it through the script would require building a full pilot
profile fixture (project/market/campaign/tracking link/conversion definition)
solely to prove a guard this file already covers at the SQL layer, for a
shell-script detail (psql's exit code carrying the failure through) that adds
little beyond what the checksum- and flag-refusal tests below already show
about the script's plumbing.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import psycopg
import pytest

from tests.test_server_tasks_durable_jobs_migration import _create_domain, _prepare_database
from tests.test_white_pilot_migration import DEPENDENCIES, MIGRATION

REPO_ROOT = Path(__file__).resolve().parents[1]
APPLY_SCRIPT = REPO_ROOT / "scripts" / "apply-phase9-white-pilot-migration.sh"
ROLLBACK_SCRIPT = REPO_ROOT / "scripts" / "rollback-phase9-white-pilot-migration.sh"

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


def _prepare_pre_phase9_schema(database_url: str) -> None:
    with psycopg.connect(database_url, autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        for migration in DEPENDENCIES:
            connection.execute(migration.read_text(encoding="utf-8"))


def _table_exists(database_url: str, table: str) -> bool:
    with psycopg.connect(database_url, autocommit=True) as connection:
        row = connection.execute(
            "SELECT to_regclass(%s)", (f"public.{table}",)
        ).fetchone()
        return row[0] is not None


def test_postgres_apply_script_refuses_a_hot_flag_and_a_tampered_manifest(tmp_path):
    """Both refusals must happen before psql ever touches the database."""
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    _prepare_pre_phase9_schema(database_url)
    manifest = _write_manifest(tmp_path)
    base_env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "PHASE9_BACKUP_MANIFEST": str(manifest),
    }

    hot = _run(APPLY_SCRIPT, {**base_env, "WHITE_PILOTS_V9": "true"})
    assert hot.returncode != 0
    assert not _table_exists(database_url, "white_pilot_profiles")

    # Tamper with the backed-up artifact after its manifest was written --
    # sha256sum --check must catch this before the script ever runs psql.
    (tmp_path / "backup.dump").write_bytes(b"tampered after the manifest was written")
    tampered = _run(APPLY_SCRIPT, {**base_env, "WHITE_PILOTS_V9": "false"})
    assert tampered.returncode != 0
    assert not _table_exists(database_url, "white_pilot_profiles")


def test_postgres_apply_script_applies_migration_24_for_real(tmp_path):
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    _prepare_pre_phase9_schema(database_url)
    manifest = _write_manifest(tmp_path)
    env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "PHASE9_BACKUP_MANIFEST": str(manifest),
        "WHITE_PILOTS_V9": "false",
    }

    result = _run(APPLY_SCRIPT, env)
    assert result.returncode == 0, result.stderr
    assert _table_exists(database_url, "white_pilot_profiles")
    assert _table_exists(database_url, "white_pilot_canary_runs")


def test_postgres_rollback_script_refuses_without_confirmation_or_a_hot_flag():
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    _prepare_pre_phase9_schema(database_url)
    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute(MIGRATION.read_text(encoding="utf-8"))

    base_env = {**os.environ, "DATABASE_URL": database_url}

    missing_confirm = _run(ROLLBACK_SCRIPT, {**base_env, "WHITE_PILOTS_V9": "false"})
    assert missing_confirm.returncode != 0
    assert _table_exists(database_url, "white_pilot_profiles")

    hot_flag = _run(
        ROLLBACK_SCRIPT,
        {
            **base_env,
            "WHITE_PILOTS_V9": "true",
            "CONFIRM_PHASE9_ROLLBACK": "drop-empty-white-pilot-schema",
        },
    )
    assert hot_flag.returncode != 0
    assert _table_exists(database_url, "white_pilot_profiles")


def test_postgres_rollback_script_drops_the_empty_schema_for_real():
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    _prepare_pre_phase9_schema(database_url)
    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute(MIGRATION.read_text(encoding="utf-8"))
    assert _table_exists(database_url, "white_pilot_profiles")

    env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "WHITE_PILOTS_V9": "false",
        "CONFIRM_PHASE9_ROLLBACK": "drop-empty-white-pilot-schema",
    }
    result = _run(ROLLBACK_SCRIPT, env)
    assert result.returncode == 0, result.stderr
    assert not _table_exists(database_url, "white_pilot_profiles")
    assert not _table_exists(database_url, "white_pilot_canary_runs")
