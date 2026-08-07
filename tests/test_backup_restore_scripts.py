"""Real execution tests for scripts/backup-before-migration.sh.

Every other backup/restore/rollback script in this repository is checked by
grepping its text for the right guard phrases (test_white_pilot_rollout.py,
test_rls_migration.py) — useful for catching a guard that was deleted, but it
proves nothing about what the script actually does when it runs. C7's E1
acceptance criterion 3 ("Failure tests never create false success or lose
append-only history") and criterion 4 ("Rollback and restore tools refuse
ambiguous/destructive targets") are claims about behavior, not about text
containing certain substrings.

These tests run the real script against the same ephemeral Postgres 16
service CI already starts for `pytest tests/` (`RLS_TEST_DATABASE_URL`), so
no new external resource or Deferred Infrastructure Register row is needed —
this is the identical database already in scope for the RLS integration
tests, not the off-host encrypted store DIR-024 defers.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "backup-before-migration.sh"

pytestmark = pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)


def _run(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_postgres_backup_produces_an_independently_verifiable_encrypted_backup(tmp_path):
    database_url = os.environ["RLS_TEST_DATABASE_URL"]
    backup_dir = tmp_path / "backups"
    passphrase = "test-only-passphrase-not-a-real-secret"  # secret-scan: allow — throwaway test fixture value
    env = {**os.environ, "DATABASE_URL": database_url, "BACKUP_ENCRYPTION_PASSPHRASE": passphrase, "BACKUP_DIR": str(backup_dir)}

    result = _run(env)
    assert result.returncode == 0, result.stderr

    produced = sorted(backup_dir.iterdir())
    assert len(produced) == 3
    data_files = [path for path in produced if path.name.endswith(".dump.enc")]
    schema_files = [path for path in produced if path.name.endswith(".schema.sql.enc")]
    manifest_files = [path for path in produced if path.name.endswith(".sha256")]
    assert len(data_files) == len(schema_files) == len(manifest_files) == 1

    # Independently re-verify the checksum manifest and the decrypted dump,
    # rather than trusting the script's own internal check.
    checksum = subprocess.run(
        ["sha256sum", "--check", manifest_files[0].name],
        cwd=backup_dir,
        capture_output=True,
        text=True,
    )
    assert checksum.returncode == 0, checksum.stderr

    decrypt = subprocess.run(
        ["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-pass", f"pass:{passphrase}", "-in", str(data_files[0])],
        capture_output=True,
    )
    assert decrypt.returncode == 0, decrypt.stderr
    listing = subprocess.run(["pg_restore", "--list"], input=decrypt.stdout, capture_output=True)
    assert listing.returncode == 0, listing.stderr
    # A real dump's TOC always names at least the schema-creation entries;
    # an empty/corrupt archive would list nothing.
    assert listing.stdout.strip()


def test_backup_never_leaves_a_partial_artifact_when_pg_dump_cannot_connect(tmp_path):
    """The ERR trap's cleanup must actually run, not just be present as text.

    pg_dump fails immediately against an unreachable port; under
    `pipefail` that failure propagates through the `| encrypt_stream >`
    pipeline, firing the trap. A partial, unverifiable file left on disk
    here would be indistinguishable from a real backup to anything that
    only checks "does a file with this name exist" — exactly the false
    success criterion 3 forbids.
    """
    unreachable_url = "postgresql://postgres:postgres@localhost:1/does-not-exist"  # secret-scan: allow — throwaway, unreachable-port fixture
    backup_dir = tmp_path / "backups"
    env = {**os.environ, "DATABASE_URL": unreachable_url, "BACKUP_ENCRYPTION_PASSPHRASE": "irrelevant-for-this-path", "BACKUP_DIR": str(backup_dir)}

    result = _run(env)
    assert result.returncode != 0

    assert not backup_dir.exists() or list(backup_dir.iterdir()) == []
