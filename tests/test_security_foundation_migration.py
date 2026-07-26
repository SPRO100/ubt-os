"""Static and PostgreSQL tests for audit and Telegram identity foundation."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "deploy" / "15_security_audit_telegram_identity.sql"
ROLLBACK = (
    ROOT / "deploy" / "15_security_audit_telegram_identity.rollback.sql"
)


def test_security_foundation_schema_is_additive_private_and_append_only():
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")

    assert "CREATE TABLE IF NOT EXISTS security_audit_events" in migration
    assert "CREATE TABLE IF NOT EXISTS telegram_identity_bindings" in migration
    assert "prevent_security_audit_event_mutation" in migration
    assert "BEFORE UPDATE OR DELETE ON security_audit_events" in migration
    assert "ENABLE ROW LEVEL SECURITY" in migration
    assert "FORCE ROW LEVEL SECURITY" in migration
    assert "REVOKE ALL PRIVILEGES" in migration
    assert "GRANT SELECT, INSERT ON TABLE security_audit_events" in migration
    assert "GRANT SELECT, INSERT, UPDATE ON TABLE" in migration
    assert "idx_telegram_identity_active_telegram_user" in migration
    assert "WHERE status = 'active'" in migration
    assert "DROP TABLE" not in migration
    assert "Rollback blocked: security audit events exist" in rollback
    assert "Rollback blocked: Telegram identity bindings exist" in rollback


def test_migration_scripts_require_backup_and_guard_destructive_rollback():
    apply_script = (
        ROOT / "scripts" / "apply-security-foundation-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_script = (
        ROOT / "scripts" / "rollback-security-foundation-migration.sh"
    ).read_text(encoding="utf-8")

    assert "SECURITY_FOUNDATION_BACKUP_MANIFEST" in apply_script
    assert "sha256sum --check" in apply_script
    assert "15_security_audit_telegram_identity.sql" in apply_script
    assert 'SECURITY_AUDIT_V2:-}" != "false"' in rollback_script
    assert "CONFIRM_SECURITY_FOUNDATION_ROLLBACK" in rollback_script
    assert "15_security_audit_telegram_identity.rollback.sql" in rollback_script


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_security_foundation_enforces_privacy_and_safe_rollback():
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute("DROP SCHEMA public CASCADE")
        connection.execute("CREATE SCHEMA public")
        connection.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
        connection.execute(
            """
            DO $roles$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_roles WHERE rolname = 'anon'
                ) THEN
                    CREATE ROLE anon;
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM pg_roles WHERE rolname = 'authenticated'
                ) THEN
                    CREATE ROLE authenticated;
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM pg_roles WHERE rolname = 'service_role'
                ) THEN
                    CREATE ROLE service_role BYPASSRLS;
                ELSE
                    ALTER ROLE service_role BYPASSRLS;
                END IF;
            END
            $roles$;
            GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
            """
        )

        migration = MIGRATION.read_text(encoding="utf-8")
        connection.execute(migration)
        connection.execute(migration)

        rls = dict(
            connection.execute(
                """
                SELECT relname, relrowsecurity AND relforcerowsecurity
                FROM pg_class
                WHERE relname IN (
                    'security_audit_events',
                    'telegram_identity_bindings'
                )
                """
            ).fetchall()
        )
        assert rls == {
            "security_audit_events": True,
            "telegram_identity_bindings": True,
        }

        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("SET ROLE anon")
            try:
                connection.execute("SELECT * FROM security_audit_events")
            finally:
                connection.execute("RESET ROLE")

        event_key = "a" * 64
        connection.execute("SET ROLE service_role")
        try:
            connection.execute(
                """
                INSERT INTO security_audit_events (
                    event_key,
                    event_type,
                    actor_type,
                    actor_id,
                    trace_id,
                    outcome
                ) VALUES (
                    %s,
                    'dashboard.account-create',
                    'dashboard_user',
                    'user-1',
                    'trace-1',
                    'succeeded'
                )
                """,
                (event_key,),
            )
            connection.execute(
                """
                INSERT INTO telegram_identity_bindings (
                    telegram_user_id,
                    auth_user_id
                ) VALUES (
                    123456789,
                    '8b58fd08-4b75-46b9-965d-c61c4c4dce8a'
                )
                """
            )
        finally:
            connection.execute("RESET ROLE")

        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(
                """
                UPDATE security_audit_events
                SET outcome = 'failed'
                WHERE event_key = %s
                """,
                (event_key,),
            )
        with pytest.raises(psycopg.errors.CheckViolation):
            connection.execute(
                """
                INSERT INTO telegram_identity_bindings (
                    telegram_user_id,
                    auth_user_id
                ) VALUES (
                    -1,
                    'f6580b4c-d240-4f83-9eaa-54ee8ff17582'
                )
                """
            )
        connection.execute("SET ROLE service_role")
        try:
            connection.execute(
                """
                UPDATE telegram_identity_bindings
                SET status = 'revoked', revoked_at = NOW()
                WHERE telegram_user_id = 123456789
                """
            )
            connection.execute(
                """
                INSERT INTO telegram_identity_bindings (
                    telegram_user_id,
                    auth_user_id
                ) VALUES (
                    123456789,
                    '8b58fd08-4b75-46b9-965d-c61c4c4dce8a'
                )
                """
            )
        finally:
            connection.execute("RESET ROLE")
        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
        connection.rollback()

        connection.execute("TRUNCATE security_audit_events")
        connection.execute("TRUNCATE telegram_identity_bindings")
        rollback = ROLLBACK.read_text(encoding="utf-8")
        connection.execute(rollback)
        connection.execute(rollback)
        assert connection.execute(
            """
            SELECT to_regclass('public.security_audit_events'),
                   to_regclass('public.telegram_identity_bindings')
            """
        ).fetchone() == (None, None)
