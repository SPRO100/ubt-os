-- Compensation for 17_server_tasks_durable_jobs.sql.
-- Operational data is never discarded implicitly.

BEGIN;

DO $rollback_guard$
DECLARE
    table_name TEXT;
    has_rows BOOLEAN;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'tasks',
        'jobs',
        'job_attempts',
        'dead_letter_jobs'
    ]
    LOOP
        IF to_regclass('public.' || table_name) IS NOT NULL THEN
            EXECUTE format(
                'SELECT EXISTS (SELECT 1 FROM %I LIMIT 1)',
                table_name
            )
            INTO has_rows;
            IF has_rows THEN
                RAISE EXCEPTION
                    'Rollback blocked: Phase 2 operational data exists';
            END IF;
        END IF;
    END LOOP;
END
$rollback_guard$;

DROP FUNCTION IF EXISTS fail_job_v2(UUID, UUID, TEXT, TEXT);
DROP FUNCTION IF EXISTS complete_job_v2(UUID, UUID, JSONB);
DROP FUNCTION IF EXISTS heartbeat_job_v2(UUID, UUID, INTEGER);
DROP FUNCTION IF EXISTS claim_job_v2(TEXT, INTEGER, TEXT);
DROP FUNCTION IF EXISTS reap_expired_jobs_v2(INTEGER);
DROP FUNCTION IF EXISTS job_backoff_seconds_v2(INTEGER, INTEGER);
DROP FUNCTION IF EXISTS archive_task_v2(UUID, UUID, UUID, INTEGER);
DROP FUNCTION IF EXISTS transition_task_v2(UUID, UUID, UUID, INTEGER, TEXT);
DROP FUNCTION IF EXISTS approve_task_v2(
    UUID,
    UUID,
    UUID,
    UUID,
    INTEGER,
    TEXT,
    TEXT,
    TEXT
);
DROP FUNCTION IF EXISTS create_task_v2(
    UUID,
    UUID,
    UUID,
    UUID,
    TEXT,
    TEXT,
    TEXT,
    TEXT,
    JSONB
);
DROP FUNCTION IF EXISTS list_user_workspaces_v2(
    UUID,
    TIMESTAMPTZ,
    UUID,
    INTEGER
);
DROP FUNCTION IF EXISTS assert_workspace_write_access_v2(UUID, UUID);

DROP TABLE IF EXISTS dead_letter_jobs;
DROP TABLE IF EXISTS job_attempts;
DROP TABLE IF EXISTS jobs;
DROP TABLE IF EXISTS tasks;

COMMIT;
