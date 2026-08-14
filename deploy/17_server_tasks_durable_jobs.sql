-- Phase 2 additive server-side tasks and durable jobs.
-- Requires 16_domain_foundation.sql. Legacy task/browser state is untouched.
-- Run only after an encrypted backup and with ON_ERROR_STOP=1.

BEGIN;

CREATE TABLE IF NOT EXISTS tasks (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    task_type VARCHAR(80) NOT NULL,
    title VARCHAR(200) NOT NULL,
    description VARCHAR(4000),
    plan VARCHAR(12000),
    params JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    progress_step INTEGER NOT NULL DEFAULT 0,
    error_summary VARCHAR(2000),
    created_by_auth_user_id UUID NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    archived_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    UNIQUE (id, workspace_id),
    CONSTRAINT tasks_project_workspace_fk
        FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT tasks_type_check
        CHECK (task_type ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CONSTRAINT tasks_title_check
        CHECK (char_length(btrim(title)) BETWEEN 1 AND 200),
    CONSTRAINT tasks_params_check
        CHECK (jsonb_typeof(params) = 'object'),
    CONSTRAINT tasks_status_check
        CHECK (status IN (
            'pending',
            'queued',
            'running',
            'done',
            'rejected',
            'failed',
            'cancelled'
        )),
    CONSTRAINT tasks_progress_check CHECK (progress_step >= 0),
    CONSTRAINT tasks_version_check CHECK (version > 0),
    CONSTRAINT tasks_completion_check
        CHECK (
            (status = 'done' AND completed_at IS NOT NULL)
            OR status <> 'done'
        )
);

CREATE INDEX IF NOT EXISTS idx_tasks_workspace_created
    ON tasks (workspace_id, created_at DESC, id DESC)
    WHERE archived_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_workspace_project_status
    ON tasks (workspace_id, project_id, status, created_at DESC)
    WHERE archived_at IS NULL;

CREATE TABLE IF NOT EXISTS jobs (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    task_id UUID,
    job_type VARCHAR(100) NOT NULL,
    handler_version INTEGER NOT NULL DEFAULT 1,
    payload JSONB NOT NULL,
    result JSONB,
    status VARCHAR(20) NOT NULL DEFAULT 'queued',
    priority SMALLINT NOT NULL DEFAULT 50,
    idempotency_key VARCHAR(200) NOT NULL,
    concurrency_key VARCHAR(200),
    available_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    timeout_seconds INTEGER NOT NULL DEFAULT 900,
    retry_base_seconds INTEGER NOT NULL DEFAULT 5,
    attempts_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    lease_owner VARCHAR(200),
    lease_token UUID,
    leased_until TIMESTAMPTZ,
    run_deadline_at TIMESTAMPTZ,
    heartbeat_at TIMESTAMPTZ,
    last_error_code VARCHAR(100),
    last_error_summary VARCHAR(2000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    cancelled_at TIMESTAMPTZ,
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, job_type, idempotency_key),
    CONSTRAINT jobs_project_workspace_fk
        FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT jobs_task_workspace_fk
        FOREIGN KEY (task_id, workspace_id)
        REFERENCES tasks(id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT jobs_type_check
        CHECK (job_type ~ '^[a-z][a-z0-9_.-]{1,99}$'),
    CONSTRAINT jobs_handler_version_check CHECK (handler_version > 0),
    CONSTRAINT jobs_payload_check CHECK (jsonb_typeof(payload) = 'object'),
    CONSTRAINT jobs_result_check
        CHECK (result IS NULL OR jsonb_typeof(result) = 'object'),
    CONSTRAINT jobs_status_check
        CHECK (status IN (
            'scheduled',
            'queued',
            'running',
            'retry_wait',
            'succeeded',
            'failed',
            'dead_letter',
            'cancelled'
        )),
    CONSTRAINT jobs_priority_check CHECK (priority BETWEEN 0 AND 100),
    CONSTRAINT jobs_idempotency_key_check
        CHECK (
            char_length(idempotency_key) BETWEEN 8 AND 200
            AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
        ),
    CONSTRAINT jobs_concurrency_key_check
        CHECK (
            concurrency_key IS NULL
            OR char_length(concurrency_key) BETWEEN 1 AND 200
        ),
    CONSTRAINT jobs_timeout_check
        CHECK (timeout_seconds BETWEEN 1 AND 86400),
    CONSTRAINT jobs_retry_base_check
        CHECK (retry_base_seconds BETWEEN 1 AND 3600),
    CONSTRAINT jobs_attempts_check
        CHECK (
            attempts_count >= 0
            AND max_attempts BETWEEN 1 AND 100
            AND attempts_count <= max_attempts
        ),
    CONSTRAINT jobs_lease_check
        CHECK (
            (
                status = 'running'
                AND lease_owner IS NOT NULL
                AND lease_token IS NOT NULL
                AND leased_until IS NOT NULL
                AND run_deadline_at IS NOT NULL
                AND heartbeat_at IS NOT NULL
            )
            OR (
                status <> 'running'
                AND lease_owner IS NULL
                AND lease_token IS NULL
                AND leased_until IS NULL
                AND run_deadline_at IS NULL
            )
        ),
    CONSTRAINT jobs_completion_check
        CHECK (
            (status = 'succeeded' AND completed_at IS NOT NULL)
            OR status <> 'succeeded'
        ),
    CONSTRAINT jobs_cancellation_check
        CHECK (
            (status = 'cancelled' AND cancelled_at IS NOT NULL)
            OR status <> 'cancelled'
        )
);

CREATE INDEX IF NOT EXISTS idx_jobs_claim
    ON jobs (priority DESC, available_at, created_at, id)
    WHERE status IN ('scheduled', 'queued', 'retry_wait');
CREATE INDEX IF NOT EXISTS idx_jobs_expired_lease
    ON jobs ((LEAST(leased_until, run_deadline_at)), id)
    WHERE status = 'running';
CREATE INDEX IF NOT EXISTS idx_jobs_workspace_created
    ON jobs (workspace_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_workspace_task
    ON jobs (workspace_id, task_id, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_running_concurrency
    ON jobs (workspace_id, concurrency_key)
    WHERE status = 'running' AND concurrency_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS job_attempts (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    job_id UUID NOT NULL,
    attempt_no INTEGER NOT NULL,
    worker_id VARCHAR(200) NOT NULL,
    lease_token UUID NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'running',
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    heartbeat_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMPTZ,
    error_code VARCHAR(100),
    error_summary VARCHAR(2000),
    UNIQUE (job_id, attempt_no),
    CONSTRAINT job_attempts_job_workspace_fk
        FOREIGN KEY (job_id, workspace_id)
        REFERENCES jobs(id, workspace_id) ON DELETE CASCADE,
    CONSTRAINT job_attempts_attempt_check CHECK (attempt_no > 0),
    CONSTRAINT job_attempts_status_check
        CHECK (status IN (
            'running',
            'succeeded',
            'failed',
            'timed_out',
            'lease_expired',
            'cancelled'
        )),
    CONSTRAINT job_attempts_end_check
        CHECK (
            (status = 'running' AND ended_at IS NULL)
            OR (status <> 'running' AND ended_at IS NOT NULL)
        )
);

CREATE INDEX IF NOT EXISTS idx_job_attempts_workspace_job
    ON job_attempts (workspace_id, job_id, attempt_no DESC);

CREATE TABLE IF NOT EXISTS dead_letter_jobs (
    job_id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    task_id UUID,
    job_type VARCHAR(100) NOT NULL,
    payload JSONB NOT NULL,
    attempts_count INTEGER NOT NULL,
    error_code VARCHAR(100) NOT NULL,
    error_summary VARCHAR(2000) NOT NULL,
    failed_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT dead_letter_jobs_job_workspace_fk
        FOREIGN KEY (job_id, workspace_id)
        REFERENCES jobs(id, workspace_id) ON DELETE CASCADE,
    CONSTRAINT dead_letter_jobs_project_workspace_fk
        FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT dead_letter_jobs_task_workspace_fk
        FOREIGN KEY (task_id, workspace_id)
        REFERENCES tasks(id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT dead_letter_jobs_payload_check
        CHECK (jsonb_typeof(payload) = 'object'),
    CONSTRAINT dead_letter_jobs_attempts_check CHECK (attempts_count > 0)
);

CREATE INDEX IF NOT EXISTS idx_dead_letter_jobs_workspace_failed
    ON dead_letter_jobs (workspace_id, failed_at DESC, job_id DESC);

CREATE OR REPLACE FUNCTION assert_workspace_write_access_v2(
    p_workspace_id UUID,
    p_auth_user_id UUID
)
RETURNS VOID
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM workspace_members member
        WHERE member.workspace_id = p_workspace_id
          AND member.auth_user_id = p_auth_user_id
          AND member.status = 'active'
          AND member.role_key IN ('owner', 'admin', 'editor')
    ) THEN
        RAISE EXCEPTION 'workspace write access denied';
    END IF;
END
$function$;

CREATE OR REPLACE FUNCTION list_user_workspaces_v2(
    p_auth_user_id UUID,
    p_cursor_created_at TIMESTAMPTZ DEFAULT NULL,
    p_cursor_workspace_id UUID DEFAULT NULL,
    p_limit INTEGER DEFAULT 50
)
RETURNS TABLE (
    id UUID,
    slug VARCHAR(80),
    name VARCHAR(160),
    status VARCHAR(20),
    role_key VARCHAR(40),
    created_at TIMESTAMPTZ
)
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
    SELECT
        workspace.id,
        workspace.slug,
        workspace.name,
        workspace.status,
        member.role_key,
        workspace.created_at
    FROM workspace_members member
    JOIN workspaces workspace
      ON workspace.id = member.workspace_id
    WHERE member.auth_user_id = p_auth_user_id
      AND member.status = 'active'
      AND (
          p_cursor_created_at IS NULL
          OR (workspace.created_at, workspace.id)
             < (p_cursor_created_at, p_cursor_workspace_id)
      )
    ORDER BY workspace.created_at DESC, workspace.id DESC
    LIMIT LEAST(GREATEST(p_limit, 1), 101)
$function$;

CREATE OR REPLACE FUNCTION create_task_v2(
    p_task_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_created_by_auth_user_id UUID,
    p_task_type TEXT,
    p_title TEXT,
    p_description TEXT,
    p_plan TEXT,
    p_params JSONB
)
RETURNS SETOF tasks
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    existing tasks%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(
        p_workspace_id,
        p_created_by_auth_user_id
    );

    SELECT *
    INTO existing
    FROM tasks
    WHERE id = p_task_id;

    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.project_id IS DISTINCT FROM p_project_id
           OR existing.created_by_auth_user_id
                <> p_created_by_auth_user_id
           OR existing.task_type <> p_task_type
           OR existing.title <> p_title
           OR existing.description IS DISTINCT FROM p_description
           OR existing.plan IS DISTINCT FROM p_plan
           OR existing.params <> p_params THEN
            RAISE EXCEPTION 'task idempotency conflict';
        END IF;
    ELSE
        INSERT INTO tasks (
            id,
            workspace_id,
            project_id,
            task_type,
            title,
            description,
            plan,
            params,
            created_by_auth_user_id
        )
        VALUES (
            p_task_id,
            p_workspace_id,
            p_project_id,
            p_task_type,
            p_title,
            p_description,
            p_plan,
            p_params,
            p_created_by_auth_user_id
        );
    END IF;

    RETURN QUERY
    SELECT task.*
    FROM tasks task
    WHERE task.id = p_task_id;
END
$function$;

CREATE OR REPLACE FUNCTION approve_task_v2(
    p_task_id UUID,
    p_job_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER,
    p_job_type TEXT,
    p_idempotency_key TEXT,
    p_concurrency_key TEXT
)
RETURNS TABLE (
    task_id UUID,
    job_id UUID,
    task_version INTEGER,
    task_status VARCHAR(20),
    job_status VARCHAR(20)
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_task tasks%ROWTYPE;
    existing_job jobs%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(
        p_workspace_id,
        p_auth_user_id
    );

    SELECT *
    INTO selected_task
    FROM tasks
    WHERE id = p_task_id
      AND workspace_id = p_workspace_id
      AND archived_at IS NULL
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'task not found';
    END IF;

    SELECT *
    INTO existing_job
    FROM jobs
    WHERE id = p_job_id;

    IF FOUND THEN
        IF existing_job.workspace_id <> p_workspace_id
           OR existing_job.task_id <> p_task_id
           OR existing_job.job_type <> p_job_type
           OR existing_job.idempotency_key <> p_idempotency_key THEN
            RAISE EXCEPTION 'job idempotency conflict';
        END IF;
        RETURN QUERY
        SELECT
            selected_task.id,
            existing_job.id,
            selected_task.version,
            selected_task.status,
            existing_job.status;
        RETURN;
    END IF;

    IF selected_task.version <> p_expected_version THEN
        RAISE EXCEPTION 'task version conflict';
    END IF;
    IF selected_task.status <> 'pending' THEN
        RAISE EXCEPTION 'task cannot be approved from current status';
    END IF;

    INSERT INTO jobs (
        id,
        workspace_id,
        project_id,
        task_id,
        job_type,
        payload,
        idempotency_key,
        concurrency_key
    )
    VALUES (
        p_job_id,
        p_workspace_id,
        selected_task.project_id,
        selected_task.id,
        p_job_type,
        jsonb_build_object(
            'task_id', selected_task.id,
            'task_type', selected_task.task_type,
            'title', selected_task.title,
            'description', selected_task.description,
            'plan', selected_task.plan,
            'params', selected_task.params
        ),
        p_idempotency_key,
        p_concurrency_key
    );

    UPDATE tasks
    SET status = 'queued',
        version = version + 1,
        updated_at = NOW(),
        error_summary = NULL
    WHERE id = selected_task.id
    RETURNING * INTO selected_task;

    RETURN QUERY
    SELECT
        selected_task.id,
        p_job_id,
        selected_task.version,
        selected_task.status,
        'queued'::VARCHAR(20);
END
$function$;

CREATE OR REPLACE FUNCTION transition_task_v2(
    p_task_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER,
    p_target_status TEXT
)
RETURNS SETOF tasks
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_task tasks%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(
        p_workspace_id,
        p_auth_user_id
    );

    SELECT *
    INTO selected_task
    FROM tasks
    WHERE id = p_task_id
      AND workspace_id = p_workspace_id
      AND archived_at IS NULL
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'task not found';
    END IF;
    IF selected_task.version <> p_expected_version THEN
        RAISE EXCEPTION 'task version conflict';
    END IF;
    IF NOT (
        (selected_task.status = 'pending' AND p_target_status = 'rejected')
        OR (
            selected_task.status IN ('queued', 'running')
            AND p_target_status = 'cancelled'
        )
    ) THEN
        RAISE EXCEPTION 'task transition is not allowed';
    END IF;

    IF p_target_status = 'cancelled' THEN
        UPDATE job_attempts attempt
        SET status = 'cancelled',
            ended_at = NOW(),
            error_code = 'task_cancelled',
            error_summary = 'Cancelled by an authorized workspace member'
        FROM jobs job
        WHERE job.task_id = selected_task.id
          AND job.workspace_id = p_workspace_id
          AND job.id = attempt.job_id
          AND attempt.status = 'running';

        UPDATE jobs
        SET status = 'cancelled',
            lease_owner = NULL,
            lease_token = NULL,
            leased_until = NULL,
            run_deadline_at = NULL,
            heartbeat_at = NULL,
            cancelled_at = NOW(),
            updated_at = NOW()
        WHERE task_id = selected_task.id
          AND workspace_id = p_workspace_id
          AND status IN ('scheduled', 'queued', 'retry_wait', 'running');
    END IF;

    UPDATE tasks
    SET status = p_target_status,
        version = version + 1,
        updated_at = NOW()
    WHERE id = selected_task.id
    RETURNING * INTO selected_task;

    RETURN NEXT selected_task;
END
$function$;

CREATE OR REPLACE FUNCTION archive_task_v2(
    p_task_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER
)
RETURNS SETOF tasks
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_task tasks%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(
        p_workspace_id,
        p_auth_user_id
    );

    SELECT *
    INTO selected_task
    FROM tasks
    WHERE id = p_task_id
      AND workspace_id = p_workspace_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'task not found';
    END IF;
    IF selected_task.archived_at IS NOT NULL THEN
        RETURN NEXT selected_task;
        RETURN;
    END IF;
    IF selected_task.version <> p_expected_version THEN
        RAISE EXCEPTION 'task version conflict';
    END IF;
    IF selected_task.status NOT IN (
        'done',
        'rejected',
        'failed',
        'cancelled'
    ) THEN
        RAISE EXCEPTION 'active task cannot be archived';
    END IF;

    UPDATE tasks
    SET archived_at = NOW(),
        version = version + 1,
        updated_at = NOW()
    WHERE id = selected_task.id
    RETURNING * INTO selected_task;

    RETURN NEXT selected_task;
END
$function$;

CREATE OR REPLACE FUNCTION job_backoff_seconds_v2(
    p_attempt INTEGER,
    p_base_seconds INTEGER
)
RETURNS INTEGER
LANGUAGE SQL
IMMUTABLE
AS $function$
    SELECT LEAST(
        3600,
        GREATEST(1, p_base_seconds)
        * power(2::NUMERIC, GREATEST(p_attempt - 1, 0))::INTEGER
    )
$function$;

CREATE OR REPLACE FUNCTION reap_expired_jobs_v2(
    p_limit INTEGER DEFAULT 100
)
RETURNS TABLE (reaped_count INTEGER)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    expired jobs%ROWTYPE;
    processed INTEGER := 0;
    terminal BOOLEAN;
    failure_code TEXT;
    failure_summary TEXT;
BEGIN
    FOR expired IN
        SELECT job.*
        FROM jobs job
        WHERE job.status = 'running'
          AND LEAST(job.leased_until, job.run_deadline_at) <= NOW()
        ORDER BY job.leased_until, job.id
        LIMIT LEAST(GREATEST(p_limit, 1), 1000)
        FOR UPDATE SKIP LOCKED
    LOOP
        terminal := expired.attempts_count >= expired.max_attempts;
        IF expired.run_deadline_at <= NOW() THEN
            failure_code := 'execution_timeout';
            failure_summary := 'Job attempt exceeded its execution timeout';
        ELSE
            failure_code := 'lease_expired';
            failure_summary := 'Worker lease expired before completion';
        END IF;

        UPDATE job_attempts
        SET status = CASE
                WHEN terminal THEN 'timed_out'
                ELSE 'lease_expired'
            END,
            ended_at = NOW(),
            error_code = failure_code,
            error_summary = failure_summary
        WHERE job_id = expired.id
          AND lease_token = expired.lease_token
          AND status = 'running';

        IF terminal THEN
            UPDATE jobs
            SET status = 'dead_letter',
                lease_owner = NULL,
                lease_token = NULL,
                leased_until = NULL,
                run_deadline_at = NULL,
                heartbeat_at = NULL,
                last_error_code = failure_code,
                last_error_summary = failure_summary,
                updated_at = NOW()
            WHERE id = expired.id;

            INSERT INTO dead_letter_jobs (
                job_id,
                workspace_id,
                project_id,
                task_id,
                job_type,
                payload,
                attempts_count,
                error_code,
                error_summary,
                failed_at
            )
            VALUES (
                expired.id,
                expired.workspace_id,
                expired.project_id,
                expired.task_id,
                expired.job_type,
                expired.payload,
                expired.attempts_count,
                failure_code,
                failure_summary,
                NOW()
            )
            ON CONFLICT (job_id) DO NOTHING;

            UPDATE tasks
            SET status = 'failed',
                error_summary = 'Job exhausted its retry budget',
                version = version + 1,
                updated_at = NOW()
            WHERE id = expired.task_id
              AND status IN ('queued', 'running');
        ELSE
            UPDATE jobs
            SET status = 'retry_wait',
                available_at = NOW() + make_interval(
                    secs => job_backoff_seconds_v2(
                        expired.attempts_count,
                        expired.retry_base_seconds
                    )
                ),
                lease_owner = NULL,
                lease_token = NULL,
                leased_until = NULL,
                run_deadline_at = NULL,
                heartbeat_at = NULL,
                last_error_code = failure_code,
                last_error_summary = failure_summary,
                updated_at = NOW()
            WHERE id = expired.id;

            UPDATE tasks
            SET status = 'queued',
                version = version + 1,
                updated_at = NOW()
            WHERE id = expired.task_id
              AND status = 'running';
        END IF;
        processed := processed + 1;
    END LOOP;
    reaped_count := processed;
    RETURN NEXT;
END
$function$;

CREATE OR REPLACE FUNCTION claim_job_v2(
    p_worker_id TEXT,
    p_lease_seconds INTEGER DEFAULT 60,
    p_job_type TEXT DEFAULT NULL
)
RETURNS SETOF jobs
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_job jobs%ROWTYPE;
    new_lease_token UUID := gen_random_uuid();
BEGIN
    IF char_length(btrim(p_worker_id)) NOT BETWEEN 1 AND 200 THEN
        RAISE EXCEPTION 'worker id is invalid';
    END IF;
    IF p_lease_seconds NOT BETWEEN 5 AND 3600 THEN
        RAISE EXCEPTION 'lease duration is invalid';
    END IF;

    PERFORM reap_expired_jobs_v2(100);

    SELECT job.*
    INTO selected_job
    FROM jobs job
    WHERE job.status IN ('scheduled', 'queued', 'retry_wait')
      AND job.available_at <= NOW()
      AND job.attempts_count < job.max_attempts
      AND (p_job_type IS NULL OR job.job_type = p_job_type)
      AND (
          job.concurrency_key IS NULL
          OR NOT EXISTS (
              SELECT 1
              FROM jobs running
              WHERE running.workspace_id = job.workspace_id
                AND running.concurrency_key = job.concurrency_key
                AND running.status = 'running'
          )
      )
    ORDER BY job.priority DESC, job.available_at, job.created_at, job.id
    LIMIT 1
    FOR UPDATE SKIP LOCKED;

    IF NOT FOUND THEN
        RETURN;
    END IF;

    BEGIN
        UPDATE jobs
        SET status = 'running',
            attempts_count = attempts_count + 1,
            lease_owner = p_worker_id,
            lease_token = new_lease_token,
            leased_until = NOW() + make_interval(
                secs => LEAST(p_lease_seconds, timeout_seconds)
            ),
            run_deadline_at = NOW() + make_interval(secs => timeout_seconds),
            heartbeat_at = NOW(),
            started_at = COALESCE(started_at, NOW()),
            updated_at = NOW()
        WHERE id = selected_job.id
        RETURNING * INTO selected_job;
    EXCEPTION
        WHEN unique_violation THEN
            -- A concurrent worker claimed the same concurrency key after the
            -- candidate scan. The partial unique index remains authoritative.
            RETURN;
    END;

    INSERT INTO job_attempts (
        id,
        workspace_id,
        job_id,
        attempt_no,
        worker_id,
        lease_token
    )
    VALUES (
        gen_random_uuid(),
        selected_job.workspace_id,
        selected_job.id,
        selected_job.attempts_count,
        p_worker_id,
        new_lease_token
    );

    UPDATE tasks
    SET status = 'running',
        version = version + 1,
        updated_at = NOW()
    WHERE id = selected_job.task_id
      AND status = 'queued';

    RETURN NEXT selected_job;
END
$function$;

CREATE OR REPLACE FUNCTION heartbeat_job_v2(
    p_job_id UUID,
    p_lease_token UUID,
    p_extend_seconds INTEGER DEFAULT 60
)
RETURNS SETOF jobs
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_job jobs%ROWTYPE;
BEGIN
    IF p_extend_seconds NOT BETWEEN 5 AND 3600 THEN
        RAISE EXCEPTION 'lease duration is invalid';
    END IF;

    SELECT *
    INTO selected_job
    FROM jobs
    WHERE id = p_job_id
      AND status = 'running'
      AND lease_token = p_lease_token
      AND leased_until > NOW()
      AND run_deadline_at > NOW()
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'active job lease not found';
    END IF;

    UPDATE jobs
    SET leased_until = LEAST(
            run_deadline_at,
            NOW() + make_interval(secs => p_extend_seconds)
        ),
        heartbeat_at = NOW(),
        updated_at = NOW()
    WHERE id = selected_job.id
    RETURNING * INTO selected_job;

    UPDATE job_attempts
    SET heartbeat_at = NOW()
    WHERE job_id = selected_job.id
      AND lease_token = p_lease_token
      AND status = 'running';

    RETURN NEXT selected_job;
END
$function$;

CREATE OR REPLACE FUNCTION complete_job_v2(
    p_job_id UUID,
    p_lease_token UUID,
    p_result JSONB DEFAULT '{}'::jsonb
)
RETURNS SETOF jobs
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_job jobs%ROWTYPE;
BEGIN
    IF jsonb_typeof(p_result) <> 'object' THEN
        RAISE EXCEPTION 'job result must be an object';
    END IF;

    SELECT *
    INTO selected_job
    FROM jobs
    WHERE id = p_job_id
      AND status = 'running'
      AND lease_token = p_lease_token
      AND leased_until > NOW()
      AND run_deadline_at > NOW()
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'active job lease not found';
    END IF;

    UPDATE job_attempts
    SET status = 'succeeded',
        heartbeat_at = NOW(),
        ended_at = NOW()
    WHERE job_id = selected_job.id
      AND lease_token = p_lease_token
      AND status = 'running';

    UPDATE jobs
    SET status = 'succeeded',
        result = p_result,
        lease_owner = NULL,
        lease_token = NULL,
        leased_until = NULL,
        run_deadline_at = NULL,
        heartbeat_at = NOW(),
        completed_at = NOW(),
        updated_at = NOW()
    WHERE id = selected_job.id
    RETURNING * INTO selected_job;

    UPDATE tasks
    SET status = 'done',
        completed_at = NOW(),
        error_summary = NULL,
        version = version + 1,
        updated_at = NOW()
    WHERE id = selected_job.task_id
      AND status = 'running';

    RETURN NEXT selected_job;
END
$function$;

CREATE OR REPLACE FUNCTION fail_job_v2(
    p_job_id UUID,
    p_lease_token UUID,
    p_error_code TEXT,
    p_error_summary TEXT
)
RETURNS SETOF jobs
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_job jobs%ROWTYPE;
    terminal BOOLEAN;
BEGIN
    IF char_length(btrim(p_error_code)) NOT BETWEEN 1 AND 100
       OR p_error_code !~ '^[a-z][a-z0-9_.-]{1,99}$' THEN
        RAISE EXCEPTION 'job error code is invalid';
    END IF;
    IF char_length(btrim(p_error_summary)) NOT BETWEEN 1 AND 2000 THEN
        RAISE EXCEPTION 'job error summary is invalid';
    END IF;
    IF p_error_summary ~* (
        '(authorization|cookie|password|secret|token|api[_-]?key)'
        '[[:space:]]*[:=]'
        '|[a-z][a-z0-9+.-]*://[^[:space:]/]+:[^[:space:]@]+@'
    ) THEN
        RAISE EXCEPTION 'job error summary contains sensitive data';
    END IF;

    SELECT *
    INTO selected_job
    FROM jobs
    WHERE id = p_job_id
      AND status = 'running'
      AND lease_token = p_lease_token
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'active job lease not found';
    END IF;

    terminal := selected_job.attempts_count >= selected_job.max_attempts;

    UPDATE job_attempts
    SET status = 'failed',
        ended_at = NOW(),
        error_code = p_error_code,
        error_summary = p_error_summary
    WHERE job_id = selected_job.id
      AND lease_token = p_lease_token
      AND status = 'running';

    IF terminal THEN
        UPDATE jobs
        SET status = 'dead_letter',
            lease_owner = NULL,
            lease_token = NULL,
            leased_until = NULL,
            run_deadline_at = NULL,
            heartbeat_at = NULL,
            last_error_code = p_error_code,
            last_error_summary = p_error_summary,
            updated_at = NOW()
        WHERE id = selected_job.id
        RETURNING * INTO selected_job;

        INSERT INTO dead_letter_jobs (
            job_id,
            workspace_id,
            project_id,
            task_id,
            job_type,
            payload,
            attempts_count,
            error_code,
            error_summary,
            failed_at
        )
        VALUES (
            selected_job.id,
            selected_job.workspace_id,
            selected_job.project_id,
            selected_job.task_id,
            selected_job.job_type,
            selected_job.payload,
            selected_job.attempts_count,
            p_error_code,
            p_error_summary,
            NOW()
        )
        ON CONFLICT (job_id) DO NOTHING;

        UPDATE tasks
        SET status = 'failed',
            error_summary = 'Job exhausted its retry budget',
            version = version + 1,
            updated_at = NOW()
        WHERE id = selected_job.task_id
          AND status = 'running';
    ELSE
        UPDATE jobs
        SET status = 'retry_wait',
            available_at = NOW() + make_interval(
                secs => job_backoff_seconds_v2(
                    selected_job.attempts_count,
                    selected_job.retry_base_seconds
                )
            ),
            lease_owner = NULL,
            lease_token = NULL,
            leased_until = NULL,
            run_deadline_at = NULL,
            heartbeat_at = NULL,
            last_error_code = p_error_code,
            last_error_summary = p_error_summary,
            updated_at = NOW()
        WHERE id = selected_job.id
        RETURNING * INTO selected_job;

        UPDATE tasks
        SET status = 'queued',
            version = version + 1,
            updated_at = NOW()
        WHERE id = selected_job.task_id
          AND status = 'running';
    END IF;

    RETURN NEXT selected_job;
END
$function$;

ALTER TABLE tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE tasks FORCE ROW LEVEL SECURITY;
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs FORCE ROW LEVEL SECURITY;
ALTER TABLE job_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_attempts FORCE ROW LEVEL SECURITY;
ALTER TABLE dead_letter_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE dead_letter_jobs FORCE ROW LEVEL SECURITY;

DO $tenant_rls$
DECLARE
    table_name TEXT;
    policy_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'tasks',
        'jobs',
        'job_attempts',
        'dead_letter_jobs'
    ]
    LOOP
        policy_name := table_name || '_member_select';
        IF EXISTS (
            SELECT 1
            FROM pg_policies
            WHERE schemaname = 'public'
              AND tablename = table_name
              AND policyname = policy_name
        ) THEN
            EXECUTE format(
                'DROP POLICY %I ON %I',
                policy_name,
                table_name
            );
        END IF;
        EXECUTE format(
            'CREATE POLICY %I ON %I FOR SELECT TO authenticated '
            'USING (is_active_workspace_member(workspace_id))',
            policy_name,
            table_name
        );
    END LOOP;
END
$tenant_rls$;

REVOKE ALL PRIVILEGES ON TABLE
    tasks,
    jobs,
    job_attempts,
    dead_letter_jobs
FROM PUBLIC;

REVOKE ALL PRIVILEGES ON FUNCTION
    assert_workspace_write_access_v2(UUID, UUID) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    list_user_workspaces_v2(UUID, TIMESTAMPTZ, UUID, INTEGER) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    create_task_v2(UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, JSONB)
FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    approve_task_v2(UUID, UUID, UUID, UUID, INTEGER, TEXT, TEXT, TEXT)
FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    transition_task_v2(UUID, UUID, UUID, INTEGER, TEXT) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    archive_task_v2(UUID, UUID, UUID, INTEGER) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    job_backoff_seconds_v2(INTEGER, INTEGER) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    reap_expired_jobs_v2(INTEGER) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    claim_job_v2(TEXT, INTEGER, TEXT) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    heartbeat_job_v2(UUID, UUID, INTEGER) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    complete_job_v2(UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    fail_job_v2(UUID, UUID, TEXT, TEXT) FROM PUBLIC;

DO $permissions$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL PRIVILEGES ON TABLE
            tasks,
            jobs,
            job_attempts,
            dead_letter_jobs
        FROM anon;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL PRIVILEGES ON TABLE
            tasks,
            jobs,
            job_attempts,
            dead_letter_jobs
        FROM authenticated;
        GRANT SELECT ON TABLE
            tasks,
            jobs,
            job_attempts,
            dead_letter_jobs
        TO authenticated;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION assert_workspace_write_access_v2(UUID, UUID)
            TO service_role;
        GRANT EXECUTE ON FUNCTION
            list_user_workspaces_v2(UUID, TIMESTAMPTZ, UUID, INTEGER)
            TO service_role;
        GRANT EXECUTE ON FUNCTION create_task_v2(
            UUID,
            UUID,
            UUID,
            UUID,
            TEXT,
            TEXT,
            TEXT,
            TEXT,
            JSONB
        )
        TO service_role;
        GRANT EXECUTE ON FUNCTION approve_task_v2(
            UUID,
            UUID,
            UUID,
            UUID,
            INTEGER,
            TEXT,
            TEXT,
            TEXT
        )
        TO service_role;
        GRANT EXECUTE ON FUNCTION transition_task_v2(UUID, UUID, UUID, INTEGER, TEXT)
            TO service_role;
        GRANT EXECUTE ON FUNCTION archive_task_v2(UUID, UUID, UUID, INTEGER)
            TO service_role;
        GRANT EXECUTE ON FUNCTION job_backoff_seconds_v2(INTEGER, INTEGER)
            TO service_role;
        GRANT EXECUTE ON FUNCTION reap_expired_jobs_v2(INTEGER)
            TO service_role;
        GRANT EXECUTE ON FUNCTION claim_job_v2(TEXT, INTEGER, TEXT)
            TO service_role;
        GRANT EXECUTE ON FUNCTION heartbeat_job_v2(UUID, UUID, INTEGER)
            TO service_role;
        GRANT EXECUTE ON FUNCTION complete_job_v2(UUID, UUID, JSONB)
            TO service_role;
        GRANT EXECUTE ON FUNCTION fail_job_v2(UUID, UUID, TEXT, TEXT)
            TO service_role;

        GRANT ALL PRIVILEGES ON TABLE
            tasks,
            jobs,
            job_attempts,
            dead_letter_jobs
        TO service_role;
    END IF;
END
$permissions$;

COMMIT;
