"""Static and PostgreSQL tests for encrypted credential schema migration."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATION = REPO_ROOT / "deploy" / "14_encrypt_integration_credentials.sql"
ROLLBACK = (
    REPO_ROOT / "deploy" / "14_encrypt_integration_credentials.rollback.sql"
)


def test_encrypted_credential_migration_is_additive_and_guarded():
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")

    assert "ADD COLUMN IF NOT EXISTS credentials_ciphertext" in migration
    assert "credentials_key_id" in migration
    assert "credentials_version" in migration
    assert "credentials_encrypted_at" in migration
    assert "credentials_legacy_compatible" in migration
    assert "credentials_version = 1" in migration
    assert "CREATE INDEX IF NOT EXISTS" in migration
    assert "DROP COLUMN" not in migration
    assert "encrypted-only credential rows exist" in rollback
    assert "NOT credentials_legacy_compatible" in rollback


def test_migration_scripts_require_backup_and_explicit_rollback():
    apply_script = (
        REPO_ROOT / "scripts" / "apply-integration-token-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_script = (
        REPO_ROOT / "scripts" / "rollback-integration-token-migration.sh"
    ).read_text(encoding="utf-8")
    preflight = (
        REPO_ROOT / "scripts" / "integration-token-preflight.sh"
    ).read_text(encoding="utf-8")

    assert "INTEGRATION_TOKENS_BACKUP_MANIFEST" in apply_script
    assert "sha256sum --check" in apply_script
    assert "14_encrypt_integration_credentials.sql" in apply_script
    assert 'ENCRYPTED_TOKENS_V2:-}" != "false"' in rollback_script
    assert "CONFIRM_INTEGRATION_TOKEN_ROLLBACK" in rollback_script
    assert "14_encrypt_integration_credentials.rollback.sql" in rollback_script
    assert "python -m ubt_os.cli.integration_tokens verify" in preflight


def test_keyring_is_wired_only_to_server_containers():
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    dashboard_package = (
        REPO_ROOT / "dashboard" / "package.json"
    ).read_text(encoding="utf-8")
    bundle_guard = (
        REPO_ROOT / "dashboard" / "scripts" / "check-bff-bundle.mjs"
    ).read_text(encoding="utf-8")

    assert compose.count("\n      INTEGRATION_TOKEN_KEYRING_JSON:") == 1
    assert compose.count("\n      INTEGRATION_TOKEN_ACTIVE_KEY_ID:") == 1
    assert "INTEGRATION_TOKEN_KEYRING_JSON" not in dashboard_package
    assert "INTEGRATION_TOKEN_ACTIVE_KEY_ID" not in dashboard_package
    assert "'INTEGRATION_TOKEN_KEYRING_JSON'" in bundle_guard
    assert "'INTEGRATION_TOKEN_ACTIVE_KEY_ID'" in bundle_guard


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_encrypted_credential_migration_and_safe_rollback():
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute("DROP SCHEMA public CASCADE")
        connection.execute("CREATE SCHEMA public")
        connection.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
        connection.execute(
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
            INSERT INTO direct_publish_accounts (
                account_id,
                platform,
                access_token,
                extra_data
            ) VALUES (
                'account-1',
                'instagram',
                'legacy-token',
                '{"ig_user_id":"ig-1"}'
            );
            """
        )

        migration = MIGRATION.read_text(encoding="utf-8")
        connection.execute(migration)
        connection.execute(migration)

        columns = {
            row[0]
            for row in connection.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = 'direct_publish_accounts'
                """
            ).fetchall()
        }
        assert {
            "credentials_ciphertext",
            "credentials_key_id",
            "credentials_version",
            "credentials_encrypted_at",
            "credentials_legacy_compatible",
        } <= columns

        with pytest.raises(psycopg.errors.CheckViolation):
            connection.execute(
                """
                UPDATE direct_publish_accounts
                SET credentials_ciphertext = repeat('x', 40)
                """
            )

        connection.execute(
            """
            UPDATE direct_publish_accounts
            SET credentials_ciphertext = repeat('x', 40),
                credentials_key_id = 'key-1',
                credentials_version = 1,
                credentials_encrypted_at = NOW()
            """
        )
        connection.execute(ROLLBACK.read_text(encoding="utf-8"))

        connection.execute(migration)
        connection.execute(
            """
            UPDATE direct_publish_accounts
            SET credentials_ciphertext = repeat('x', 40),
                credentials_key_id = 'key-1',
                credentials_version = 1,
                credentials_encrypted_at = NOW(),
                credentials_legacy_compatible = FALSE
            """
        )
        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
