"""Static and PostgreSQL integration tests for Phase 2 domain tenancy."""
from __future__ import annotations

import os
from pathlib import Path
from uuid import UUID

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "deploy" / "16_domain_foundation.sql"
ROLLBACK = ROOT / "deploy" / "16_domain_foundation.rollback.sql"

OWNER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
MEMBER_ID = "9f43ad6f-11ef-4b4c-81b4-4c8f52bd70f1"
OUTSIDER_ID = "f6580b4c-d240-4f83-9eaa-54ee8ff17582"
WORKSPACE_ID = "11111111-1111-4111-8111-111111111111"
OTHER_WORKSPACE_ID = "22222222-2222-4222-8222-222222222222"
PROJECT_ID = "33333333-3333-4333-8333-333333333333"
POLICY_ID = "44444444-4444-4444-8444-444444444444"
POLICY_VERSION_ID = "55555555-5555-4555-8555-555555555555"
SECOND_POLICY_VERSION_ID = "66666666-6666-4666-8666-666666666666"


def test_domain_migration_is_additive_tenant_scoped_and_versioned():
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")

    for table in (
        "roles",
        "monetization_models",
        "workspaces",
        "workspace_members",
        "workspace_settings",
        "usage_quotas",
        "feature_flags",
        "projects",
        "markets",
        "sources",
        "source_connections",
        "offers",
        "campaigns",
        "project_policies",
        "policy_versions",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
    for model in (
        "CPL",
        "CPA",
        "CPS",
        "REV_SHARE",
        "CPC",
        "CPM",
        "FIXED_REWARD",
        "DIRECT_LEAD",
        "MARGIN",
        "SUBSCRIPTION",
        "CUSTOM",
    ):
        assert f"('{model}'" in migration
    assert "vertical_configs" not in rollback
    assert "CREATE POLICY" in migration
    assert "is_active_workspace_member(workspace_id)" in migration
    assert "prevent_policy_version_mutation" in migration
    assert "create_workspace_v2" in migration
    assert "create_project_v2" in migration
    assert "append_project_policy_v2" in migration
    assert "Rollback blocked: canonical workspace data exists" in rollback


def _set_role_and_subject(connection: object, role: str, subject: str) -> None:
    connection.execute(f"SET ROLE {role}")  # type: ignore[attr-defined]
    connection.execute(  # type: ignore[attr-defined]
        "SELECT set_config('request.jwt.claim.sub', %s, false)",
        (subject,),
    )


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_domain_foundation_enforces_isolation_and_policy_history():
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
            GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
            """
        )

        migration = MIGRATION.read_text(encoding="utf-8")
        connection.execute(migration)
        connection.execute(migration)

        connection.execute("SET ROLE service_role")
        try:
            workspace = connection.execute(
                """
                SELECT id, slug
                FROM create_workspace_v2(%s, %s, %s, %s)
                """,
                (WORKSPACE_ID, OWNER_ID, "owner-space", "Owner Space"),
            ).fetchone()
            connection.execute(
                """
                SELECT id
                FROM create_workspace_v2(%s, %s, %s, %s)
                """,
                (
                    OTHER_WORKSPACE_ID,
                    OUTSIDER_ID,
                    "outsider-space",
                    "Outsider Space",
                ),
            ).fetchone()
            project = connection.execute(
                """
                SELECT id, workspace_id
                FROM create_project_v2(
                    %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s
                )
                """,
                (
                    PROJECT_ID,
                    WORKSPACE_ID,
                    POLICY_ID,
                    POLICY_VERSION_ID,
                    OWNER_ID,
                    "tourism",
                    "Tourism",
                    "White pilot",
                    '{"goal":"qualified inbound leads"}',
                    "Initial policy",
                ),
            ).fetchone()
            connection.execute(
                """
                INSERT INTO workspace_members (
                    workspace_id,
                    auth_user_id,
                    role_key,
                    status,
                    joined_at
                ) VALUES (%s, %s, 'editor', 'active', NOW())
                """,
                (WORKSPACE_ID, MEMBER_ID),
            )
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                connection.execute(
                    """
                    INSERT INTO markets (
                        id,
                        workspace_id,
                        project_id,
                        name,
                        geo_country_codes,
                        languages,
                        timezone
                    ) VALUES (
                        '77777777-7777-4777-8777-777777777777',
                        %s,
                        %s,
                        'Cross tenant',
                        ARRAY['RU'],
                        ARRAY['ru-RU'],
                        'Europe/Moscow'
                    )
                    """,
                    (OTHER_WORKSPACE_ID, PROJECT_ID),
                )
        finally:
            connection.execute("RESET ROLE")

        assert workspace == (UUID(WORKSPACE_ID), "owner-space")
        assert project == (
            UUID(PROJECT_ID),
            UUID(WORKSPACE_ID),
        )

        _set_role_and_subject(connection, "authenticated", OWNER_ID)
        try:
            visible_workspaces = connection.execute(
                "SELECT slug FROM workspaces ORDER BY slug"
            ).fetchall()
            visible_projects = connection.execute(
                "SELECT name FROM projects ORDER BY name"
            ).fetchall()
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute(
                    """
                    INSERT INTO projects (
                        id,
                        workspace_id,
                        slug,
                        name,
                        created_by_auth_user_id
                    ) VALUES (
                        gen_random_uuid(),
                        %s,
                        'direct-write',
                        'Direct write',
                        %s
                    )
                    """,
                    (WORKSPACE_ID, OWNER_ID),
                )
        finally:
            connection.execute("RESET ROLE")
        assert visible_workspaces == [("owner-space",)]
        assert visible_projects == [("Tourism",)]

        _set_role_and_subject(connection, "authenticated", MEMBER_ID)
        try:
            member_workspaces = connection.execute(
                "SELECT slug FROM workspaces ORDER BY slug"
            ).fetchall()
            member_projects = connection.execute(
                "SELECT name FROM projects ORDER BY name"
            ).fetchall()
        finally:
            connection.execute("RESET ROLE")
        assert member_workspaces == [("owner-space",)]
        assert member_projects == [("Tourism",)]

        _set_role_and_subject(connection, "authenticated", OUTSIDER_ID)
        try:
            outsider_workspaces = connection.execute(
                "SELECT slug FROM workspaces ORDER BY slug"
            ).fetchall()
            outsider_projects = connection.execute(
                "SELECT name FROM projects ORDER BY name"
            ).fetchall()
        finally:
            connection.execute("RESET ROLE")
        assert outsider_workspaces == [("outsider-space",)]
        assert outsider_projects == []

        connection.execute("SET ROLE anon")
        try:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute("SELECT * FROM workspaces")
        finally:
            connection.execute("RESET ROLE")

        connection.execute("SET ROLE service_role")
        try:
            all_workspaces = connection.execute(
                "SELECT count(*) FROM workspaces"
            ).fetchone()
            second_version = connection.execute(
                """
                SELECT version
                FROM append_project_policy_v2(
                    %s, %s, %s, %s, %s::jsonb, %s, %s
                )
                """,
                (
                    SECOND_POLICY_VERSION_ID,
                    WORKSPACE_ID,
                    PROJECT_ID,
                    OWNER_ID,
                    '{"goal":"qualified applications"}',
                    "Improve qualified outcome",
                    False,
                ),
            ).fetchone()
        finally:
            connection.execute("RESET ROLE")
        assert all_workspaces == (2,)
        assert second_version == (2,)

        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(
                """
                UPDATE policy_versions
                SET reason = 'history rewrite'
                WHERE id = %s
                """,
                (POLICY_VERSION_ID,),
            )

        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(ROLLBACK.read_text(encoding="utf-8"))
        connection.rollback()

        connection.execute("TRUNCATE workspaces CASCADE")
        rollback = ROLLBACK.read_text(encoding="utf-8")
        connection.execute(rollback)
        connection.execute(rollback)
        assert connection.execute(
            """
            SELECT to_regclass('public.workspaces'),
                   to_regclass('public.projects'),
                   to_regclass('public.policy_versions')
            """
        ).fetchone() == (None, None, None)
