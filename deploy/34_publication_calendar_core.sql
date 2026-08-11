-- Migration 34: durable, provider-neutral Publication Calendar Core.
-- No worker, provider call, platform posting, or credential is performed here.
BEGIN;

DO $preflight$
BEGIN
    IF to_regclass('public.workspaces') IS NULL
       OR to_regclass('public.projects') IS NULL
       OR to_regclass('public.fleet_accounts') IS NULL
       OR to_regclass('public.account_editions') IS NULL
       OR to_regclass('public.audit_events') IS NULL
       OR to_regprocedure('public.assert_workspace_write_access_v2(uuid,uuid)') IS NULL THEN
        RAISE EXCEPTION 'migration 34 requires domain, fleet, content and audit foundations';
    END IF;
END
$preflight$;

CREATE TABLE IF NOT EXISTS publication_schedule_masters (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    -- Optional existing subproject scope: NULL means a project-wide master;
    -- this migration does not create or infer a new subproject identity.
    subproject_id VARCHAR(200),
    content_lineage_ref VARCHAR(300) NOT NULL,
    desired_local_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    timezone VARCHAR(100) NOT NULL,
    dst_fold SMALLINT,
    scheduled_at TIMESTAMPTZ NOT NULL,
    state VARCHAR(20) NOT NULL DEFAULT 'planned',
    policy_version_id UUID,
    approval_id UUID,
    approved_by_auth_user_id UUID,
    approved_at TIMESTAMPTZ,
    confirmed_platform_post_id VARCHAR(500),
    published_at TIMESTAMPTZ,
    error_code VARCHAR(100),
    idempotency_key VARCHAR(200) NOT NULL,
    request_fingerprint CHAR(32) NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, project_id, idempotency_key),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (policy_version_id)
        REFERENCES policy_versions(id) ON DELETE RESTRICT,
    CHECK (char_length(btrim(content_lineage_ref)) BETWEEN 1 AND 300),
    CHECK (char_length(btrim(timezone)) BETWEEN 1 AND 100),
    CHECK (dst_fold IS NULL OR dst_fold IN (0, 1)),
    CHECK (state IN ('planned', 'approved', 'scheduled', 'paused', 'published', 'failed')),
    CHECK (char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'),
    CHECK (request_fingerprint ~ '^[0-9a-f]{32}$'),
    CHECK (version > 0),
    CHECK ((state = 'published' AND confirmed_platform_post_id IS NOT NULL AND published_at IS NOT NULL)
        OR state <> 'published'),
    CHECK ((approved_at IS NULL AND approved_by_auth_user_id IS NULL)
        OR (approved_at IS NOT NULL AND approved_by_auth_user_id IS NOT NULL)),
    CHECK (error_code IS NULL OR error_code ~ '^[a-z][a-z0-9_.-]{1,99}$')
);

CREATE TABLE IF NOT EXISTS publication_schedule_editions (
    id UUID PRIMARY KEY,
    master_id UUID NOT NULL,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    account_id UUID NOT NULL,
    account_edition_id UUID NOT NULL,
    content_lineage_ref VARCHAR(300) NOT NULL,
    desired_local_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    timezone VARCHAR(100) NOT NULL,
    dst_fold SMALLINT,
    scheduled_at TIMESTAMPTZ NOT NULL,
    state VARCHAR(20) NOT NULL DEFAULT 'planned',
    approval_id UUID,
    approved_by_auth_user_id UUID,
    approved_at TIMESTAMPTZ,
    confirmed_platform_post_id VARCHAR(500),
    published_at TIMESTAMPTZ,
    error_code VARCHAR(100),
    idempotency_key VARCHAR(200) NOT NULL,
    request_fingerprint CHAR(32) NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, project_id, master_id, account_edition_id),
    UNIQUE (workspace_id, project_id, idempotency_key),
    FOREIGN KEY (master_id, workspace_id)
        REFERENCES publication_schedule_masters(id, workspace_id) ON DELETE CASCADE,
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (account_id, workspace_id)
        REFERENCES fleet_accounts(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (account_edition_id, workspace_id)
        REFERENCES account_editions(id, workspace_id) ON DELETE RESTRICT,
    CHECK (char_length(btrim(content_lineage_ref)) BETWEEN 1 AND 300),
    CHECK (char_length(btrim(timezone)) BETWEEN 1 AND 100),
    CHECK (dst_fold IS NULL OR dst_fold IN (0, 1)),
    CHECK (state IN ('planned', 'approved', 'scheduled', 'paused', 'published', 'failed')),
    CHECK (char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'),
    CHECK (request_fingerprint ~ '^[0-9a-f]{32}$'),
    CHECK (version > 0),
    CHECK ((state = 'published' AND confirmed_platform_post_id IS NOT NULL AND published_at IS NOT NULL)
        OR state <> 'published'),
    CHECK ((approved_at IS NULL AND approved_by_auth_user_id IS NULL)
        OR (approved_at IS NOT NULL AND approved_by_auth_user_id IS NOT NULL)),
    CHECK (error_code IS NULL OR error_code ~ '^[a-z][a-z0-9_.-]{1,99}$')
);

CREATE INDEX IF NOT EXISTS idx_publication_schedule_masters_project
    ON publication_schedule_masters(workspace_id, project_id, scheduled_at, id);
CREATE INDEX IF NOT EXISTS idx_publication_schedule_editions_project
    ON publication_schedule_editions(workspace_id, project_id, scheduled_at, id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_publication_schedule_editions_live_slot
    ON publication_schedule_editions(workspace_id, project_id, account_id, scheduled_at)
    WHERE state IN ('planned', 'approved', 'scheduled', 'paused');

CREATE TABLE IF NOT EXISTS publication_calendar_transition_keys (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    entry_id UUID NOT NULL,
    entry_kind VARCHAR(20) NOT NULL,
    idempotency_key VARCHAR(200) NOT NULL,
    request_fingerprint VARCHAR(64) NOT NULL,
    result JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (workspace_id, project_id, idempotency_key),
    CHECK (entry_kind IN ('master', 'edition')),
    CHECK (char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'),
    CHECK (request_fingerprint ~ '^[0-9a-f]{32}$'),
    CHECK (jsonb_typeof(result) = 'object')
);

CREATE OR REPLACE FUNCTION create_publication_schedule_master_v7(
    p_master_id UUID, p_workspace_id UUID, p_project_id UUID, p_subproject_id TEXT,
    p_content_lineage_ref TEXT, p_desired_local_at TIMESTAMP,
    p_timezone TEXT, p_dst_fold SMALLINT, p_policy_version_id UUID,
    p_idempotency_key TEXT, p_auth_user_id UUID
) RETURNS SETOF publication_schedule_masters
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE inserted publication_schedule_masters%ROWTYPE; fingerprint TEXT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF NOT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = p_timezone) THEN
        RAISE EXCEPTION 'calendar timezone is not an IANA name';
    END IF;
    fingerprint := md5(jsonb_build_object('master_id', p_master_id, 'project_id', p_project_id,
        'subproject_id', p_subproject_id, 'lineage', p_content_lineage_ref,
        'local_at', p_desired_local_at, 'timezone', p_timezone, 'dst_fold', p_dst_fold,
        'policy_version_id', p_policy_version_id)::TEXT);
    SELECT * INTO inserted FROM publication_schedule_masters
    WHERE workspace_id = p_workspace_id AND project_id = p_project_id
      AND idempotency_key = btrim(p_idempotency_key);
    IF FOUND THEN
        IF inserted.request_fingerprint <> fingerprint THEN RAISE EXCEPTION 'publication calendar idempotency conflict'; END IF;
        RETURN NEXT inserted; RETURN;
    END IF;
    INSERT INTO publication_schedule_masters (
        id, workspace_id, project_id, subproject_id, content_lineage_ref,
        desired_local_at, timezone, dst_fold, scheduled_at, policy_version_id,
        idempotency_key, request_fingerprint, created_by_auth_user_id
    ) VALUES (
        p_master_id, p_workspace_id, p_project_id, NULLIF(btrim(p_subproject_id), ''),
        btrim(p_content_lineage_ref), p_desired_local_at, btrim(p_timezone), p_dst_fold,
        p_desired_local_at AT TIME ZONE p_timezone, p_policy_version_id,
        btrim(p_idempotency_key), fingerprint, p_auth_user_id
    ) RETURNING * INTO inserted;
    INSERT INTO audit_events (workspace_id, project_id, event_type, actor_type, actor_id, explanation, metadata)
    VALUES (p_workspace_id, p_project_id, 'publication_calendar.master_created', 'user', p_auth_user_id::TEXT,
        'Publication calendar master schedule created', jsonb_build_object('master_id', p_master_id, 'version', inserted.version));
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION create_publication_schedule_edition_v7(
    p_edition_schedule_id UUID, p_master_id UUID, p_account_id UUID, p_account_edition_id UUID,
    p_workspace_id UUID, p_project_id UUID, p_content_lineage_ref TEXT,
    p_desired_local_at TIMESTAMP, p_timezone TEXT, p_dst_fold SMALLINT,
    p_idempotency_key TEXT, p_auth_user_id UUID
) RETURNS SETOF publication_schedule_editions
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE inserted publication_schedule_editions%ROWTYPE; selected_master publication_schedule_masters%ROWTYPE; fingerprint TEXT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    SELECT * INTO selected_master FROM publication_schedule_masters
    WHERE id = p_master_id AND workspace_id = p_workspace_id AND project_id = p_project_id;
    IF NOT FOUND THEN RAISE EXCEPTION 'publication calendar master not found'; END IF;
    IF NOT EXISTS (
        SELECT 1 FROM fleet_accounts
        WHERE id = p_account_id AND workspace_id = p_workspace_id AND project_id = p_project_id
    ) THEN
        RAISE EXCEPTION 'publication calendar account is outside project scope';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM account_editions
        WHERE id = p_account_edition_id AND workspace_id = p_workspace_id AND project_id = p_project_id
    ) THEN
        RAISE EXCEPTION 'publication calendar Account Edition is outside project scope';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = p_timezone) THEN
        RAISE EXCEPTION 'calendar timezone is not an IANA name';
    END IF;
    fingerprint := md5(jsonb_build_object('edition_schedule_id', p_edition_schedule_id, 'master_id', p_master_id,
        'account_id', p_account_id, 'account_edition_id', p_account_edition_id,
        'lineage', p_content_lineage_ref, 'local_at', p_desired_local_at,
        'timezone', p_timezone, 'dst_fold', p_dst_fold)::TEXT);
    SELECT * INTO inserted FROM publication_schedule_editions
    WHERE workspace_id = p_workspace_id AND project_id = p_project_id
      AND idempotency_key = btrim(p_idempotency_key);
    IF FOUND THEN
        IF inserted.request_fingerprint <> fingerprint THEN RAISE EXCEPTION 'publication calendar idempotency conflict'; END IF;
        RETURN NEXT inserted; RETURN;
    END IF;
    IF EXISTS (
        SELECT 1 FROM publication_schedule_editions
        WHERE workspace_id = p_workspace_id AND project_id = p_project_id
          AND account_id = p_account_id
          AND scheduled_at = p_desired_local_at AT TIME ZONE p_timezone
    ) THEN
        RAISE EXCEPTION 'publication calendar slot conflict';
    END IF;
    INSERT INTO publication_schedule_editions (
        id, master_id, workspace_id, project_id, account_id, account_edition_id,
        content_lineage_ref, desired_local_at, timezone, dst_fold, scheduled_at,
        idempotency_key, request_fingerprint, created_by_auth_user_id
    ) VALUES (
        p_edition_schedule_id, p_master_id, p_workspace_id, p_project_id, p_account_id,
        p_account_edition_id, btrim(p_content_lineage_ref), p_desired_local_at,
        btrim(p_timezone), p_dst_fold, p_desired_local_at AT TIME ZONE p_timezone,
        btrim(p_idempotency_key), fingerprint, p_auth_user_id
    ) RETURNING * INTO inserted;
    INSERT INTO audit_events (workspace_id, project_id, event_type, actor_type, actor_id, explanation, metadata)
    VALUES (p_workspace_id, p_project_id, 'publication_calendar.edition_override_created', 'user', p_auth_user_id::TEXT,
        'Publication calendar Account Edition override created', jsonb_build_object('master_id', p_master_id, 'edition_schedule_id', p_edition_schedule_id));
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION transition_publication_schedule_v7(
    p_entry_id UUID, p_entry_kind TEXT, p_workspace_id UUID, p_project_id UUID,
    p_auth_user_id UUID, p_target_state TEXT, p_expected_version INTEGER,
    p_approval_id UUID, p_confirmed_platform_post_id TEXT, p_error_code TEXT,
    p_idempotency_key TEXT
) RETURNS SETOF JSONB
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE previous_state TEXT; current_version INTEGER; result JSONB; next_version INTEGER; fingerprint TEXT; replay JSONB;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    fingerprint := md5(jsonb_build_object('entry_id', p_entry_id, 'entry_kind', p_entry_kind,
        'target_state', p_target_state, 'expected_version', p_expected_version,
        'approval_id', p_approval_id, 'confirmed_platform_post_id', p_confirmed_platform_post_id,
        'error_code', p_error_code)::TEXT);
    SELECT t.result INTO replay FROM publication_calendar_transition_keys AS t
    WHERE t.workspace_id = p_workspace_id AND t.project_id = p_project_id
      AND t.idempotency_key = btrim(p_idempotency_key);
    IF FOUND THEN
        IF (SELECT request_fingerprint FROM publication_calendar_transition_keys
            WHERE workspace_id = p_workspace_id AND project_id = p_project_id
              AND idempotency_key = btrim(p_idempotency_key)) <> fingerprint THEN
            RAISE EXCEPTION 'publication calendar idempotency conflict';
        END IF;
        RETURN NEXT replay; RETURN;
    END IF;
    IF p_entry_kind = 'master' THEN
        SELECT state, version INTO previous_state, current_version FROM publication_schedule_masters
        WHERE id = p_entry_id AND workspace_id = p_workspace_id AND project_id = p_project_id FOR UPDATE;
    ELSE
        SELECT state, version INTO previous_state, current_version FROM publication_schedule_editions
        WHERE id = p_entry_id AND workspace_id = p_workspace_id AND project_id = p_project_id FOR UPDATE;
    END IF;
    IF previous_state IS NULL THEN RAISE EXCEPTION 'publication calendar entry not found'; END IF;
    IF current_version <> p_expected_version THEN RAISE EXCEPTION 'publication calendar version is stale'; END IF;
    IF NOT ((previous_state = 'planned' AND p_target_state IN ('approved','failed'))
        OR (previous_state = 'approved' AND p_target_state IN ('scheduled','paused','failed'))
        OR (previous_state = 'scheduled' AND p_target_state IN ('paused','published','failed'))
        OR (previous_state = 'paused' AND p_target_state IN ('approved','scheduled','failed'))) THEN
        RAISE EXCEPTION 'publication calendar transition is invalid';
    END IF;
    IF p_target_state = 'approved' AND p_approval_id IS NULL THEN
        RAISE EXCEPTION 'approved requires a durable approval id';
    END IF;
    IF p_target_state = 'published' THEN
        RAISE EXCEPTION 'calendar publication receipt required';
    END IF;
    IF p_target_state = 'published' AND NULLIF(btrim(p_confirmed_platform_post_id), '') IS NULL THEN
        RAISE EXCEPTION 'published requires a confirmed platform post id';
    END IF;
    next_version := current_version + 1;
    IF p_entry_kind = 'master' THEN
        UPDATE publication_schedule_masters SET state = p_target_state, version = next_version,
            approval_id = COALESCE(p_approval_id, approval_id),
            approved_by_auth_user_id = CASE WHEN p_target_state = 'approved' THEN p_auth_user_id ELSE approved_by_auth_user_id END,
            approved_at = CASE WHEN p_target_state = 'approved' THEN NOW() ELSE approved_at END,
            confirmed_platform_post_id = COALESCE(NULLIF(btrim(p_confirmed_platform_post_id), ''), confirmed_platform_post_id),
            published_at = CASE WHEN p_target_state = 'published' THEN NOW() ELSE published_at END,
            error_code = p_error_code, updated_at = NOW()
        WHERE id = p_entry_id AND workspace_id = p_workspace_id AND project_id = p_project_id
        RETURNING to_jsonb(publication_schedule_masters.*) INTO result;
    ELSE
        UPDATE publication_schedule_editions SET state = p_target_state, version = next_version,
            approval_id = COALESCE(p_approval_id, approval_id),
            approved_by_auth_user_id = CASE WHEN p_target_state = 'approved' THEN p_auth_user_id ELSE approved_by_auth_user_id END,
            approved_at = CASE WHEN p_target_state = 'approved' THEN NOW() ELSE approved_at END,
            confirmed_platform_post_id = COALESCE(NULLIF(btrim(p_confirmed_platform_post_id), ''), confirmed_platform_post_id),
            published_at = CASE WHEN p_target_state = 'published' THEN NOW() ELSE published_at END,
            error_code = p_error_code, updated_at = NOW()
        WHERE id = p_entry_id AND workspace_id = p_workspace_id AND project_id = p_project_id
        RETURNING to_jsonb(publication_schedule_editions.*) INTO result;
    END IF;
    INSERT INTO audit_events (workspace_id, project_id, event_type, actor_type, actor_id, explanation, metadata)
    VALUES (p_workspace_id, p_project_id, 'publication_calendar.transition', 'user', p_auth_user_id::TEXT,
        'Publication calendar state transitioned', jsonb_build_object('entry_id', p_entry_id, 'entry_kind', p_entry_kind,
        'previous_state', previous_state, 'next_state', p_target_state, 'version', next_version));
    INSERT INTO publication_calendar_transition_keys (
        workspace_id, project_id, entry_id, entry_kind, idempotency_key, request_fingerprint, result
    ) VALUES (
        p_workspace_id, p_project_id, p_entry_id, p_entry_kind, btrim(p_idempotency_key), fingerprint, result
    );
    RETURN NEXT result;
END
$function$;

CREATE OR REPLACE FUNCTION read_publication_calendar_v7(
    p_workspace_id UUID, p_project_id UUID, p_entry_id UUID DEFAULT NULL, p_limit INTEGER DEFAULT 100,
    p_from_at TIMESTAMPTZ DEFAULT NULL, p_to_at TIMESTAMPTZ DEFAULT NULL,
    p_subproject_id TEXT DEFAULT NULL, p_account_id UUID DEFAULT NULL
) RETURNS SETOF JSONB
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE result JSONB;
BEGIN
    IF p_limit < 1 OR p_limit > 500 THEN RAISE EXCEPTION 'calendar limit is invalid'; END IF;
    WITH combined AS (
        SELECT m.id AS entry_id, 'master'::TEXT AS entry_kind, m.version,
            jsonb_build_object(
                'master_entry_id', NULL, 'account_id', NULL, 'version', m.version,
                'content_lineage', jsonb_build_object('ref', m.content_lineage_ref),
                'state', m.state, 'scheduled_at_utc', m.scheduled_at,
                'timezone', m.timezone, 'local_datetime', m.desired_local_at,
                'owner_moscow_datetime', m.scheduled_at AT TIME ZONE 'Europe/Moscow',
                'dst_resolution', CASE WHEN m.dst_fold = 0 THEN 'fold_0' WHEN m.dst_fold = 1 THEN 'fold_1' ELSE 'not_applicable' END,
                'approval', jsonb_build_object('approval_id', m.approval_id, 'actor', m.approved_by_auth_user_id,
                    'occurred_at', m.approved_at, 'policy_version', m.policy_version_id),
                'publication', jsonb_build_object('platform_post_id', m.confirmed_platform_post_id, 'published_at', m.published_at),
                'audit', jsonb_build_object('created_at', m.created_at, 'updated_at', m.updated_at, 'last_actor', m.created_by_auth_user_id),
                'media_operation', NULL, 'error_code', m.error_code
            ) AS item
        FROM publication_schedule_masters m
        WHERE m.workspace_id = p_workspace_id AND m.project_id = p_project_id
          AND (p_entry_id IS NULL OR m.id = p_entry_id)
          AND (p_from_at IS NULL OR m.scheduled_at >= p_from_at)
          AND (p_to_at IS NULL OR m.scheduled_at <= p_to_at)
          AND (p_subproject_id IS NULL OR m.subproject_id = p_subproject_id)
        UNION ALL
        SELECT e.id, 'edition'::TEXT, e.version,
            jsonb_build_object(
                'master_entry_id', e.master_id, 'account_id', e.account_id, 'version', e.version,
                'account_edition_ref', e.account_edition_id,
                'content_lineage', jsonb_build_object('ref', e.content_lineage_ref),
                'state', e.state, 'scheduled_at_utc', e.scheduled_at,
                'timezone', e.timezone, 'local_datetime', e.desired_local_at,
                'owner_moscow_datetime', e.scheduled_at AT TIME ZONE 'Europe/Moscow',
                'dst_resolution', CASE WHEN e.dst_fold = 0 THEN 'fold_0' WHEN e.dst_fold = 1 THEN 'fold_1' ELSE 'not_applicable' END,
                'approval', jsonb_build_object('approval_id', e.approval_id, 'actor', e.approved_by_auth_user_id,
                    'occurred_at', e.approved_at, 'policy_version', NULL),
                'publication', jsonb_build_object('platform_post_id', e.confirmed_platform_post_id, 'published_at', e.published_at),
                'audit', jsonb_build_object('created_at', e.created_at, 'updated_at', e.updated_at, 'last_actor', e.created_by_auth_user_id),
                'media_operation', NULL, 'error_code', e.error_code
            ) AS item
        FROM publication_schedule_editions e
        WHERE e.workspace_id = p_workspace_id AND e.project_id = p_project_id
          AND (p_entry_id IS NULL OR e.id = p_entry_id)
          AND (p_from_at IS NULL OR e.scheduled_at >= p_from_at)
          AND (p_to_at IS NULL OR e.scheduled_at <= p_to_at)
          AND (p_account_id IS NULL OR e.account_id = p_account_id)
        ORDER BY entry_id
        LIMIT p_limit
    )
    SELECT jsonb_build_object(
        'status', CASE WHEN count(*) = 0 THEN 'empty' ELSE 'ready' END,
        'workspace_id', p_workspace_id, 'project_id', p_project_id,
        'items', COALESCE(jsonb_agg(jsonb_build_object('entry_id', entry_id, 'entry_kind', entry_kind, 'version', version, 'data', item) ORDER BY entry_id), '[]'::jsonb),
        'freshness', jsonb_build_object('as_of', NOW(), 'complete', TRUE), 'unavailable', NULL
    ) INTO result FROM combined;
    RETURN NEXT result;
END
$function$;

DO $rls$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY['publication_schedule_masters', 'publication_schedule_editions'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
        EXECUTE format('DROP POLICY IF EXISTS %I ON %I', table_name || '_member_read_v7', table_name);
        EXECUTE format('CREATE POLICY %I ON %I FOR SELECT TO authenticated USING (is_active_workspace_member(workspace_id))', table_name || '_member_read_v7', table_name);
    END LOOP;
END
$rls$;

REVOKE ALL ON TABLE publication_schedule_masters, publication_schedule_editions, publication_calendar_transition_keys FROM PUBLIC, anon, authenticated;
GRANT SELECT ON TABLE publication_schedule_masters, publication_schedule_editions TO authenticated;
GRANT EXECUTE ON FUNCTION read_publication_calendar_v7(UUID, UUID, UUID, INTEGER, TIMESTAMPTZ, TIMESTAMPTZ, TEXT, UUID) TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION create_publication_schedule_master_v7(UUID, UUID, UUID, TEXT, TEXT, TIMESTAMP, TEXT, SMALLINT, UUID, TEXT, UUID) TO service_role;
GRANT EXECUTE ON FUNCTION create_publication_schedule_edition_v7(UUID, UUID, UUID, UUID, UUID, UUID, TEXT, TIMESTAMP, TEXT, SMALLINT, TEXT, UUID) TO service_role;
GRANT EXECUTE ON FUNCTION transition_publication_schedule_v7(UUID, TEXT, UUID, UUID, UUID, TEXT, INTEGER, UUID, TEXT, TEXT, TEXT) TO service_role;

COMMIT;
