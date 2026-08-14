-- Additive Phase 6: единый Publication Service и Account Fleet.
-- Legacy accounts/publications/direct_publish_* не изменяются.
-- Требует миграции 16–20 и применяется при PUBLICATION_V6=false.
BEGIN;

CREATE TABLE IF NOT EXISTS platform_connections (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    platform VARCHAR(40) NOT NULL,
    adapter_key VARCHAR(80) NOT NULL,
    external_connection_ref VARCHAR(300) NOT NULL,
    credential_reference VARCHAR(500),
    capabilities JSONB NOT NULL DEFAULT '{}'::jsonb,
    maturity VARCHAR(20) NOT NULL DEFAULT 'EXPERIMENTAL',
    operational_status VARCHAR(30) NOT NULL DEFAULT 'inactive',
    token_status VARCHAR(30) NOT NULL DEFAULT 'unknown',
    token_expires_at TIMESTAMPTZ,
    refresh_after TIMESTAMPTZ,
    last_validated_at TIMESTAMPTZ,
    last_error_code VARCHAR(100),
    last_error_summary VARCHAR(1000),
    version INTEGER NOT NULL DEFAULT 1,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (project_id, platform, external_connection_ref),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (platform ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (adapter_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (
        char_length(btrim(external_connection_ref)) BETWEEN 1 AND 300
    ),
    CHECK (
        credential_reference IS NULL
        OR (
            char_length(credential_reference) BETWEEN 8 AND 500
            AND credential_reference ~
                '^(vault|supabase-vault|env|secret-manager)://[A-Za-z0-9._:/-]+$'
        )
    ),
    CHECK (jsonb_typeof(capabilities) = 'object'),
    CHECK (maturity IN (
        'EXPERIMENTAL', 'CANARY', 'STABLE', 'DEGRADED', 'DISABLED'
    )),
    CHECK (operational_status IN (
        'inactive', 'validating', 'connected', 'degraded',
        'auth_failed', 'disabled'
    )),
    CHECK (token_status IN (
        'unknown', 'valid', 'expiring', 'expired',
        'refresh_failed', 'not_applicable'
    )),
    CHECK (
        refresh_after IS NULL
        OR token_expires_at IS NULL
        OR refresh_after < token_expires_at
    ),
    CHECK (
        (last_error_code IS NULL AND last_error_summary IS NULL)
        OR (
            last_error_code ~ '^[a-z][a-z0-9_.-]{1,99}$'
            AND char_length(btrim(last_error_summary)) BETWEEN 1 AND 1000
        )
    ),
    CHECK (version > 0)
);

CREATE TABLE IF NOT EXISTS fleet_accounts (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    connection_id UUID NOT NULL,
    platform VARCHAR(40) NOT NULL,
    external_account_id VARCHAR(300) NOT NULL,
    display_name VARCHAR(200) NOT NULL,
    brand_profile_id UUID,
    persona_profile_id UUID,
    market_id UUID,
    account_mode VARCHAR(40) NOT NULL,
    risk_class VARCHAR(30) NOT NULL DEFAULT 'white',
    status VARCHAR(30) NOT NULL DEFAULT 'paused',
    health_score SMALLINT NOT NULL DEFAULT 100,
    publish_daily_cap INTEGER NOT NULL DEFAULT 3,
    min_interval_seconds INTEGER NOT NULL DEFAULT 3600,
    timezone VARCHAR(100) NOT NULL DEFAULT 'UTC',
    reuse_policy VARCHAR(40) NOT NULL,
    master_account_id UUID,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    auto_pause_threshold INTEGER NOT NULL DEFAULT 3,
    last_publication_at TIMESTAMPTZ,
    last_error_code VARCHAR(100),
    last_error_at TIMESTAMPTZ,
    legacy_account_id TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (connection_id, external_account_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (connection_id, workspace_id)
        REFERENCES platform_connections(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (brand_profile_id, workspace_id)
        REFERENCES brand_profiles(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (persona_profile_id, workspace_id)
        REFERENCES persona_profiles(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (market_id, workspace_id)
        REFERENCES markets(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (master_account_id, workspace_id)
        REFERENCES fleet_accounts(id, workspace_id) ON DELETE RESTRICT,
    CHECK (platform ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (
        char_length(btrim(external_account_id)) BETWEEN 1 AND 300
        AND external_account_id !~* '(token|secret|password|api[_-]?key)'
    ),
    CHECK (char_length(btrim(display_name)) BETWEEN 1 AND 200),
    CHECK (account_mode IN (
        'UNIFIED_BRAND', 'THEMATIC_PAGE', 'PERSONA',
        'MASTER_DERIVED', 'MIXED'
    )),
    CHECK (risk_class IN (
        'white', 'general', 'experimental', 'high_risk'
    )),
    CHECK (status IN (
        'active', 'warming', 'limited', 'degraded', 'token_expiring',
        'auth_failed', 'restricted', 'paused', 'quarantined', 'archived'
    )),
    CHECK (health_score BETWEEN 0 AND 100),
    CHECK (publish_daily_cap BETWEEN 1 AND 1000),
    CHECK (min_interval_seconds BETWEEN 60 AND 86400),
    CHECK (char_length(btrim(timezone)) BETWEEN 1 AND 100),
    CHECK (reuse_policy IN (
        'EXACT_REUSE_ALLOWED', 'PLATFORM_ADAPTATION_REQUIRED',
        'ACCOUNT_EDITION_REQUIRED', 'FULL_UNIQUE_REQUIRED'
    )),
    CHECK (master_account_id IS NULL OR master_account_id <> id),
    CHECK (consecutive_failures >= 0),
    CHECK (auto_pause_threshold BETWEEN 1 AND 20),
    CHECK (
        last_error_code IS NULL
        OR last_error_code ~ '^[a-z][a-z0-9_.-]{1,99}$'
    ),
    CHECK (
        legacy_account_id IS NULL
        OR char_length(btrim(legacy_account_id)) BETWEEN 1 AND 300
    ),
    CHECK (version > 0)
);

CREATE TABLE IF NOT EXISTS account_health_events (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    account_id UUID NOT NULL,
    event_type VARCHAR(60) NOT NULL,
    previous_status VARCHAR(30) NOT NULL,
    current_status VARCHAR(30) NOT NULL,
    health_score SMALLINT NOT NULL,
    reason_code VARCHAR(100) NOT NULL,
    reason_summary VARCHAR(1000) NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    observed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by_type VARCHAR(20) NOT NULL,
    created_by_id VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (account_id, workspace_id)
        REFERENCES fleet_accounts(id, workspace_id) ON DELETE RESTRICT,
    CHECK (event_type IN (
        'connection_check', 'token_lifecycle', 'platform_signal',
        'publication_success', 'publication_failure', 'manual_status'
    )),
    CHECK (previous_status IN (
        'active', 'warming', 'limited', 'degraded', 'token_expiring',
        'auth_failed', 'restricted', 'paused', 'quarantined', 'archived'
    )),
    CHECK (current_status IN (
        'active', 'warming', 'limited', 'degraded', 'token_expiring',
        'auth_failed', 'restricted', 'paused', 'quarantined', 'archived'
    )),
    CHECK (health_score BETWEEN 0 AND 100),
    CHECK (reason_code ~ '^[a-z][a-z0-9_.-]{1,99}$'),
    CHECK (char_length(btrim(reason_summary)) BETWEEN 1 AND 1000),
    CHECK (jsonb_typeof(details) = 'object'),
    CHECK (created_by_type IN ('user', 'worker', 'system')),
    CHECK (char_length(btrim(created_by_id)) BETWEEN 1 AND 200)
);

CREATE TABLE IF NOT EXISTS calendar_slots (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    account_id UUID NOT NULL,
    platform VARCHAR(40) NOT NULL,
    slot_kind VARCHAR(20) NOT NULL,
    requested_for TIMESTAMPTZ NOT NULL,
    scheduled_for TIMESTAMPTZ NOT NULL,
    local_date DATE NOT NULL,
    timezone VARCHAR(100) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'reserved',
    constraints_snapshot JSONB NOT NULL,
    supersedes_id UUID,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (account_id, scheduled_for),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (account_id, workspace_id)
        REFERENCES fleet_accounts(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (supersedes_id, workspace_id)
        REFERENCES calendar_slots(id, workspace_id) ON DELETE RESTRICT,
    CHECK (platform ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (slot_kind IN ('baseline', 'optimized', 'manual')),
    CHECK (scheduled_for >= requested_for),
    CHECK (char_length(btrim(timezone)) BETWEEN 1 AND 100),
    CHECK (status IN ('reserved', 'consumed', 'released', 'rescheduled')),
    CHECK (jsonb_typeof(constraints_snapshot) = 'object'),
    CHECK (supersedes_id IS NULL OR supersedes_id <> id)
);

CREATE TABLE IF NOT EXISTS publication_jobs (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    account_id UUID NOT NULL,
    connection_id UUID NOT NULL,
    calendar_slot_id UUID NOT NULL,
    master_creative_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    platform_variant_id UUID NOT NULL,
    account_edition_id UUID NOT NULL,
    action_proposal_id UUID,
    policy_version_id UUID,
    generic_job_id UUID,
    platform VARCHAR(40) NOT NULL,
    state VARCHAR(30) NOT NULL DEFAULT 'draft',
    content_snapshot JSONB NOT NULL,
    policy_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    idempotency_key VARCHAR(200) NOT NULL,
    remote_idempotency_key VARCHAR(200) NOT NULL,
    remote_request_id VARCHAR(500),
    confirmed_platform_post_id VARCHAR(500),
    scheduled_for TIMESTAMPTZ NOT NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 8,
    last_error_code VARCHAR(100),
    last_error_summary VARCHAR(1000),
    last_safe_to_retry BOOLEAN,
    approved_by_auth_user_id UUID,
    approved_at TIMESTAMPTZ,
    submitted_at TIMESTAMPTZ,
    published_at TIMESTAMPTZ,
    metrics_active_at TIMESTAMPTZ,
    cancelled_at TIMESTAMPTZ,
    manual_retry_count INTEGER NOT NULL DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 1,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, idempotency_key),
    UNIQUE (workspace_id, remote_idempotency_key),
    UNIQUE (generic_job_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (account_id, workspace_id)
        REFERENCES fleet_accounts(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (connection_id, workspace_id)
        REFERENCES platform_connections(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (calendar_slot_id, workspace_id)
        REFERENCES calendar_slots(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (master_creative_id, workspace_id)
        REFERENCES master_creatives(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (revision_id, workspace_id)
        REFERENCES creative_revisions(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (platform_variant_id, workspace_id)
        REFERENCES platform_variants(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (account_edition_id, workspace_id)
        REFERENCES account_editions(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (action_proposal_id, workspace_id)
        REFERENCES action_proposals(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (policy_version_id)
        REFERENCES policy_versions(id) ON DELETE RESTRICT,
    FOREIGN KEY (generic_job_id, workspace_id)
        REFERENCES jobs(id, workspace_id) ON DELETE RESTRICT,
    CHECK (platform ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (state IN (
        'draft', 'approved_by_policy', 'scheduled', 'queued',
        'publishing', 'processing', 'published', 'metrics_active',
        'retry_wait', 'failed', 'dead_letter', 'paused', 'cancelled'
    )),
    CHECK (jsonb_typeof(content_snapshot) = 'object'),
    CHECK (jsonb_typeof(policy_snapshot) = 'object'),
    CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    ),
    CHECK (
        char_length(remote_idempotency_key) BETWEEN 8 AND 200
        AND remote_idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    ),
    CHECK (
        remote_request_id IS NULL
        OR char_length(btrim(remote_request_id)) BETWEEN 1 AND 500
    ),
    CHECK (
        confirmed_platform_post_id IS NULL
        OR char_length(btrim(confirmed_platform_post_id)) BETWEEN 1 AND 500
    ),
    CHECK (attempt_count BETWEEN 0 AND max_attempts),
    CHECK (max_attempts BETWEEN 1 AND 100),
    CHECK (
        (state IN ('published', 'metrics_active')
            AND confirmed_platform_post_id IS NOT NULL
            AND published_at IS NOT NULL)
        OR state NOT IN ('published', 'metrics_active')
    ),
    CHECK (
        (state = 'metrics_active' AND metrics_active_at IS NOT NULL)
        OR state <> 'metrics_active'
    ),
    CHECK (
        (state = 'cancelled' AND cancelled_at IS NOT NULL)
        OR state <> 'cancelled'
    ),
    CHECK (
        (approved_at IS NULL AND approved_by_auth_user_id IS NULL)
        OR (approved_at IS NOT NULL AND approved_by_auth_user_id IS NOT NULL)
    ),
    CHECK (
        (last_error_code IS NULL AND last_error_summary IS NULL)
        OR (
            last_error_code ~ '^[a-z][a-z0-9_.-]{1,99}$'
            AND char_length(btrim(last_error_summary)) BETWEEN 1 AND 1000
        )
    ),
    CHECK (manual_retry_count BETWEEN 0 AND 100),
    CHECK (version > 0)
);

CREATE TABLE IF NOT EXISTS publication_attempts (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    publication_job_id UUID NOT NULL,
    generic_job_id UUID NOT NULL,
    attempt_no INTEGER NOT NULL,
    stage VARCHAR(20) NOT NULL,
    outcome VARCHAR(30) NOT NULL,
    adapter_key VARCHAR(80) NOT NULL,
    remote_request_id VARCHAR(500),
    platform_post_id VARCHAR(500),
    response_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_code VARCHAR(100),
    error_summary VARCHAR(1000),
    safe_to_retry BOOLEAN NOT NULL DEFAULT FALSE,
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    worker_id VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (publication_job_id, attempt_no),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (publication_job_id, workspace_id)
        REFERENCES publication_jobs(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (generic_job_id, workspace_id)
        REFERENCES jobs(id, workspace_id) ON DELETE RESTRICT,
    CHECK (attempt_no > 0),
    CHECK (stage IN (
        'validate', 'submit', 'poll', 'refresh', 'cancel'
    )),
    CHECK (outcome IN (
        'requested', 'pending', 'confirmed',
        'retryable_failure', 'terminal_failure'
    )),
    CHECK (adapter_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (
        remote_request_id IS NULL
        OR char_length(btrim(remote_request_id)) BETWEEN 1 AND 500
    ),
    CHECK (
        platform_post_id IS NULL
        OR char_length(btrim(platform_post_id)) BETWEEN 1 AND 500
    ),
    CHECK (jsonb_typeof(response_snapshot) = 'object'),
    CHECK (
        (error_code IS NULL AND error_summary IS NULL)
        OR (
            error_code ~ '^[a-z][a-z0-9_.-]{1,99}$'
            AND char_length(btrim(error_summary)) BETWEEN 1 AND 1000
        )
    ),
    CHECK (completed_at >= started_at),
    CHECK (char_length(btrim(worker_id)) BETWEEN 1 AND 200)
);

CREATE TABLE IF NOT EXISTS platform_posts (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    publication_job_id UUID NOT NULL,
    account_id UUID NOT NULL,
    connection_id UUID NOT NULL,
    platform VARCHAR(40) NOT NULL,
    external_post_id VARCHAR(500) NOT NULL,
    post_url VARCHAR(2000),
    status VARCHAR(20) NOT NULL DEFAULT 'published',
    confirmation_snapshot JSONB NOT NULL,
    confirmed_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (publication_job_id),
    UNIQUE (connection_id, external_post_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (publication_job_id, workspace_id)
        REFERENCES publication_jobs(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (account_id, workspace_id)
        REFERENCES fleet_accounts(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (connection_id, workspace_id)
        REFERENCES platform_connections(id, workspace_id) ON DELETE RESTRICT,
    CHECK (platform ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (char_length(btrim(external_post_id)) BETWEEN 1 AND 500),
    CHECK (
        post_url IS NULL
        OR (
            char_length(post_url) <= 2000
            AND post_url ~ '^https://'
        )
    ),
    CHECK (status IN ('published', 'deleted', 'unavailable')),
    CHECK (jsonb_typeof(confirmation_snapshot) = 'object')
);

CREATE TABLE IF NOT EXISTS post_metric_snapshots (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    platform_post_id UUID NOT NULL,
    captured_at TIMESTAMPTZ NOT NULL,
    metrics JSONB NOT NULL,
    response_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by_type VARCHAR(20) NOT NULL,
    created_by_id VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (platform_post_id, captured_at),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (platform_post_id, workspace_id)
        REFERENCES platform_posts(id, workspace_id) ON DELETE RESTRICT,
    CHECK (jsonb_typeof(metrics) = 'object'),
    CHECK (jsonb_typeof(response_snapshot) = 'object'),
    CHECK (created_by_type IN ('worker', 'system', 'user')),
    CHECK (char_length(btrim(created_by_id)) BETWEEN 1 AND 200)
);

CREATE TABLE IF NOT EXISTS alerts (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    severity VARCHAR(20) NOT NULL,
    category VARCHAR(60) NOT NULL,
    entity_type VARCHAR(60) NOT NULL,
    entity_id UUID,
    reason_code VARCHAR(100) NOT NULL,
    message VARCHAR(2000) NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    acknowledged_at TIMESTAMPTZ,
    acknowledged_by_auth_user_id UUID,
    resolved_at TIMESTAMPTZ,
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (severity IN ('info', 'warning', 'critical')),
    CHECK (category ~ '^[a-z][a-z0-9_.-]{1,59}$'),
    CHECK (entity_type ~ '^[a-z][a-z0-9_.-]{1,59}$'),
    CHECK (reason_code ~ '^[a-z][a-z0-9_.-]{1,99}$'),
    CHECK (char_length(btrim(message)) BETWEEN 1 AND 2000),
    CHECK (jsonb_typeof(details) = 'object'),
    CHECK (status IN ('open', 'acknowledged', 'resolved')),
    CHECK (
        (status = 'open'
            AND acknowledged_at IS NULL
            AND resolved_at IS NULL)
        OR (status = 'acknowledged'
            AND acknowledged_at IS NOT NULL
            AND acknowledged_by_auth_user_id IS NOT NULL
            AND resolved_at IS NULL)
        OR (status = 'resolved' AND resolved_at IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_platform_connections_project
    ON platform_connections (
        workspace_id, project_id, platform, operational_status
    );
CREATE INDEX IF NOT EXISTS idx_fleet_accounts_project
    ON fleet_accounts (
        workspace_id, project_id, platform, status, health_score
    );
CREATE INDEX IF NOT EXISTS idx_account_health_account
    ON account_health_events (workspace_id, account_id, observed_at DESC);
CREATE INDEX IF NOT EXISTS idx_calendar_slots_due
    ON calendar_slots (
        workspace_id, status, scheduled_for, account_id
    );
CREATE INDEX IF NOT EXISTS idx_publication_jobs_state
    ON publication_jobs (
        workspace_id, state, scheduled_for, account_id
    );
CREATE INDEX IF NOT EXISTS idx_publication_attempts_job
    ON publication_attempts (
        workspace_id, publication_job_id, attempt_no DESC
    );
CREATE INDEX IF NOT EXISTS idx_platform_posts_account
    ON platform_posts (workspace_id, account_id, confirmed_at DESC);
CREATE INDEX IF NOT EXISTS idx_post_metrics_post
    ON post_metric_snapshots (
        workspace_id, platform_post_id, captured_at DESC
    );
CREATE INDEX IF NOT EXISTS idx_alerts_open
    ON alerts (workspace_id, status, severity, created_at DESC);

CREATE OR REPLACE FUNCTION prevent_publication_history_mutation_v6()
RETURNS TRIGGER LANGUAGE plpgsql AS $function$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END
$function$;

DO $append_only$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'account_health_events', 'publication_attempts',
        'platform_posts', 'post_metric_snapshots'
    ] LOOP
        EXECUTE format(
            'DROP TRIGGER IF EXISTS %I ON %I',
            table_name || '_append_only_v6',
            table_name
        );
        EXECUTE format(
            'CREATE TRIGGER %I BEFORE UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION '
            'prevent_publication_history_mutation_v6()',
            table_name || '_append_only_v6',
            table_name
        );
    END LOOP;
END
$append_only$;

CREATE OR REPLACE FUNCTION assert_publication_owner_v6(
    p_workspace_id UUID,
    p_auth_user_id UUID
) RETURNS VOID
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM workspace_members member
        WHERE member.workspace_id = p_workspace_id
          AND member.auth_user_id = p_auth_user_id
          AND member.status = 'active'
          AND member.role_key IN ('owner', 'admin')
    ) THEN
        RAISE EXCEPTION 'publication owner access denied';
    END IF;
END
$function$;

CREATE OR REPLACE FUNCTION create_platform_connection_v6(
    p_connection_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF platform_connections
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing platform_connections%ROWTYPE;
    inserted platform_connections%ROWTYPE;
    maturity_value TEXT;
BEGIN
    PERFORM assert_publication_owner_v6(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'capabilities', '{}'::jsonb)
       ) <> 'object' THEN
        RAISE EXCEPTION 'platform connection payload is invalid';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id AND workspace_id = p_workspace_id
    ) THEN RAISE EXCEPTION 'project not found'; END IF;
    SELECT * INTO existing
    FROM platform_connections WHERE id = p_connection_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.project_id <> p_project_id THEN
            RAISE EXCEPTION 'platform connection idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    maturity_value := upper(COALESCE(
        NULLIF(p_payload->>'maturity', ''),
        'EXPERIMENTAL'
    ));
    IF maturity_value NOT IN ('EXPERIMENTAL', 'CANARY') THEN
        RAISE EXCEPTION 'new adapter maturity must be experimental or canary';
    END IF;
    INSERT INTO platform_connections (
        id, workspace_id, project_id, platform, adapter_key,
        external_connection_ref, credential_reference, capabilities,
        maturity, operational_status, token_status, token_expires_at,
        refresh_after, created_by_auth_user_id
    ) VALUES (
        p_connection_id, p_workspace_id, p_project_id,
        lower(btrim(p_payload->>'platform')),
        lower(btrim(p_payload->>'adapter_key')),
        btrim(p_payload->>'external_connection_ref'),
        NULLIF(btrim(COALESCE(p_payload->>'credential_reference', '')), ''),
        COALESCE(p_payload->'capabilities', '{}'::jsonb),
        maturity_value,
        COALESCE(NULLIF(p_payload->>'operational_status', ''), 'inactive'),
        COALESCE(NULLIF(p_payload->>'token_status', ''), 'unknown'),
        NULLIF(p_payload->>'token_expires_at', '')::TIMESTAMPTZ,
        NULLIF(p_payload->>'refresh_after', '')::TIMESTAMPTZ,
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION update_platform_connection_v6(
    p_connection_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER,
    p_payload JSONB
) RETURNS SETOF platform_connections
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_connection platform_connections%ROWTYPE;
    updated platform_connections%ROWTYPE;
    maturity_value TEXT;
    status_value TEXT;
    token_value TEXT;
BEGIN
    PERFORM assert_publication_owner_v6(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'capabilities', '{}'::jsonb)
       ) <> 'object' THEN
        RAISE EXCEPTION 'platform connection update is invalid';
    END IF;
    SELECT * INTO selected_connection
    FROM platform_connections
    WHERE id = p_connection_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'platform connection not found'; END IF;
    IF selected_connection.version <> p_expected_version THEN
        RAISE EXCEPTION 'platform connection version conflict';
    END IF;
    maturity_value := upper(COALESCE(
        NULLIF(p_payload->>'maturity', ''),
        selected_connection.maturity
    ));
    status_value := COALESCE(
        NULLIF(p_payload->>'operational_status', ''),
        selected_connection.operational_status
    );
    token_value := COALESCE(
        NULLIF(p_payload->>'token_status', ''),
        selected_connection.token_status
    );
    IF maturity_value = 'STABLE'
       AND (
            COALESCE((p_payload->>'stable_promotion_confirmed')::BOOLEAN, FALSE)
                IS NOT TRUE
            OR char_length(btrim(COALESCE(
                p_payload->>'promotion_evidence',
                ''
            ))) < 20
       ) THEN
        RAISE EXCEPTION 'stable maturity requires explicit evidence';
    END IF;
    UPDATE platform_connections
    SET capabilities = COALESCE(
            p_payload->'capabilities',
            selected_connection.capabilities
        ),
        maturity = maturity_value,
        operational_status = status_value,
        token_status = token_value,
        token_expires_at = COALESCE(
            NULLIF(p_payload->>'token_expires_at', '')::TIMESTAMPTZ,
            selected_connection.token_expires_at
        ),
        refresh_after = COALESCE(
            NULLIF(p_payload->>'refresh_after', '')::TIMESTAMPTZ,
            selected_connection.refresh_after
        ),
        last_validated_at = CASE
            WHEN COALESCE(
                (p_payload->>'validated')::BOOLEAN,
                FALSE
            ) THEN NOW()
            ELSE selected_connection.last_validated_at
        END,
        last_error_code = NULLIF(p_payload->>'error_code', ''),
        last_error_summary = NULLIF(
            btrim(COALESCE(p_payload->>'error_summary', '')),
            ''
        ),
        version = version + 1,
        updated_at = NOW()
    WHERE id = p_connection_id
    RETURNING * INTO updated;
    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        p_workspace_id, p_project_id, 'publication.connection_updated',
        'user', p_auth_user_id::TEXT, 'Platform connection state updated',
        jsonb_build_object(
            'connection_id', p_connection_id,
            'maturity', maturity_value,
            'operational_status', status_value,
            'token_status', token_value
        )
    );
    RETURN NEXT updated;
END
$function$;

CREATE OR REPLACE FUNCTION create_fleet_account_v6(
    p_account_id UUID,
    p_connection_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF fleet_accounts
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_connection platform_connections%ROWTYPE;
    selected_master fleet_accounts%ROWTYPE;
    existing fleet_accounts%ROWTYPE;
    inserted fleet_accounts%ROWTYPE;
    brand_value UUID;
    persona_value UUID;
    market_value UUID;
    master_value UUID;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'fleet account payload is invalid';
    END IF;
    SELECT * INTO selected_connection
    FROM platform_connections
    WHERE id = p_connection_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id;
    IF NOT FOUND THEN RAISE EXCEPTION 'platform connection not found'; END IF;
    SELECT * INTO existing FROM fleet_accounts WHERE id = p_account_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.connection_id <> p_connection_id THEN
            RAISE EXCEPTION 'fleet account idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    brand_value := NULLIF(p_payload->>'brand_profile_id', '')::UUID;
    persona_value := NULLIF(p_payload->>'persona_profile_id', '')::UUID;
    market_value := NULLIF(p_payload->>'market_id', '')::UUID;
    master_value := NULLIF(p_payload->>'master_account_id', '')::UUID;
    IF brand_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM brand_profiles
        WHERE id = brand_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND status = 'active'
    ) THEN RAISE EXCEPTION 'fleet account brand profile is invalid'; END IF;
    IF persona_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM persona_profiles
        WHERE id = persona_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND status = 'active'
    ) THEN RAISE EXCEPTION 'fleet account persona profile is invalid'; END IF;
    IF market_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM markets
        WHERE id = market_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'fleet account market is invalid'; END IF;
    IF master_value IS NOT NULL THEN
        SELECT * INTO selected_master FROM fleet_accounts
        WHERE id = master_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id;
        IF NOT FOUND
           OR selected_master.platform <> selected_connection.platform THEN
            RAISE EXCEPTION 'fleet master account is invalid';
        END IF;
    END IF;
    INSERT INTO fleet_accounts (
        id, workspace_id, project_id, connection_id, platform,
        external_account_id, display_name, brand_profile_id,
        persona_profile_id, market_id, account_mode, risk_class, status,
        health_score, publish_daily_cap, min_interval_seconds, timezone,
        reuse_policy, master_account_id, auto_pause_threshold,
        legacy_account_id, created_by_auth_user_id
    ) VALUES (
        p_account_id, p_workspace_id, p_project_id, p_connection_id,
        selected_connection.platform,
        btrim(p_payload->>'external_account_id'),
        btrim(p_payload->>'display_name'), brand_value, persona_value,
        market_value, upper(p_payload->>'account_mode'),
        COALESCE(NULLIF(p_payload->>'risk_class', ''), 'white'),
        COALESCE(NULLIF(p_payload->>'status', ''), 'paused'),
        COALESCE((p_payload->>'health_score')::SMALLINT, 100),
        COALESCE((p_payload->>'publish_daily_cap')::INTEGER, 3),
        COALESCE((p_payload->>'min_interval_seconds')::INTEGER, 3600),
        COALESCE(NULLIF(p_payload->>'timezone', ''), 'UTC'),
        upper(p_payload->>'reuse_policy'), master_value,
        COALESCE((p_payload->>'auto_pause_threshold')::INTEGER, 3),
        NULLIF(btrim(COALESCE(p_payload->>'legacy_account_id', '')), ''),
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION record_account_health_v6(
    p_event_id UUID,
    p_account_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF account_health_events
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_account fleet_accounts%ROWTYPE;
    existing account_health_events%ROWTYPE;
    inserted account_health_events%ROWTYPE;
    status_value TEXT;
    score_value SMALLINT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'details', '{}'::jsonb)) <> 'object' THEN
        RAISE EXCEPTION 'account health payload is invalid';
    END IF;
    SELECT * INTO selected_account FROM fleet_accounts
    WHERE id = p_account_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'fleet account not found'; END IF;
    SELECT * INTO existing FROM account_health_events WHERE id = p_event_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.account_id <> p_account_id THEN
            RAISE EXCEPTION 'account health idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    status_value := COALESCE(
        NULLIF(p_payload->>'current_status', ''),
        selected_account.status
    );
    score_value := COALESCE(
        (p_payload->>'health_score')::SMALLINT,
        selected_account.health_score
    );
    INSERT INTO account_health_events (
        id, workspace_id, project_id, account_id, event_type,
        previous_status, current_status, health_score, reason_code,
        reason_summary, details, observed_at, created_by_type, created_by_id
    ) VALUES (
        p_event_id, p_workspace_id, p_project_id, p_account_id,
        COALESCE(NULLIF(p_payload->>'event_type', ''), 'manual_status'),
        selected_account.status, status_value, score_value,
        lower(p_payload->>'reason_code'),
        btrim(p_payload->>'reason_summary'),
        COALESCE(p_payload->'details', '{}'::jsonb),
        COALESCE(
            NULLIF(p_payload->>'observed_at', '')::TIMESTAMPTZ,
            NOW()
        ),
        'user', p_auth_user_id::TEXT
    ) RETURNING * INTO inserted;
    UPDATE fleet_accounts
    SET status = status_value,
        health_score = score_value,
        version = version + 1,
        updated_at = NOW()
    WHERE id = p_account_id;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION reserve_calendar_slot_v6(
    p_slot_id UUID,
    p_account_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF calendar_slots
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_account fleet_accounts%ROWTYPE;
    selected_connection platform_connections%ROWTYPE;
    existing calendar_slots%ROWTYPE;
    inserted calendar_slots%ROWTYPE;
    requested_value TIMESTAMPTZ;
    scheduled_value TIMESTAMPTZ;
    last_scheduled TIMESTAMPTZ;
    local_date_value DATE;
    day_count INTEGER;
    stagger_seconds INTEGER;
    guard_count INTEGER := 0;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'calendar slot payload is invalid';
    END IF;
    SELECT * INTO selected_account FROM fleet_accounts
    WHERE id = p_account_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'fleet account not found'; END IF;
    IF selected_account.status NOT IN ('active', 'warming', 'limited') THEN
        RAISE EXCEPTION 'fleet account is not schedulable';
    END IF;
    SELECT * INTO selected_connection FROM platform_connections
    WHERE id = selected_account.connection_id
      AND workspace_id = p_workspace_id;
    IF selected_connection.operational_status <> 'connected'
       OR selected_connection.maturity IN ('DEGRADED', 'DISABLED') THEN
        RAISE EXCEPTION 'platform connection is not schedulable';
    END IF;
    SELECT * INTO existing FROM calendar_slots WHERE id = p_slot_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.account_id <> p_account_id THEN
            RAISE EXCEPTION 'calendar slot idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    requested_value := (p_payload->>'requested_for')::TIMESTAMPTZ;
    IF requested_value < NOW() - INTERVAL '1 minute'
       OR requested_value > NOW() + INTERVAL '366 days' THEN
        RAISE EXCEPTION 'calendar requested time is invalid';
    END IF;
    SELECT MAX(slot.scheduled_for) INTO last_scheduled
    FROM calendar_slots slot
    WHERE slot.account_id = p_account_id
      AND slot.status IN ('reserved', 'consumed');
    scheduled_value := GREATEST(
        requested_value,
        COALESCE(
            last_scheduled + make_interval(
                secs => selected_account.min_interval_seconds
            ),
            requested_value
        )
    );
    stagger_seconds := mod(
        abs(hashtextextended(
            p_slot_id::TEXT || p_account_id::TEXT,
            0
        )),
        LEAST(301, GREATEST(2, selected_account.min_interval_seconds / 4))
    )::INTEGER;
    scheduled_value := scheduled_value
        + make_interval(secs => stagger_seconds);
    WHILE EXISTS (
        SELECT 1 FROM calendar_slots other
        JOIN fleet_accounts other_account
          ON other_account.id = other.account_id
         AND other_account.workspace_id = other.workspace_id
        WHERE other.workspace_id = p_workspace_id
          AND other.project_id = p_project_id
          AND other.platform = selected_account.platform
          AND other.status = 'reserved'
          AND other_account.id <> p_account_id
          AND abs(extract(epoch FROM (
                other.scheduled_for - scheduled_value
          ))) < 30
    ) LOOP
        scheduled_value := scheduled_value + INTERVAL '60 seconds';
        guard_count := guard_count + 1;
        IF guard_count > 120 THEN
            RAISE EXCEPTION 'calendar cannot find a safe staggered slot';
        END IF;
    END LOOP;
    local_date_value := (
        scheduled_value AT TIME ZONE selected_account.timezone
    )::DATE;
    SELECT count(*) INTO day_count
    FROM calendar_slots slot
    WHERE slot.account_id = p_account_id
      AND slot.local_date = local_date_value
      AND slot.status IN ('reserved', 'consumed');
    IF day_count >= selected_account.publish_daily_cap THEN
        RAISE EXCEPTION 'account daily publication cap is reached';
    END IF;
    INSERT INTO calendar_slots (
        id, workspace_id, project_id, account_id, platform, slot_kind,
        requested_for, scheduled_for, local_date, timezone, status,
        constraints_snapshot, created_by_auth_user_id
    ) VALUES (
        p_slot_id, p_workspace_id, p_project_id, p_account_id,
        selected_account.platform,
        COALESCE(NULLIF(p_payload->>'slot_kind', ''), 'baseline'),
        requested_value, scheduled_value, local_date_value,
        selected_account.timezone, 'reserved',
        jsonb_build_object(
            'schema_version', 1,
            'publish_daily_cap', selected_account.publish_daily_cap,
            'min_interval_seconds', selected_account.min_interval_seconds,
            'stagger_seconds', stagger_seconds,
            'maturity', selected_connection.maturity,
            'capabilities', selected_connection.capabilities
        ),
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION create_publication_draft_v6(
    p_publication_id UUID,
    p_account_id UUID,
    p_account_edition_id UUID,
    p_calendar_slot_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_idempotency_key TEXT,
    p_payload JSONB
) RETURNS SETOF publication_jobs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_account fleet_accounts%ROWTYPE;
    selected_edition account_editions%ROWTYPE;
    selected_variant platform_variants%ROWTYPE;
    selected_revision creative_revisions%ROWTYPE;
    selected_slot calendar_slots%ROWTYPE;
    existing publication_jobs%ROWTYPE;
    inserted publication_jobs%ROWTYPE;
    action_value UUID;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'content_snapshot', 'null')
       ) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'policy_snapshot', '{}'::jsonb)
       ) <> 'object' THEN
        RAISE EXCEPTION 'publication draft payload is invalid';
    END IF;
    SELECT * INTO existing FROM publication_jobs
    WHERE id = p_publication_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.account_id <> p_account_id
           OR existing.idempotency_key <> p_idempotency_key THEN
            RAISE EXCEPTION 'publication draft idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    SELECT * INTO selected_account FROM fleet_accounts
    WHERE id = p_account_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id;
    IF NOT FOUND THEN RAISE EXCEPTION 'fleet account not found'; END IF;
    SELECT * INTO selected_edition FROM account_editions
    WHERE id = p_account_edition_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id;
    IF NOT FOUND THEN RAISE EXCEPTION 'account edition not found'; END IF;
    SELECT * INTO selected_variant FROM platform_variants
    WHERE id = selected_edition.platform_variant_id
      AND workspace_id = p_workspace_id;
    SELECT * INTO selected_revision FROM creative_revisions
    WHERE id = selected_edition.revision_id
      AND workspace_id = p_workspace_id;
    IF selected_revision.compliance_status <> 'passed' THEN
        RAISE EXCEPTION 'publication requires a compliant revision';
    END IF;
    IF selected_variant.platform <> selected_account.platform THEN
        RAISE EXCEPTION 'publication platform does not match account';
    END IF;
    IF selected_edition.reuse_policy <> selected_account.reuse_policy THEN
        RAISE EXCEPTION 'publication reuse policy does not match account';
    END IF;
    SELECT * INTO selected_slot FROM calendar_slots
    WHERE id = p_calendar_slot_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id
      AND account_id = p_account_id
      AND status = 'reserved';
    IF NOT FOUND THEN RAISE EXCEPTION 'reserved calendar slot not found'; END IF;
    action_value := NULLIF(p_payload->>'action_proposal_id', '')::UUID;
    IF action_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM action_proposals action
        WHERE action.id = action_value
          AND action.workspace_id = p_workspace_id
          AND action.project_id = p_project_id
          AND action.action_domain = 'publication'
          AND action.status IN ('approved', 'queued', 'running')
    ) THEN RAISE EXCEPTION 'publication action approval is invalid'; END IF;
    INSERT INTO publication_jobs (
        id, workspace_id, project_id, account_id, connection_id,
        calendar_slot_id, master_creative_id, revision_id,
        platform_variant_id, account_edition_id, action_proposal_id,
        policy_version_id, platform, state, content_snapshot,
        policy_snapshot, idempotency_key, remote_idempotency_key,
        scheduled_for, max_attempts, created_by_auth_user_id
    ) VALUES (
        p_publication_id, p_workspace_id, p_project_id, p_account_id,
        selected_account.connection_id, p_calendar_slot_id,
        selected_edition.master_creative_id, selected_edition.revision_id,
        selected_edition.platform_variant_id, p_account_edition_id,
        action_value, selected_revision.policy_version_id,
        selected_account.platform, 'draft', p_payload->'content_snapshot',
        COALESCE(p_payload->'policy_snapshot', '{}'::jsonb),
        p_idempotency_key, 'publication:' || p_publication_id::TEXT,
        selected_slot.scheduled_for,
        COALESCE((p_payload->>'max_attempts')::INTEGER, 8),
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION approve_publication_v6(
    p_publication_id UUID,
    p_generic_job_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER
) RETURNS SETOF publication_jobs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_publication publication_jobs%ROWTYPE;
    selected_account fleet_accounts%ROWTYPE;
    selected_connection platform_connections%ROWTYPE;
    updated publication_jobs%ROWTYPE;
    initial_job_status TEXT;
BEGIN
    PERFORM assert_publication_owner_v6(p_workspace_id, p_auth_user_id);
    SELECT * INTO selected_publication FROM publication_jobs
    WHERE id = p_publication_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'publication job not found'; END IF;
    IF selected_publication.generic_job_id IS NOT NULL THEN
        IF selected_publication.generic_job_id <> p_generic_job_id THEN
            RAISE EXCEPTION 'publication approval idempotency conflict';
        END IF;
        RETURN NEXT selected_publication;
        RETURN;
    END IF;
    IF selected_publication.version <> p_expected_version
       OR selected_publication.state <> 'draft' THEN
        RAISE EXCEPTION 'publication approval version conflict';
    END IF;
    IF EXISTS (
        SELECT 1 FROM orchestrator_control_state control
        WHERE control.workspace_id = p_workspace_id
          AND control.paused
    ) THEN RAISE EXCEPTION 'publication is blocked by emergency pause'; END IF;
    SELECT * INTO selected_account FROM fleet_accounts
    WHERE id = selected_publication.account_id
      AND workspace_id = p_workspace_id
    FOR UPDATE;
    IF selected_account.status NOT IN ('active', 'warming', 'limited') THEN
        RAISE EXCEPTION 'publication account is not active';
    END IF;
    SELECT * INTO selected_connection FROM platform_connections
    WHERE id = selected_publication.connection_id
      AND workspace_id = p_workspace_id;
    IF selected_connection.operational_status <> 'connected'
       OR selected_connection.maturity IN ('DEGRADED', 'DISABLED')
       OR selected_connection.token_status IN (
            'expired', 'refresh_failed'
       ) THEN
        RAISE EXCEPTION 'publication connection is not ready';
    END IF;
    IF COALESCE(
        (selected_connection.capabilities->>'idempotent_publish')::BOOLEAN,
        FALSE
    ) IS NOT TRUE THEN
        RAISE EXCEPTION 'canary adapter must support idempotent publish';
    END IF;
    initial_job_status := CASE
        WHEN selected_publication.scheduled_for <= NOW() THEN 'queued'
        ELSE 'scheduled'
    END;
    INSERT INTO jobs (
        id, workspace_id, project_id, job_type, handler_version, payload,
        status, priority, idempotency_key, concurrency_key, available_at,
        timeout_seconds, retry_base_seconds, max_attempts
    ) VALUES (
        p_generic_job_id, p_workspace_id, selected_publication.project_id,
        'publication.dispatch', 1,
        jsonb_build_object(
            'publication_job_id', p_publication_id,
            'account_id', selected_publication.account_id,
            'connection_id', selected_publication.connection_id,
            'remote_idempotency_key',
                selected_publication.remote_idempotency_key
        ),
        initial_job_status, 60,
        selected_publication.remote_idempotency_key,
        'publication-account:' || selected_publication.account_id::TEXT,
        selected_publication.scheduled_for, 900, 15,
        selected_publication.max_attempts
    );
    UPDATE publication_jobs
    SET generic_job_id = p_generic_job_id,
        state = CASE
            WHEN initial_job_status = 'queued' THEN 'queued'
            ELSE 'scheduled'
        END,
        approved_by_auth_user_id = p_auth_user_id,
        approved_at = NOW(),
        version = version + 1,
        updated_at = NOW()
    WHERE id = p_publication_id
    RETURNING * INTO updated;
    INSERT INTO audit_events (
        workspace_id, project_id, action_proposal_id, event_type,
        actor_type, actor_id, explanation, metadata
    ) VALUES (
        p_workspace_id, selected_publication.project_id,
        selected_publication.action_proposal_id,
        'publication.approved', 'user', p_auth_user_id::TEXT,
        'Publication approved and queued durably',
        jsonb_build_object(
            'publication_job_id', p_publication_id,
            'generic_job_id', p_generic_job_id,
            'scheduled_for', selected_publication.scheduled_for
        )
    );
    RETURN NEXT updated;
END
$function$;

CREATE OR REPLACE FUNCTION sync_publication_terminal_jobs_v6()
RETURNS INTEGER
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_publication publication_jobs%ROWTYPE;
    selected_account fleet_accounts%ROWTYPE;
    synced INTEGER := 0;
BEGIN
    FOR selected_publication IN
        SELECT publication.*
        FROM publication_jobs publication
        JOIN jobs job ON job.id = publication.generic_job_id
        WHERE job.status = 'dead_letter'
          AND publication.state NOT IN (
              'published', 'metrics_active', 'dead_letter', 'cancelled'
          )
        FOR UPDATE OF publication SKIP LOCKED
    LOOP
        UPDATE publication_jobs
        SET state = 'dead_letter',
            last_error_code = COALESCE(
                (
                    SELECT job.last_error_code FROM jobs job
                    WHERE job.id = selected_publication.generic_job_id
                ),
                'lease_exhausted'
            ),
            last_error_summary = COALESCE(
                (
                    SELECT job.last_error_summary FROM jobs job
                    WHERE job.id = selected_publication.generic_job_id
                ),
                'Publication lease or retry budget was exhausted'
            ),
            last_safe_to_retry = FALSE,
            version = version + 1,
            updated_at = NOW()
        WHERE id = selected_publication.id;
        SELECT * INTO selected_account FROM fleet_accounts
        WHERE id = selected_publication.account_id
        FOR UPDATE;
        UPDATE fleet_accounts
        SET consecutive_failures = consecutive_failures + 1,
            status = CASE
                WHEN consecutive_failures + 1 >= auto_pause_threshold
                    THEN 'paused'
                ELSE status
            END,
            last_error_code = 'publication_dead_letter',
            last_error_at = NOW(),
            version = version + 1,
            updated_at = NOW()
        WHERE id = selected_account.id;
        IF selected_account.consecutive_failures + 1
            >= selected_account.auto_pause_threshold THEN
            INSERT INTO alerts (
                id, workspace_id, project_id, severity, category,
                entity_type, entity_id, reason_code, message, details
            ) VALUES (
                gen_random_uuid(), selected_publication.workspace_id,
                selected_publication.project_id, 'critical',
                'publication', 'fleet_account', selected_account.id,
                'account_auto_paused',
                'Account auto-paused after repeated publication failures',
                jsonb_build_object(
                    'publication_job_id', selected_publication.id,
                    'failure_count',
                        selected_account.consecutive_failures + 1
                )
            );
        END IF;
        synced := synced + 1;
    END LOOP;
    RETURN synced;
END
$function$;

CREATE OR REPLACE FUNCTION claim_publication_job_v6(
    p_worker_id TEXT,
    p_lease_seconds INTEGER DEFAULT 60
) RETURNS SETOF jobs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_job jobs%ROWTYPE;
    selected_publication publication_jobs%ROWTYPE;
    new_lease_token UUID := gen_random_uuid();
BEGIN
    IF char_length(btrim(p_worker_id)) NOT BETWEEN 1 AND 200 THEN
        RAISE EXCEPTION 'worker id is invalid';
    END IF;
    IF p_lease_seconds NOT BETWEEN 5 AND 3600 THEN
        RAISE EXCEPTION 'lease duration is invalid';
    END IF;
    PERFORM reap_expired_jobs_v2(100);
    PERFORM sync_publication_terminal_jobs_v6();
    SELECT job.* INTO selected_job
    FROM jobs job
    JOIN publication_jobs publication
      ON publication.generic_job_id = job.id
     AND publication.workspace_id = job.workspace_id
    JOIN fleet_accounts account
      ON account.id = publication.account_id
     AND account.workspace_id = publication.workspace_id
    JOIN platform_connections connection
      ON connection.id = publication.connection_id
     AND connection.workspace_id = publication.workspace_id
    LEFT JOIN orchestrator_control_state control
      ON control.workspace_id = publication.workspace_id
    WHERE job.job_type = 'publication.dispatch'
      AND job.status IN ('scheduled', 'queued', 'retry_wait')
      AND job.available_at <= NOW()
      AND job.attempts_count < job.max_attempts
      AND publication.state IN (
          'scheduled', 'queued', 'retry_wait', 'processing'
      )
      AND account.status IN ('active', 'warming', 'limited', 'degraded')
      AND connection.operational_status = 'connected'
      AND connection.maturity NOT IN ('DEGRADED', 'DISABLED')
      AND connection.token_status NOT IN ('expired', 'refresh_failed')
      AND COALESCE(control.paused, FALSE) = FALSE
      AND (
          job.concurrency_key IS NULL
          OR NOT EXISTS (
              SELECT 1 FROM jobs running
              WHERE running.workspace_id = job.workspace_id
                AND running.concurrency_key = job.concurrency_key
                AND running.status = 'running'
          )
      )
    ORDER BY job.priority DESC, job.available_at, job.created_at, job.id
    LIMIT 1
    FOR UPDATE OF job SKIP LOCKED;
    IF NOT FOUND THEN RETURN; END IF;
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
    EXCEPTION WHEN unique_violation THEN
        RETURN;
    END;
    INSERT INTO job_attempts (
        id, workspace_id, job_id, attempt_no, worker_id, lease_token
    ) VALUES (
        gen_random_uuid(), selected_job.workspace_id, selected_job.id,
        selected_job.attempts_count, p_worker_id, new_lease_token
    );
    SELECT * INTO selected_publication FROM publication_jobs
    WHERE generic_job_id = selected_job.id
    FOR UPDATE;
    UPDATE publication_jobs
    SET state = CASE
            WHEN remote_request_id IS NULL THEN 'publishing'
            ELSE 'processing'
        END,
        attempt_count = selected_job.attempts_count,
        version = version + 1,
        updated_at = NOW()
    WHERE id = selected_publication.id;
    RETURN NEXT selected_job;
END
$function$;

CREATE OR REPLACE FUNCTION get_publication_delivery_v6(
    p_generic_job_id UUID
) RETURNS TABLE (delivery JSONB)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
BEGIN
    RETURN QUERY
    SELECT jsonb_build_object(
        'publication', to_jsonb(publication),
        'account', to_jsonb(account),
        'connection', to_jsonb(connection),
        'calendar_slot', to_jsonb(slot),
        'edition', to_jsonb(edition),
        'platform_variant', to_jsonb(variant),
        'revision', to_jsonb(revision)
    )
    FROM publication_jobs publication
    JOIN fleet_accounts account
      ON account.id = publication.account_id
     AND account.workspace_id = publication.workspace_id
    JOIN platform_connections connection
      ON connection.id = publication.connection_id
     AND connection.workspace_id = publication.workspace_id
    JOIN calendar_slots slot
      ON slot.id = publication.calendar_slot_id
     AND slot.workspace_id = publication.workspace_id
    JOIN account_editions edition
      ON edition.id = publication.account_edition_id
     AND edition.workspace_id = publication.workspace_id
    JOIN platform_variants variant
      ON variant.id = publication.platform_variant_id
     AND variant.workspace_id = publication.workspace_id
    JOIN creative_revisions revision
      ON revision.id = publication.revision_id
     AND revision.workspace_id = publication.workspace_id
    WHERE publication.generic_job_id = p_generic_job_id;
END
$function$;

CREATE OR REPLACE FUNCTION defer_publication_job_v6(
    p_attempt_id UUID,
    p_publication_id UUID,
    p_generic_job_id UUID,
    p_lease_token UUID,
    p_worker_id TEXT,
    p_stage TEXT,
    p_remote_request_id TEXT,
    p_response_snapshot JSONB,
    p_poll_seconds INTEGER
) RETURNS SETOF publication_jobs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_job jobs%ROWTYPE;
    selected_publication publication_jobs%ROWTYPE;
    selected_connection platform_connections%ROWTYPE;
    updated publication_jobs%ROWTYPE;
BEGIN
    IF p_stage NOT IN ('submit', 'poll')
       OR p_poll_seconds NOT BETWEEN 1 AND 3600
       OR jsonb_typeof(p_response_snapshot) <> 'object'
       OR char_length(btrim(p_remote_request_id)) NOT BETWEEN 1 AND 500 THEN
        RAISE EXCEPTION 'publication defer payload is invalid';
    END IF;
    SELECT * INTO selected_job FROM jobs
    WHERE id = p_generic_job_id
      AND status = 'running'
      AND lease_token = p_lease_token
      AND leased_until > NOW()
      AND run_deadline_at > NOW()
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'active publication lease not found'; END IF;
    SELECT * INTO selected_publication FROM publication_jobs
    WHERE id = p_publication_id
      AND generic_job_id = p_generic_job_id
      AND workspace_id = selected_job.workspace_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'publication job not found'; END IF;
    SELECT * INTO selected_connection FROM platform_connections
    WHERE id = selected_publication.connection_id
      AND workspace_id = selected_publication.workspace_id;
    IF selected_publication.remote_request_id IS NOT NULL
       AND selected_publication.remote_request_id <> p_remote_request_id THEN
        RAISE EXCEPTION 'publication remote request id conflict';
    END IF;
    INSERT INTO publication_attempts (
        id, workspace_id, project_id, publication_job_id, generic_job_id,
        attempt_no, stage, outcome, adapter_key, remote_request_id,
        response_snapshot, safe_to_retry, started_at, worker_id
    ) VALUES (
        p_attempt_id, selected_publication.workspace_id,
        selected_publication.project_id, p_publication_id,
        p_generic_job_id, selected_job.attempts_count, p_stage,
        CASE WHEN p_stage = 'submit' THEN 'requested' ELSE 'pending' END,
        selected_connection.adapter_key, p_remote_request_id,
        p_response_snapshot, TRUE,
        COALESCE(selected_job.heartbeat_at, NOW()), btrim(p_worker_id)
    );
    UPDATE job_attempts
    SET status = 'succeeded',
        heartbeat_at = NOW(),
        ended_at = NOW()
    WHERE job_id = p_generic_job_id
      AND lease_token = p_lease_token
      AND status = 'running';
    UPDATE jobs
    SET status = 'retry_wait',
        available_at = NOW() + make_interval(secs => p_poll_seconds),
        lease_owner = NULL,
        lease_token = NULL,
        leased_until = NULL,
        run_deadline_at = NULL,
        heartbeat_at = NULL,
        last_error_code = NULL,
        last_error_summary = NULL,
        updated_at = NOW()
    WHERE id = p_generic_job_id;
    UPDATE publication_jobs
    SET state = 'processing',
        remote_request_id = p_remote_request_id,
        submitted_at = COALESCE(submitted_at, NOW()),
        last_error_code = NULL,
        last_error_summary = NULL,
        last_safe_to_retry = TRUE,
        version = version + 1,
        updated_at = NOW()
    WHERE id = p_publication_id
    RETURNING * INTO updated;
    RETURN NEXT updated;
END
$function$;

CREATE OR REPLACE FUNCTION confirm_publication_v6(
    p_attempt_id UUID,
    p_platform_post_row_id UUID,
    p_publication_id UUID,
    p_generic_job_id UUID,
    p_lease_token UUID,
    p_worker_id TEXT,
    p_stage TEXT,
    p_platform_post_id TEXT,
    p_post_url TEXT,
    p_response_snapshot JSONB
) RETURNS SETOF publication_jobs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_job jobs%ROWTYPE;
    selected_publication publication_jobs%ROWTYPE;
    selected_connection platform_connections%ROWTYPE;
    updated publication_jobs%ROWTYPE;
BEGIN
    IF p_stage NOT IN ('submit', 'poll')
       OR jsonb_typeof(p_response_snapshot) <> 'object'
       OR char_length(btrim(p_platform_post_id)) NOT BETWEEN 1 AND 500 THEN
        RAISE EXCEPTION 'publication confirmation is invalid';
    END IF;
    SELECT * INTO selected_job FROM jobs
    WHERE id = p_generic_job_id
      AND status = 'running'
      AND lease_token = p_lease_token
      AND leased_until > NOW()
      AND run_deadline_at > NOW()
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'active publication lease not found'; END IF;
    SELECT * INTO selected_publication FROM publication_jobs
    WHERE id = p_publication_id
      AND generic_job_id = p_generic_job_id
      AND workspace_id = selected_job.workspace_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'publication job not found'; END IF;
    IF selected_publication.state IN ('published', 'metrics_active') THEN
        IF selected_publication.confirmed_platform_post_id
            <> p_platform_post_id THEN
            RAISE EXCEPTION 'publication post id conflict';
        END IF;
        RETURN NEXT selected_publication;
        RETURN;
    END IF;
    SELECT * INTO selected_connection FROM platform_connections
    WHERE id = selected_publication.connection_id
      AND workspace_id = selected_publication.workspace_id;
    INSERT INTO publication_attempts (
        id, workspace_id, project_id, publication_job_id, generic_job_id,
        attempt_no, stage, outcome, adapter_key, remote_request_id,
        platform_post_id, response_snapshot, safe_to_retry, started_at,
        worker_id
    ) VALUES (
        p_attempt_id, selected_publication.workspace_id,
        selected_publication.project_id, p_publication_id,
        p_generic_job_id, selected_job.attempts_count, p_stage,
        'confirmed', selected_connection.adapter_key,
        selected_publication.remote_request_id, btrim(p_platform_post_id),
        p_response_snapshot, FALSE,
        COALESCE(selected_job.heartbeat_at, NOW()), btrim(p_worker_id)
    );
    INSERT INTO platform_posts (
        id, workspace_id, project_id, publication_job_id, account_id,
        connection_id, platform, external_post_id, post_url, status,
        confirmation_snapshot, confirmed_at
    ) VALUES (
        p_platform_post_row_id, selected_publication.workspace_id,
        selected_publication.project_id, p_publication_id,
        selected_publication.account_id, selected_publication.connection_id,
        selected_publication.platform, btrim(p_platform_post_id),
        NULLIF(btrim(COALESCE(p_post_url, '')), ''), 'published',
        p_response_snapshot, NOW()
    );
    UPDATE publication_jobs
    SET state = 'published',
        confirmed_platform_post_id = btrim(p_platform_post_id),
        published_at = NOW(),
        last_error_code = NULL,
        last_error_summary = NULL,
        last_safe_to_retry = FALSE,
        version = version + 1,
        updated_at = NOW()
    WHERE id = p_publication_id
    RETURNING * INTO updated;
    UPDATE fleet_accounts
    SET consecutive_failures = 0,
        last_publication_at = NOW(),
        last_error_code = NULL,
        last_error_at = NULL,
        health_score = LEAST(100, health_score + 2),
        version = version + 1,
        updated_at = NOW()
    WHERE id = selected_publication.account_id;
    UPDATE calendar_slots
    SET status = 'consumed', updated_at = NOW()
    WHERE id = selected_publication.calendar_slot_id
      AND status = 'reserved';
    PERFORM complete_job_v2(
        p_generic_job_id,
        p_lease_token,
        jsonb_build_object(
            'publication_job_id', p_publication_id,
            'platform_post_id', p_platform_post_id,
            'confirmed', TRUE
        )
    );
    INSERT INTO account_health_events (
        id, workspace_id, project_id, account_id, event_type,
        previous_status, current_status, health_score, reason_code,
        reason_summary, details, observed_at, created_by_type, created_by_id
    )
    SELECT
        gen_random_uuid(), account.workspace_id, account.project_id,
        account.id, 'publication_success', account.status, account.status,
        account.health_score, 'publication_confirmed',
        'Platform confirmed a real post ID',
        jsonb_build_object(
            'publication_job_id', p_publication_id,
            'platform_post_id', p_platform_post_id
        ),
        NOW(), 'worker', btrim(p_worker_id)
    FROM fleet_accounts account
    WHERE account.id = selected_publication.account_id;
    RETURN NEXT updated;
END
$function$;

CREATE OR REPLACE FUNCTION fail_publication_v6(
    p_attempt_id UUID,
    p_publication_id UUID,
    p_generic_job_id UUID,
    p_lease_token UUID,
    p_worker_id TEXT,
    p_stage TEXT,
    p_error_code TEXT,
    p_error_summary TEXT,
    p_safe_to_retry BOOLEAN,
    p_response_snapshot JSONB
) RETURNS SETOF publication_jobs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_job jobs%ROWTYPE;
    selected_publication publication_jobs%ROWTYPE;
    selected_connection platform_connections%ROWTYPE;
    selected_account fleet_accounts%ROWTYPE;
    resulting_job jobs%ROWTYPE;
    updated publication_jobs%ROWTYPE;
    next_failures INTEGER;
    terminal BOOLEAN;
BEGIN
    IF p_stage NOT IN ('validate', 'submit', 'poll', 'refresh', 'cancel')
       OR p_error_code !~ '^[a-z][a-z0-9_.-]{1,99}$'
       OR char_length(btrim(p_error_summary)) NOT BETWEEN 1 AND 1000
       OR jsonb_typeof(p_response_snapshot) <> 'object'
       OR p_error_summary ~* (
            '(authorization|cookie|password|secret|token|api[_-]?key)'
            '[[:space:]]*[:=]'
       ) THEN
        RAISE EXCEPTION 'publication failure payload is invalid';
    END IF;
    SELECT * INTO selected_job FROM jobs
    WHERE id = p_generic_job_id
      AND status = 'running'
      AND lease_token = p_lease_token
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'active publication lease not found'; END IF;
    SELECT * INTO selected_publication FROM publication_jobs
    WHERE id = p_publication_id
      AND generic_job_id = p_generic_job_id
      AND workspace_id = selected_job.workspace_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'publication job not found'; END IF;
    SELECT * INTO selected_connection FROM platform_connections
    WHERE id = selected_publication.connection_id
      AND workspace_id = selected_publication.workspace_id;
    INSERT INTO publication_attempts (
        id, workspace_id, project_id, publication_job_id, generic_job_id,
        attempt_no, stage, outcome, adapter_key, remote_request_id,
        response_snapshot, error_code, error_summary, safe_to_retry,
        started_at, worker_id
    ) VALUES (
        p_attempt_id, selected_publication.workspace_id,
        selected_publication.project_id, p_publication_id,
        p_generic_job_id, selected_job.attempts_count, p_stage,
        CASE
            WHEN p_safe_to_retry THEN 'retryable_failure'
            ELSE 'terminal_failure'
        END,
        selected_connection.adapter_key,
        selected_publication.remote_request_id, p_response_snapshot,
        p_error_code, btrim(p_error_summary), p_safe_to_retry,
        COALESCE(selected_job.heartbeat_at, NOW()), btrim(p_worker_id)
    );
    IF NOT p_safe_to_retry THEN
        UPDATE jobs
        SET max_attempts = attempts_count
        WHERE id = p_generic_job_id;
    END IF;
    SELECT * INTO resulting_job
    FROM fail_job_v2(
        p_generic_job_id,
        p_lease_token,
        p_error_code,
        btrim(p_error_summary)
    );
    terminal := resulting_job.status = 'dead_letter';
    UPDATE publication_jobs
    SET state = CASE
            WHEN terminal THEN 'dead_letter'
            ELSE 'retry_wait'
        END,
        last_error_code = p_error_code,
        last_error_summary = btrim(p_error_summary),
        last_safe_to_retry = p_safe_to_retry,
        version = version + 1,
        updated_at = NOW()
    WHERE id = p_publication_id
    RETURNING * INTO updated;
    SELECT * INTO selected_account FROM fleet_accounts
    WHERE id = selected_publication.account_id
    FOR UPDATE;
    next_failures := selected_account.consecutive_failures + 1;
    UPDATE fleet_accounts
    SET consecutive_failures = next_failures,
        status = CASE
            WHEN next_failures >= auto_pause_threshold THEN 'paused'
            WHEN status IN ('active', 'warming', 'limited') THEN 'degraded'
            ELSE status
        END,
        health_score = GREATEST(0, health_score - 15),
        last_error_code = p_error_code,
        last_error_at = NOW(),
        version = version + 1,
        updated_at = NOW()
    WHERE id = selected_account.id;
    INSERT INTO account_health_events (
        id, workspace_id, project_id, account_id, event_type,
        previous_status, current_status, health_score, reason_code,
        reason_summary, details, observed_at, created_by_type, created_by_id
    ) VALUES (
        gen_random_uuid(), selected_account.workspace_id,
        selected_account.project_id, selected_account.id,
        'publication_failure', selected_account.status,
        CASE
            WHEN next_failures >= selected_account.auto_pause_threshold
                THEN 'paused'
            WHEN selected_account.status IN ('active', 'warming', 'limited')
                THEN 'degraded'
            ELSE selected_account.status
        END,
        GREATEST(0, selected_account.health_score - 15),
        p_error_code, btrim(p_error_summary),
        jsonb_build_object(
            'publication_job_id', p_publication_id,
            'attempt_no', selected_job.attempts_count,
            'safe_to_retry', p_safe_to_retry,
            'terminal', terminal
        ),
        NOW(), 'worker', btrim(p_worker_id)
    );
    IF next_failures >= selected_account.auto_pause_threshold THEN
        INSERT INTO alerts (
            id, workspace_id, project_id, severity, category, entity_type,
            entity_id, reason_code, message, details
        ) VALUES (
            gen_random_uuid(), selected_account.workspace_id,
            selected_account.project_id, 'critical', 'publication',
            'fleet_account', selected_account.id, 'account_auto_paused',
            'Account auto-paused after repeated publication failures',
            jsonb_build_object(
                'publication_job_id', p_publication_id,
                'failure_count', next_failures,
                'last_error_code', p_error_code
            )
        );
    END IF;
    RETURN NEXT updated;
END
$function$;

CREATE OR REPLACE FUNCTION retry_publication_v6(
    p_publication_id UUID,
    p_new_generic_job_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER,
    p_reason TEXT
) RETURNS SETOF publication_jobs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_publication publication_jobs%ROWTYPE;
    selected_account fleet_accounts%ROWTYPE;
    updated publication_jobs%ROWTYPE;
BEGIN
    PERFORM assert_publication_owner_v6(p_workspace_id, p_auth_user_id);
    IF char_length(btrim(p_reason)) NOT BETWEEN 10 AND 1000 THEN
        RAISE EXCEPTION 'publication retry reason is invalid';
    END IF;
    SELECT * INTO selected_publication FROM publication_jobs
    WHERE id = p_publication_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'publication job not found'; END IF;
    IF selected_publication.version <> p_expected_version
       OR selected_publication.state NOT IN ('failed', 'dead_letter', 'paused') THEN
        RAISE EXCEPTION 'publication cannot be retried from current state';
    END IF;
    IF selected_publication.manual_retry_count >= 100 THEN
        RAISE EXCEPTION 'publication manual retry limit is reached';
    END IF;
    SELECT * INTO selected_account FROM fleet_accounts
    WHERE id = selected_publication.account_id
      AND workspace_id = p_workspace_id;
    IF selected_account.status NOT IN (
        'active', 'warming', 'limited', 'degraded'
    ) THEN RAISE EXCEPTION 'publication account requires recovery first'; END IF;
    INSERT INTO jobs (
        id, workspace_id, project_id, job_type, handler_version, payload,
        status, priority, idempotency_key, concurrency_key, available_at,
        timeout_seconds, retry_base_seconds, max_attempts
    ) VALUES (
        p_new_generic_job_id, p_workspace_id,
        selected_publication.project_id, 'publication.dispatch', 1,
        jsonb_build_object(
            'publication_job_id', p_publication_id,
            'account_id', selected_publication.account_id,
            'connection_id', selected_publication.connection_id,
            'remote_idempotency_key',
                selected_publication.remote_idempotency_key,
            'manual_retry',
                selected_publication.manual_retry_count + 1
        ),
        'queued', 70,
        selected_publication.remote_idempotency_key
            || ':retry:' || (selected_publication.manual_retry_count + 1)::TEXT,
        'publication-account:' || selected_publication.account_id::TEXT,
        NOW(), 900, 15, selected_publication.max_attempts
    );
    UPDATE publication_jobs
    SET generic_job_id = p_new_generic_job_id,
        state = CASE
            WHEN remote_request_id IS NULL THEN 'queued'
            ELSE 'processing'
        END,
        attempt_count = 0,
        last_error_code = NULL,
        last_error_summary = NULL,
        last_safe_to_retry = NULL,
        manual_retry_count = manual_retry_count + 1,
        version = version + 1,
        updated_at = NOW()
    WHERE id = p_publication_id
    RETURNING * INTO updated;
    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        p_workspace_id, selected_publication.project_id,
        'publication.manual_retry', 'user', p_auth_user_id::TEXT,
        btrim(p_reason),
        jsonb_build_object(
            'publication_job_id', p_publication_id,
            'new_generic_job_id', p_new_generic_job_id,
            'remote_request_id_present',
                selected_publication.remote_request_id IS NOT NULL
        )
    );
    RETURN NEXT updated;
END
$function$;

CREATE OR REPLACE FUNCTION cancel_publication_v6(
    p_publication_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER,
    p_reason TEXT
) RETURNS SETOF publication_jobs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_publication publication_jobs%ROWTYPE;
    updated publication_jobs%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF char_length(btrim(p_reason)) NOT BETWEEN 5 AND 1000 THEN
        RAISE EXCEPTION 'publication cancellation reason is invalid';
    END IF;
    SELECT * INTO selected_publication FROM publication_jobs
    WHERE id = p_publication_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'publication job not found'; END IF;
    IF selected_publication.version <> p_expected_version
       OR selected_publication.state NOT IN (
            'draft', 'approved_by_policy', 'scheduled', 'queued',
            'retry_wait', 'paused'
       ) THEN
        RAISE EXCEPTION 'publication cannot be cancelled from current state';
    END IF;
    IF selected_publication.generic_job_id IS NOT NULL THEN
        UPDATE jobs
        SET status = 'cancelled',
            cancelled_at = NOW(),
            lease_owner = NULL,
            lease_token = NULL,
            leased_until = NULL,
            run_deadline_at = NULL,
            heartbeat_at = NULL,
            updated_at = NOW()
        WHERE id = selected_publication.generic_job_id
          AND status IN ('scheduled', 'queued', 'retry_wait');
    END IF;
    UPDATE calendar_slots
    SET status = 'released', updated_at = NOW()
    WHERE id = selected_publication.calendar_slot_id
      AND status = 'reserved';
    UPDATE publication_jobs
    SET state = 'cancelled',
        cancelled_at = NOW(),
        last_error_code = 'cancelled_by_user',
        last_error_summary = btrim(p_reason),
        last_safe_to_retry = FALSE,
        version = version + 1,
        updated_at = NOW()
    WHERE id = p_publication_id
    RETURNING * INTO updated;
    RETURN NEXT updated;
END
$function$;

CREATE OR REPLACE FUNCTION record_post_metrics_v6(
    p_snapshot_id UUID,
    p_platform_post_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_created_by_id TEXT,
    p_payload JSONB
) RETURNS SETOF post_metric_snapshots
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_post platform_posts%ROWTYPE;
    existing post_metric_snapshots%ROWTYPE;
    inserted post_metric_snapshots%ROWTYPE;
BEGIN
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'metrics', 'null')) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'response_snapshot', '{}'::jsonb)
       ) <> 'object'
       OR char_length(btrim(p_created_by_id)) NOT BETWEEN 1 AND 200 THEN
        RAISE EXCEPTION 'post metrics payload is invalid';
    END IF;
    SELECT * INTO selected_post FROM platform_posts
    WHERE id = p_platform_post_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id;
    IF NOT FOUND THEN RAISE EXCEPTION 'platform post not found'; END IF;
    SELECT * INTO existing FROM post_metric_snapshots
    WHERE id = p_snapshot_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.platform_post_id <> p_platform_post_id THEN
            RAISE EXCEPTION 'post metrics idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    INSERT INTO post_metric_snapshots (
        id, workspace_id, project_id, platform_post_id, captured_at,
        metrics, response_snapshot, created_by_type, created_by_id
    ) VALUES (
        p_snapshot_id, p_workspace_id, p_project_id, p_platform_post_id,
        COALESCE(
            NULLIF(p_payload->>'captured_at', '')::TIMESTAMPTZ,
            NOW()
        ),
        p_payload->'metrics',
        COALESCE(p_payload->'response_snapshot', '{}'::jsonb),
        'worker', btrim(p_created_by_id)
    ) RETURNING * INTO inserted;
    UPDATE publication_jobs
    SET state = 'metrics_active',
        metrics_active_at = COALESCE(metrics_active_at, NOW()),
        version = version + 1,
        updated_at = NOW()
    WHERE id = selected_post.publication_job_id
      AND state IN ('published', 'metrics_active');
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION get_publication_job_v6(
    p_publication_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID
) RETURNS TABLE (publication JSONB)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
BEGIN
    PERFORM assert_workspace_read_access_v4(
        p_workspace_id,
        p_auth_user_id
    );
    RETURN QUERY
    SELECT jsonb_build_object(
        'job', to_jsonb(job),
        'account', to_jsonb(account),
        'connection', to_jsonb(connection)
            - 'credential_reference',
        'calendar_slot', to_jsonb(slot),
        'attempts', COALESCE((
            SELECT jsonb_agg(
                to_jsonb(attempt) ORDER BY attempt.attempt_no
            )
            FROM publication_attempts attempt
            WHERE attempt.publication_job_id = job.id
              AND attempt.workspace_id = p_workspace_id
        ), '[]'::jsonb),
        'platform_post', (
            SELECT to_jsonb(post)
            FROM platform_posts post
            WHERE post.publication_job_id = job.id
              AND post.workspace_id = p_workspace_id
        )
    )
    FROM publication_jobs job
    JOIN fleet_accounts account
      ON account.id = job.account_id
     AND account.workspace_id = job.workspace_id
    JOIN platform_connections connection
      ON connection.id = job.connection_id
     AND connection.workspace_id = job.workspace_id
    JOIN calendar_slots slot
      ON slot.id = job.calendar_slot_id
     AND slot.workspace_id = job.workspace_id
    WHERE job.id = p_publication_id
      AND job.workspace_id = p_workspace_id
      AND job.project_id = p_project_id;
END
$function$;

DO $rls$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'platform_connections', 'fleet_accounts', 'account_health_events',
        'calendar_slots', 'publication_jobs', 'publication_attempts',
        'platform_posts', 'post_metric_snapshots', 'alerts'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
        EXECUTE format(
            'DROP POLICY IF EXISTS %I ON %I',
            table_name || '_member_read_v6',
            table_name
        );
        EXECUTE format(
            'CREATE POLICY %I ON %I FOR SELECT TO authenticated '
            'USING (is_active_workspace_member(workspace_id))',
            table_name || '_member_read_v6',
            table_name
        );
    END LOOP;
END
$rls$;

REVOKE ALL ON TABLE platform_connections, fleet_accounts,
    account_health_events, calendar_slots, publication_jobs,
    publication_attempts, platform_posts, post_metric_snapshots, alerts
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION prevent_publication_history_mutation_v6() FROM PUBLIC;
REVOKE ALL ON FUNCTION assert_publication_owner_v6(UUID, UUID) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_platform_connection_v6(
    UUID, UUID, UUID, UUID, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION update_platform_connection_v6(
    UUID, UUID, UUID, UUID, INTEGER, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_fleet_account_v6(
    UUID, UUID, UUID, UUID, UUID, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_account_health_v6(
    UUID, UUID, UUID, UUID, UUID, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION reserve_calendar_slot_v6(
    UUID, UUID, UUID, UUID, UUID, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_publication_draft_v6(
    UUID, UUID, UUID, UUID, UUID, UUID, UUID, TEXT, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION approve_publication_v6(
    UUID, UUID, UUID, UUID, UUID, INTEGER
) FROM PUBLIC;
REVOKE ALL ON FUNCTION sync_publication_terminal_jobs_v6() FROM PUBLIC;
REVOKE ALL ON FUNCTION claim_publication_job_v6(TEXT, INTEGER) FROM PUBLIC;
REVOKE ALL ON FUNCTION get_publication_delivery_v6(UUID) FROM PUBLIC;
REVOKE ALL ON FUNCTION defer_publication_job_v6(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, INTEGER
) FROM PUBLIC;
REVOKE ALL ON FUNCTION confirm_publication_v6(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION fail_publication_v6(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, BOOLEAN, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION retry_publication_v6(
    UUID, UUID, UUID, UUID, UUID, INTEGER, TEXT
) FROM PUBLIC;
REVOKE ALL ON FUNCTION cancel_publication_v6(
    UUID, UUID, UUID, UUID, INTEGER, TEXT
) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_post_metrics_v6(
    UUID, UUID, UUID, UUID, TEXT, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION get_publication_job_v6(
    UUID, UUID, UUID, UUID
) FROM PUBLIC;

DO $grants$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT SELECT ON platform_connections, fleet_accounts,
            account_health_events, calendar_slots, publication_jobs,
            publication_attempts, platform_posts, post_metric_snapshots,
            alerts TO authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION assert_publication_owner_v6(UUID, UUID)
            TO service_role;
        GRANT EXECUTE ON FUNCTION create_platform_connection_v6(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION update_platform_connection_v6(
            UUID, UUID, UUID, UUID, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_fleet_account_v6(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_account_health_v6(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION reserve_calendar_slot_v6(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_publication_draft_v6(
            UUID, UUID, UUID, UUID, UUID, UUID, UUID, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION approve_publication_v6(
            UUID, UUID, UUID, UUID, UUID, INTEGER
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION sync_publication_terminal_jobs_v6()
            TO service_role;
        GRANT EXECUTE ON FUNCTION claim_publication_job_v6(TEXT, INTEGER)
            TO service_role;
        GRANT EXECUTE ON FUNCTION get_publication_delivery_v6(UUID)
            TO service_role;
        GRANT EXECUTE ON FUNCTION defer_publication_job_v6(
            UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, INTEGER
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION confirm_publication_v6(
            UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION fail_publication_v6(
            UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, BOOLEAN, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION retry_publication_v6(
            UUID, UUID, UUID, UUID, UUID, INTEGER, TEXT
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION cancel_publication_v6(
            UUID, UUID, UUID, UUID, INTEGER, TEXT
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_post_metrics_v6(
            UUID, UUID, UUID, UUID, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION get_publication_job_v6(UUID, UUID, UUID, UUID)
            TO service_role;
        GRANT ALL ON platform_connections, fleet_accounts,
            account_health_events, calendar_slots, publication_jobs,
            publication_attempts, platform_posts, post_metric_snapshots,
            alerts TO service_role;
        GRANT EXECUTE ON FUNCTION create_platform_connection_v6(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION update_platform_connection_v6(
            UUID, UUID, UUID, UUID, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_fleet_account_v6(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_account_health_v6(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION reserve_calendar_slot_v6(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_publication_draft_v6(
            UUID, UUID, UUID, UUID, UUID, UUID, UUID, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION approve_publication_v6(
            UUID, UUID, UUID, UUID, UUID, INTEGER
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION claim_publication_job_v6(
            TEXT, INTEGER
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION get_publication_delivery_v6(UUID)
            TO service_role;
        GRANT EXECUTE ON FUNCTION defer_publication_job_v6(
            UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, INTEGER
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION confirm_publication_v6(
            UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION fail_publication_v6(
            UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, BOOLEAN, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION retry_publication_v6(
            UUID, UUID, UUID, UUID, UUID, INTEGER, TEXT
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION cancel_publication_v6(
            UUID, UUID, UUID, UUID, INTEGER, TEXT
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_post_metrics_v6(
            UUID, UUID, UUID, UUID, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION get_publication_job_v6(
            UUID, UUID, UUID, UUID
        ) TO service_role;
    END IF;
END
$grants$;

COMMIT;
