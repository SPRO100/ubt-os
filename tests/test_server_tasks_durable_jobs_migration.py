"""Static and PostgreSQL tests for server tasks and durable job leases."""
from __future__ import annotations

import os
from pathlib import Path
from uuid import UUID

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOMAIN_MIGRATION = ROOT / "deploy" / "16_domain_foundation.sql"
MIGRATION = ROOT / "deploy" / "17_server_tasks_durable_jobs.sql"
ROLLBACK = ROOT / "deploy" / "17_server_tasks_durable_jobs.rollback.sql"

OWNER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
OUTSIDER_ID = "f6580b4c-d240-4f83-9eaa-54ee8ff17582"
WORKSPACE_ID = "11111111-1111-4111-8111-111111111111"
OTHER_WORKSPACE_ID = "22222222-2222-4222-8222-222222222222"
PROJECT_ID = "33333333-3333-4333-8333-333333333333"
POLICY_ID = "44444444-4444-4444-8444-444444444444"
POLICY_VERSION_ID = "55555555-5555-4555-8555-555555555555"
TASK_ID = "66666666-6666-4666-8666-666666666666"
JOB_ID = "77777777-7777-4777-8777-777777777777"
DLQ_TASK_ID = "88888888-8888-4888-8888-888888888888"
DLQ_JOB_ID = "99999999-9999-4999-8999-999999999999"


def test_operations_migration_is_additive_leased_and_guarded():
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")

    for table in ("tasks", "jobs", "job_attempts", "dead_letter_jobs"):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
        assert f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY" in migration
    for function in (
        "create_task_v2",
        "approve_task_v2",
        "claim_job_v2",
        "heartbeat_job_v2",
        "complete_job_v2",
        "fail_job_v2",
        "reap_expired_jobs_v2",
    ):
        assert f"FUNCTION {function}" in migration
    assert "FOR UPDATE SKIP LOCKED" in migration
    assert "idx_jobs_running_concurrency" in migration
    assert "job_backoff_seconds_v2" in migration
    assert "run_deadline_at" in migration
    assert "WHEN unique_violation" in migration
    assert "vertical_configs" not in migration
    assert "Rollback blocked: Phase 2 operational data exists" in rollback


def _prepare_database(connection: object) -> None:
    connection.execute("DROP SCHEMA public CASCADE")  # type: ignore[attr-defined]
    connection.execute("CREATE SCHEMA public")  # type: ignore[attr-defined]
    connection.execute(  # type: ignore[attr-defined]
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
    connection.execute(  # type: ignore[attr-defined]
        DOMAIN_MIGRATION.read_text(encoding="utf-8")
    )
    connection.execute(MIGRATION.read_text(encoding="utf-8"))  # type: ignore[attr-defined]
    connection.execute(MIGRATION.read_text(encoding="utf-8"))  # type: ignore[attr-defined]


def _create_domain(connection: object) -> None:
    connection.execute("SET ROLE service_role")  # type: ignore[attr-defined]
    try:
        connection.execute(  # type: ignore[attr-defined]
            "SELECT id FROM create_workspace_v2(%s, %s, %s, %s)",
            (WORKSPACE_ID, OWNER_ID, "owner-space", "Owner Space"),
        ).fetchone()
        connection.execute(  # type: ignore[attr-defined]
            "SELECT id FROM create_workspace_v2(%s, %s, %s, %s)",
            (
                OTHER_WORKSPACE_ID,
                OUTSIDER_ID,
                "outsider-space",
                "Outsider Space",
            ),
        ).fetchone()
        connection.execute(  # type: ignore[attr-defined]
            """
            SELECT id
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
    finally:
        connection.execute("RESET ROLE")  # type: ignore[attr-defined]


def _create_and_approve(
    connection: object,
    task_id: str,
    job_id: str,
    title: str,
) -> None:
    connection.execute("SET ROLE service_role")  # type: ignore[attr-defined]
    try:
        connection.execute(  # type: ignore[attr-defined]
            """
            SELECT id
            FROM create_task_v2(
                %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb
            )
            """,
            (
                task_id,
                WORKSPACE_ID,
                PROJECT_ID,
                OWNER_ID,
                "content_pipeline",
                title,
                "Approved white-pilot task",
                "Create, check, then publish",
                '{"vertical":"tourism","geo":"RU"}',
            ),
        ).fetchone()
        connection.execute(  # type: ignore[attr-defined]
            """
            SELECT task_id, job_id, task_status, job_status
            FROM approve_task_v2(
                %s, %s, %s, %s, 1, %s, %s, %s
            )
            """,
            (
                task_id,
                job_id,
                WORKSPACE_ID,
                OWNER_ID,
                "task.pipeline",
                job_id,
                f"{WORKSPACE_ID}:task.pipeline",
            ),
        ).fetchone()
    finally:
        connection.execute("RESET ROLE")  # type: ignore[attr-defined]


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL integration",
)
def test_postgres_job_survives_restart_and_enforces_leases_retry_and_rls():
    psycopg = pytest.importorskip("psycopg")
    database_url = os.environ["RLS_TEST_DATABASE_URL"]

    with psycopg.connect(database_url, autocommit=True) as first_connection:
        _prepare_database(first_connection)
        _create_domain(first_connection)
        _create_and_approve(
            first_connection,
            TASK_ID,
            JOB_ID,
            "Persist across worker restart",
        )
        queued = first_connection.execute(
            "SELECT status, attempts_count FROM jobs WHERE id = %s",
            (JOB_ID,),
        ).fetchone()
        assert queued == ("queued", 0)

    # A new database connection represents a restarted worker process. The
    # queued row must still be claimable because Postgres, not memory, owns it.
    with psycopg.connect(database_url, autocommit=True) as restarted_worker:
        restarted_worker.execute("SET ROLE service_role")
        try:
            claimed = restarted_worker.execute(
                """
                SELECT id, status, lease_token, attempts_count
                FROM claim_job_v2(%s, 60, %s)
                """,
                ("worker-after-restart", "task.pipeline"),
            ).fetchone()
            assert claimed is not None
            job_id, status, lease_token, attempts = claimed
            assert job_id == UUID(JOB_ID)
            assert status == "running"
            assert attempts == 1
            assert lease_token is not None

            heartbeat = restarted_worker.execute(
                """
                SELECT status
                FROM heartbeat_job_v2(%s, %s, 120)
                """,
                (JOB_ID, lease_token),
            ).fetchone()
            assert heartbeat == ("running",)

            completed = restarted_worker.execute(
                """
                SELECT status
                FROM complete_job_v2(%s, %s, %s::jsonb)
                """,
                (JOB_ID, lease_token, '{"artifact_id":"safe-result"}'),
            ).fetchone()
            assert completed == ("succeeded",)
            task = restarted_worker.execute(
                "SELECT status, version FROM tasks WHERE id = %s",
                (TASK_ID,),
            ).fetchone()
            assert task == ("done", 4)
        finally:
            restarted_worker.execute("RESET ROLE")

        _create_and_approve(
            restarted_worker,
            DLQ_TASK_ID,
            DLQ_JOB_ID,
            "Exhaust retry budget",
        )
        restarted_worker.execute("SET ROLE service_role")
        try:
            restarted_worker.execute(
                "UPDATE jobs SET max_attempts = 1 WHERE id = %s",
                (DLQ_JOB_ID,),
            )
            failed_claim = restarted_worker.execute(
                """
                SELECT lease_token
                FROM claim_job_v2(%s, 60, %s)
                """,
                ("worker-dlq", "task.pipeline"),
            ).fetchone()
            assert failed_claim is not None
            failed = restarted_worker.execute(
                """
                SELECT status
                FROM fail_job_v2(%s, %s, %s, %s)
                """,
                (
                    DLQ_JOB_ID,
                    failed_claim[0],
                    "provider_timeout",
                    "Provider timed out without returning a result",
                ),
            ).fetchone()
            assert failed == ("dead_letter",)
            dlq = restarted_worker.execute(
                """
                SELECT attempts_count, error_code
                FROM dead_letter_jobs
                WHERE job_id = %s
                """,
                (DLQ_JOB_ID,),
            ).fetchone()
            assert dlq == (1, "provider_timeout")
        finally:
            restarted_worker.execute("RESET ROLE")

        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            restarted_worker.execute(
                """
                INSERT INTO tasks (
                    id,
                    workspace_id,
                    project_id,
                    task_type,
                    title,
                    created_by_auth_user_id
                ) VALUES (
                    gen_random_uuid(),
                    %s,
                    %s,
                    'content_pipeline',
                    'Cross tenant task',
                    %s
                )
                """,
                (OTHER_WORKSPACE_ID, PROJECT_ID, OUTSIDER_ID),
            )

        restarted_worker.execute("SET ROLE authenticated")
        restarted_worker.execute(
            "SELECT set_config('request.jwt.claim.sub', %s, false)",
            (OWNER_ID,),
        )
        try:
            visible_tasks = restarted_worker.execute(
                "SELECT title FROM tasks ORDER BY title"
            ).fetchall()
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                restarted_worker.execute(
                    """
                    INSERT INTO tasks (
                        id,
                        workspace_id,
                        task_type,
                        title,
                        created_by_auth_user_id
                    ) VALUES (
                        gen_random_uuid(),
                        %s,
                        'content_pipeline',
                        'Direct browser write',
                        %s
                    )
                    """,
                    (WORKSPACE_ID, OWNER_ID),
                )
        finally:
            restarted_worker.execute("RESET ROLE")
        assert visible_tasks == [
            ("Exhaust retry budget",),
            ("Persist across worker restart",),
        ]

        restarted_worker.execute("SET ROLE anon")
        try:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                restarted_worker.execute("SELECT * FROM tasks")
        finally:
            restarted_worker.execute("RESET ROLE")

        with pytest.raises(psycopg.errors.RaiseException):
            restarted_worker.execute(ROLLBACK.read_text(encoding="utf-8"))
        restarted_worker.rollback()

        restarted_worker.execute("TRUNCATE tasks CASCADE")
        rollback = ROLLBACK.read_text(encoding="utf-8")
        restarted_worker.execute(rollback)
        restarted_worker.execute(rollback)
        assert restarted_worker.execute(
            """
            SELECT to_regclass('public.tasks'),
                   to_regclass('public.jobs'),
                   to_regclass('public.job_attempts'),
                   to_regclass('public.dead_letter_jobs')
            """
        ).fetchone() == (None, None, None, None)
