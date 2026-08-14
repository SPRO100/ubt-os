-- Migration 33: durable, provider-neutral media operation registry.
-- Additive only. Run with ON_ERROR_STOP=1 after the prerequisite migrations.
BEGIN;

DO $guard$
BEGIN
    IF to_regclass('public.workspaces') IS NULL
       OR to_regclass('public.projects') IS NULL
       OR to_regclass('public.security_audit_events') IS NULL
       OR to_regprocedure('public.is_active_workspace_member(uuid)') IS NULL
       OR to_regprocedure('public.assert_workspace_write_access_v2(uuid,uuid)') IS NULL THEN
        RAISE EXCEPTION 'Migration 33 requires workspace, project, audit and security foundations';
    END IF;
END
$guard$;

DO $shape_guard$
BEGIN
    IF to_regclass('public.media_operations') IS NOT NULL
       AND EXISTS (
           SELECT 1
             FROM unnest(ARRAY['request_fingerprint','archived_at','project_id','workspace_id']) AS required(column_name)
            WHERE NOT EXISTS (
                SELECT 1 FROM information_schema.columns column_info
                 WHERE column_info.table_schema = 'public'
                   AND column_info.table_name = 'media_operations'
                   AND column_info.column_name = required.column_name
            )
       ) THEN
        RAISE EXCEPTION 'Existing media_operations table has an incompatible schema';
    END IF;
    IF to_regclass('public.media_operation_attempts') IS NOT NULL
       AND EXISTS (
           SELECT 1
             FROM unnest(ARRAY['operation_id','project_id','workspace_id','attempt_no']) AS required(column_name)
            WHERE NOT EXISTS (
                SELECT 1 FROM information_schema.columns column_info
                 WHERE column_info.table_schema = 'public'
                   AND column_info.table_name = 'media_operation_attempts'
                   AND column_info.column_name = required.column_name
            )
       ) THEN
        RAISE EXCEPTION 'Existing media_operation_attempts table has an incompatible schema';
    END IF;
END
$shape_guard$;

CREATE TABLE IF NOT EXISTS media_operations (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    subproject_id VARCHAR(200) NOT NULL,
    operation_type VARCHAR(40) NOT NULL,
    idempotency_key VARCHAR(200) NOT NULL,
    request_fingerprint CHAR(64) NOT NULL,
    request_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'queued',
    provider_key VARCHAR(200),
    provider_job_id VARCHAR(300),
    result JSONB,
    error_code VARCHAR(100),
    error_summary VARCHAR(2000),
    attempts_count INTEGER NOT NULL DEFAULT 0,
    created_by_type VARCHAR(40) NOT NULL,
    created_by_id VARCHAR(200),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    archived_at TIMESTAMPTZ,
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, project_id, operation_type, idempotency_key),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT media_operations_type_check CHECK (
        operation_type IN (
            'caption', 'tts', 'video_stock', 'video_uniqualize',
            'video_delete', 'video_cleanup_expired'
        )
    ),
    CONSTRAINT media_operations_status_check CHECK (
        status IN (
            'queued', 'running', 'retry_wait', 'succeeded', 'failed',
            'cancelled', 'unavailable'
        )
    ),
    CONSTRAINT media_operations_idempotency_check CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    ),
    CONSTRAINT media_operations_fingerprint_check CHECK (
        request_fingerprint ~ '^[0-9a-f]{64}$'
    ),
    CONSTRAINT media_operations_payload_check CHECK (
        jsonb_typeof(request_payload) = 'object'
    ),
    CONSTRAINT media_operations_subproject_check CHECK (
        char_length(btrim(subproject_id)) BETWEEN 1 AND 200
    ),
    CONSTRAINT media_operations_actor_check CHECK (
        created_by_type IN ('dashboard_user', 'telegram_user', 'service')
    ),
    CONSTRAINT media_operations_attempts_check CHECK (attempts_count >= 0),
    CONSTRAINT media_operations_error_check CHECK (
        (error_code IS NULL AND error_summary IS NULL)
        OR (error_code IS NOT NULL AND error_summary IS NOT NULL)
    ),
    CONSTRAINT media_operations_completed_check CHECK (
        (status IN ('succeeded', 'failed', 'cancelled', 'unavailable') AND completed_at IS NOT NULL)
        OR (status IN ('queued', 'running', 'retry_wait') AND completed_at IS NULL)
    )
);

CREATE TABLE IF NOT EXISTS media_operation_attempts (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    operation_id UUID NOT NULL,
    attempt_no INTEGER NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'running',
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMPTZ,
    error_code VARCHAR(100),
    error_summary VARCHAR(2000),
    UNIQUE (operation_id, attempt_no),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (operation_id, workspace_id)
        REFERENCES media_operations(id, workspace_id) ON DELETE CASCADE,
    CONSTRAINT media_attempts_status_check CHECK (
        status IN ('running', 'succeeded', 'failed', 'retry_wait', 'cancelled', 'unavailable')
    ),
    CONSTRAINT media_attempts_no_check CHECK (attempt_no > 0),
    CONSTRAINT media_attempts_end_check CHECK (
        (status = 'running' AND ended_at IS NULL)
        OR (status <> 'running' AND ended_at IS NOT NULL)
    ),
    CONSTRAINT media_attempts_error_check CHECK (
        (error_code IS NULL AND error_summary IS NULL)
        OR (error_code IS NOT NULL AND error_summary IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_media_operations_project_created
    ON media_operations (workspace_id, project_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_media_operations_status
    ON media_operations (workspace_id, project_id, status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_media_operations_retention
    ON media_operations (completed_at)
    WHERE archived_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_media_attempts_operation
    ON media_operation_attempts (workspace_id, operation_id, attempt_no DESC);

CREATE OR REPLACE FUNCTION create_media_operation_v1(
    p_operation_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_subproject_id TEXT,
    p_operation_type TEXT,
    p_idempotency_key TEXT,
    p_request_fingerprint TEXT,
    p_request_payload JSONB,
    p_created_by_type TEXT,
    p_created_by_id TEXT
) RETURNS TABLE (operation_id UUID, status TEXT, replayed BOOLEAN, attempts_count INTEGER)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
AS $function$
DECLARE existing_row media_operations%ROWTYPE;
BEGIN
    IF p_created_by_type = 'dashboard_user' THEN
        PERFORM assert_workspace_write_access_v2(p_workspace_id, p_created_by_id::UUID);
    END IF;
    SELECT * INTO existing_row
     FROM media_operations
     WHERE workspace_id = p_workspace_id
       AND project_id = p_project_id
       AND operation_type = lower(btrim(p_operation_type))
       AND idempotency_key = btrim(p_idempotency_key)
     FOR UPDATE;
    IF FOUND THEN
        IF existing_row.request_fingerprint <> lower(btrim(p_request_fingerprint)) THEN
            RAISE EXCEPTION 'Media idempotency key conflicts with a different request'
                USING ERRCODE = '23505';
        END IF;
        RETURN QUERY SELECT existing_row.id, existing_row.status, TRUE, existing_row.attempts_count;
        RETURN;
    END IF;
    INSERT INTO media_operations (
        id, workspace_id, project_id, subproject_id, operation_type,
        idempotency_key, request_fingerprint, request_payload,
        created_by_type, created_by_id
    ) VALUES (
        p_operation_id, p_workspace_id, p_project_id, btrim(p_subproject_id),
        lower(btrim(p_operation_type)), btrim(p_idempotency_key),
        lower(btrim(p_request_fingerprint)), p_request_payload,
        p_created_by_type, p_created_by_id
    );
    RETURN QUERY SELECT p_operation_id, 'queued'::TEXT, FALSE, 0;
END
$function$;

-- Remove only a prior pre-release overload; the project-scoped signature below
-- is the sole transition contract for migration 33.
DROP FUNCTION IF EXISTS transition_media_operation_v1(UUID,UUID,TEXT,TEXT,JSONB,TEXT,TEXT,TEXT,TEXT);
CREATE OR REPLACE FUNCTION transition_media_operation_v1(
    p_operation_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_expected_status TEXT,
    p_next_status TEXT,
    p_result JSONB DEFAULT NULL,
    p_error_code TEXT DEFAULT NULL,
    p_error_summary TEXT DEFAULT NULL,
    p_provider_key TEXT DEFAULT NULL,
    p_provider_job_id TEXT DEFAULT NULL
) RETURNS TABLE (operation_id UUID, status TEXT, attempts_count INTEGER, updated_at TIMESTAMPTZ)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
AS $function$
DECLARE current_row media_operations%ROWTYPE;
DECLARE next_attempt INTEGER;
DECLARE next_status_value TEXT := lower(btrim(p_next_status));
BEGIN
    SELECT * INTO current_row
     FROM media_operations
     WHERE id = p_operation_id AND workspace_id = p_workspace_id
       AND project_id = p_project_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Media operation was not found' USING ERRCODE = 'P0002';
    END IF;
    IF current_row.status <> lower(btrim(p_expected_status)) THEN
        RAISE EXCEPTION 'Media operation status is stale' USING ERRCODE = '40001';
    END IF;
    IF NOT (
        (current_row.status = 'queued' AND next_status_value IN ('running','unavailable','cancelled'))
        OR (current_row.status = 'running' AND next_status_value IN ('succeeded','failed','retry_wait','unavailable','cancelled'))
        OR (current_row.status = 'retry_wait' AND next_status_value IN ('running','unavailable','cancelled'))
    ) THEN
        RAISE EXCEPTION 'Media operation transition is not allowed' USING ERRCODE = '22023';
    END IF;
    IF next_status_value = 'running' THEN
        next_attempt := current_row.attempts_count + 1;
        INSERT INTO media_operation_attempts (
            id, workspace_id, project_id, operation_id, attempt_no
        ) VALUES (
            gen_random_uuid(), current_row.workspace_id, current_row.project_id,
            current_row.id, next_attempt
        );
    ELSE
        next_attempt := current_row.attempts_count;
        UPDATE media_operation_attempts
           SET status = next_status_value,
               ended_at = NOW(), error_code = p_error_code,
               error_summary = p_error_summary
         WHERE operation_id = current_row.id AND status = 'running';
    END IF;
    UPDATE media_operations
       SET status = next_status_value,
           result = p_result,
           error_code = p_error_code,
           error_summary = p_error_summary,
           provider_key = COALESCE(p_provider_key, provider_key),
           provider_job_id = COALESCE(p_provider_job_id, provider_job_id),
           attempts_count = CASE WHEN next_status_value = 'running'
                                 THEN next_attempt ELSE attempts_count END,
           updated_at = NOW(),
           completed_at = CASE WHEN next_status_value IN
             ('succeeded','failed','cancelled','unavailable') THEN NOW() ELSE NULL END
     WHERE id = current_row.id AND workspace_id = current_row.workspace_id;
    RETURN QUERY SELECT operation.id, operation.status, operation.attempts_count, operation.updated_at
      FROM media_operations operation WHERE operation.id = current_row.id;
END
$function$;

CREATE OR REPLACE FUNCTION cleanup_media_operations_v1(
    p_before TIMESTAMPTZ,
    p_limit INTEGER DEFAULT 100
) RETURNS INTEGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
AS $function$
DECLARE archived_count INTEGER;
DECLARE candidate RECORD;
BEGIN
    IF p_limit < 1 OR p_limit > 1000 THEN
        RAISE EXCEPTION 'Media cleanup limit is outside bounds' USING ERRCODE = '22023';
    END IF;
    archived_count := 0;
    FOR candidate IN
        SELECT id, workspace_id, project_id
          FROM media_operations
         WHERE archived_at IS NULL
           AND status IN ('succeeded', 'failed', 'cancelled', 'unavailable')
           AND completed_at IS NOT NULL
           AND completed_at < p_before
         ORDER BY completed_at ASC, id ASC
         LIMIT p_limit
    LOOP
        UPDATE media_operations
           SET archived_at = NOW(), updated_at = NOW()
         WHERE id = candidate.id
           AND workspace_id = candidate.workspace_id
           AND archived_at IS NULL;
        IF FOUND THEN
            INSERT INTO security_audit_events (
                event_key, event_type, actor_type, actor_id, trace_id, outcome,
                resource_type, resource_id, metadata
            ) VALUES (
                repeat(md5(candidate.id::TEXT || clock_timestamp()::TEXT), 2),
                'media.operations.archive', 'service', 'media-retention',
                'media-retention', 'succeeded', 'media_operation', candidate.id::TEXT,
                jsonb_build_object(
                    'operation_id', candidate.id::TEXT,
                    'workspace_id', candidate.workspace_id::TEXT,
                    'project_id', candidate.project_id::TEXT,
                    'archived_at', NOW()
                )
            ) ON CONFLICT (event_key) DO NOTHING;
            archived_count := archived_count + 1;
        END IF;
    END LOOP;
    RETURN archived_count;
END
$function$;

ALTER TABLE media_operations ENABLE ROW LEVEL SECURITY;
ALTER TABLE media_operations FORCE ROW LEVEL SECURITY;
ALTER TABLE media_operation_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE media_operation_attempts FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS media_operations_member_select ON media_operations;
CREATE POLICY media_operations_member_select ON media_operations
    FOR SELECT TO authenticated
    USING (
        is_active_workspace_member(workspace_id)
        AND EXISTS (
            SELECT 1 FROM projects p
             WHERE p.id = media_operations.project_id
               AND p.workspace_id = media_operations.workspace_id
        )
    );
DROP POLICY IF EXISTS media_operation_attempts_member_select ON media_operation_attempts;
CREATE POLICY media_operation_attempts_member_select ON media_operation_attempts
    FOR SELECT TO authenticated
    USING (
        is_active_workspace_member(workspace_id)
        AND EXISTS (
            SELECT 1 FROM media_operations operation
             WHERE operation.id = media_operation_attempts.operation_id
               AND operation.workspace_id = media_operation_attempts.workspace_id
               AND operation.project_id = media_operation_attempts.project_id
        )
    );

REVOKE ALL PRIVILEGES ON TABLE media_operations, media_operation_attempts FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION create_media_operation_v1(UUID,UUID,UUID,TEXT,TEXT,TEXT,TEXT,JSONB,TEXT,TEXT) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION transition_media_operation_v1(UUID,UUID,UUID,TEXT,TEXT,JSONB,TEXT,TEXT,TEXT,TEXT) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION cleanup_media_operations_v1(TIMESTAMPTZ,INTEGER) FROM PUBLIC;

DO $permissions$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT SELECT ON TABLE media_operations, media_operation_attempts TO authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT SELECT, INSERT, UPDATE ON TABLE media_operations, media_operation_attempts TO service_role;
        GRANT EXECUTE ON FUNCTION create_media_operation_v1(UUID,UUID,UUID,TEXT,TEXT,TEXT,TEXT,JSONB,TEXT,TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION transition_media_operation_v1(UUID,UUID,UUID,TEXT,TEXT,JSONB,TEXT,TEXT,TEXT,TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION cleanup_media_operations_v1(TIMESTAMPTZ,INTEGER) TO service_role;
    END IF;
END
$permissions$;

COMMIT;
