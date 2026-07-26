-- Phase 8: one context-safe Telegram bot, canonical reports and Dashboard V3.
-- Additive only. Legacy Telegram senders and the legacy dashboard remain intact.
BEGIN;

ALTER TABLE alerts
    ADD COLUMN IF NOT EXISTS dedupe_key VARCHAR(200),
    ADD COLUMN IF NOT EXISTS cause VARCHAR(2000),
    ADD COLUMN IF NOT EXISTS recommended_action VARCHAR(2000),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1;

CREATE UNIQUE INDEX IF NOT EXISTS idx_alerts_open_dedupe_v8
    ON alerts (workspace_id, dedupe_key)
    WHERE dedupe_key IS NOT NULL
      AND status IN ('open', 'acknowledged');

CREATE TABLE IF NOT EXISTS telegram_contexts (
    telegram_user_id BIGINT PRIMARY KEY,
    auth_user_id UUID NOT NULL,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    thread_id UUID NOT NULL,
    context_version INTEGER NOT NULL DEFAULT 1,
    switched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (thread_id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (thread_id, workspace_id)
        REFERENCES conversation_threads(id, workspace_id) ON DELETE RESTRICT,
    CHECK (telegram_user_id > 0),
    CHECK (context_version > 0)
);

CREATE TABLE IF NOT EXISTS telegram_interactions (
    id UUID PRIMARY KEY,
    update_id BIGINT NOT NULL UNIQUE,
    telegram_user_id BIGINT NOT NULL,
    telegram_chat_id BIGINT NOT NULL,
    telegram_message_id BIGINT NOT NULL,
    auth_user_id UUID NOT NULL,
    workspace_id UUID,
    project_id UUID,
    thread_id UUID,
    context_version INTEGER,
    command VARCHAR(80),
    content_hash CHAR(64) NOT NULL,
    outcome VARCHAR(20) NOT NULL,
    target VARCHAR(500),
    reason VARCHAR(1000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (thread_id, workspace_id)
        REFERENCES conversation_threads(id, workspace_id) ON DELETE RESTRICT,
    CHECK (update_id >= 0),
    CHECK (telegram_user_id > 0),
    CHECK (telegram_chat_id <> 0),
    CHECK (telegram_message_id >= 0),
    CHECK (context_version IS NULL OR context_version > 0),
    CHECK (
        command IS NULL
        OR command ~ '^[a-z][a-z0-9_.-]{1,79}$'
    ),
    CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    CHECK (outcome IN ('accepted', 'rejected', 'duplicate')),
    CHECK (
        target IS NULL
        OR char_length(btrim(target)) BETWEEN 1 AND 500
    ),
    CHECK (
        reason IS NULL
        OR char_length(btrim(reason)) BETWEEN 1 AND 1000
    )
);

CREATE INDEX IF NOT EXISTS idx_telegram_interactions_context_v8
    ON telegram_interactions (
        telegram_user_id, workspace_id, project_id, created_at DESC
    );

CREATE TABLE IF NOT EXISTS telegram_confirmations (
    id UUID PRIMARY KEY,
    telegram_user_id BIGINT NOT NULL,
    auth_user_id UUID NOT NULL,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    action_proposal_id UUID NOT NULL,
    token_hash CHAR(64) NOT NULL UNIQUE,
    context_version INTEGER NOT NULL,
    target_summary VARCHAR(1000) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    confirmed_at TIMESTAMPTZ,
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (action_proposal_id, workspace_id)
        REFERENCES action_proposals(id, workspace_id) ON DELETE RESTRICT,
    CHECK (telegram_user_id > 0),
    CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    CHECK (context_version > 0),
    CHECK (char_length(btrim(target_summary)) BETWEEN 1 AND 1000),
    CHECK (status IN ('pending', 'confirmed', 'expired', 'cancelled')),
    CHECK (expires_at > created_at),
    CHECK (
        (status = 'confirmed' AND confirmed_at IS NOT NULL)
        OR (status <> 'confirmed' AND confirmed_at IS NULL)
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_telegram_confirmation_pending_v8
    ON telegram_confirmations (telegram_user_id, action_proposal_id)
    WHERE status = 'pending';

CREATE TABLE IF NOT EXISTS reports (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    report_type VARCHAR(20) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'queued',
    period_start TIMESTAMPTZ NOT NULL,
    period_end TIMESTAMPTZ NOT NULL,
    timezone VARCHAR(100) NOT NULL DEFAULT 'UTC',
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    coverage NUMERIC(7,6),
    missing_events JSONB NOT NULL DEFAULT '[]'::jsonb,
    attribution_unknown INTEGER NOT NULL DEFAULT 0,
    pending_conversions INTEGER NOT NULL DEFAULT 0,
    sample_size INTEGER NOT NULL DEFAULT 0,
    confidence VARCHAR(20),
    requested_channel VARCHAR(20) NOT NULL,
    requested_by_auth_user_id UUID NOT NULL,
    generic_job_id UUID NOT NULL,
    idempotency_key VARCHAR(200) NOT NULL,
    error_summary VARCHAR(2000),
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    generated_at TIMESTAMPTZ,
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, idempotency_key),
    UNIQUE (generic_job_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (generic_job_id, workspace_id)
        REFERENCES jobs(id, workspace_id) ON DELETE RESTRICT,
    CHECK (report_type IN ('daily', 'weekly', 'on_demand')),
    CHECK (status IN (
        'queued', 'generating', 'generated', 'retrying', 'failed', 'cancelled'
    )),
    CHECK (period_end > period_start),
    CHECK (char_length(btrim(timezone)) BETWEEN 1 AND 100),
    CHECK (jsonb_typeof(payload) = 'object'),
    CHECK (
        coverage IS NULL
        OR coverage BETWEEN 0 AND 1
    ),
    CHECK (jsonb_typeof(missing_events) = 'array'),
    CHECK (
        attribution_unknown >= 0
        AND pending_conversions >= 0
        AND sample_size >= 0
    ),
    CHECK (confidence IS NULL OR confidence IN ('low', 'medium', 'high')),
    CHECK (requested_channel IN ('dashboard', 'telegram')),
    CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    ),
    CHECK (version > 0)
);

CREATE INDEX IF NOT EXISTS idx_reports_workspace_period_v8
    ON reports (workspace_id, project_id, created_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS report_deliveries (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    report_id UUID NOT NULL,
    channel VARCHAR(20) NOT NULL,
    telegram_user_id BIGINT,
    telegram_chat_id BIGINT,
    recipient_hash CHAR(64) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'queued',
    attempts_count INTEGER NOT NULL DEFAULT 0,
    provider_message_id VARCHAR(300),
    last_error_summary VARCHAR(1000),
    available_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sent_at TIMESTAMPTZ,
    UNIQUE (report_id, channel, recipient_hash),
    FOREIGN KEY (report_id, workspace_id)
        REFERENCES reports(id, workspace_id) ON DELETE CASCADE,
    CHECK (channel IN ('telegram')),
    CHECK (
        channel <> 'telegram'
        OR (
            telegram_user_id > 0
            AND telegram_chat_id <> 0
        )
    ),
    CHECK (recipient_hash ~ '^[0-9a-f]{64}$'),
    CHECK (status IN ('queued', 'sending', 'sent', 'failed')),
    CHECK (attempts_count BETWEEN 0 AND 100),
    CHECK (
        (status = 'sent'
            AND provider_message_id IS NOT NULL
            AND sent_at IS NOT NULL)
        OR status <> 'sent'
    )
);

CREATE INDEX IF NOT EXISTS idx_report_deliveries_pending_v8
    ON report_deliveries (status, available_at, created_at, id)
    WHERE status IN ('queued', 'failed');

CREATE TABLE IF NOT EXISTS integration_health (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    integration_key VARCHAR(80) NOT NULL,
    status VARCHAR(20) NOT NULL,
    cause VARCHAR(1000) NOT NULL,
    recommended_action VARCHAR(1000) NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    observed_at TIMESTAMPTZ NOT NULL,
    observed_by VARCHAR(200) NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (integration_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (status IN ('healthy', 'degraded', 'auth_failed', 'unavailable')),
    CHECK (char_length(btrim(cause)) BETWEEN 1 AND 1000),
    CHECK (char_length(btrim(recommended_action)) BETWEEN 1 AND 1000),
    CHECK (jsonb_typeof(details) = 'object'),
    CHECK (char_length(btrim(observed_by)) BETWEEN 1 AND 200),
    CHECK (version > 0)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_integration_health_scope_v8
    ON integration_health (
        workspace_id,
        COALESCE(project_id, '00000000-0000-0000-0000-000000000000'::UUID),
        integration_key
    );

CREATE OR REPLACE FUNCTION prevent_phase8_interaction_mutation()
RETURNS TRIGGER LANGUAGE plpgsql AS $function$
BEGIN
    RAISE EXCEPTION 'telegram_interactions is append-only';
END
$function$;

DROP TRIGGER IF EXISTS telegram_interactions_append_only_v8
    ON telegram_interactions;
CREATE TRIGGER telegram_interactions_append_only_v8
    BEFORE UPDATE OR DELETE ON telegram_interactions
    FOR EACH ROW EXECUTE FUNCTION prevent_phase8_interaction_mutation();

CREATE OR REPLACE FUNCTION resolve_telegram_identity_v8(
    p_telegram_user_id BIGINT
) RETURNS UUID
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE resolved UUID;
BEGIN
    IF p_telegram_user_id <= 0 THEN
        RAISE EXCEPTION 'telegram user id is invalid';
    END IF;
    SELECT binding.auth_user_id INTO resolved
    FROM telegram_identity_bindings binding
    WHERE binding.telegram_user_id = p_telegram_user_id
      AND binding.status = 'active';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'telegram identity is not bound';
    END IF;
    RETURN resolved;
END
$function$;

CREATE OR REPLACE FUNCTION get_telegram_context_v8(
    p_telegram_user_id BIGINT
) RETURNS TABLE (context JSONB)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE resolved UUID;
BEGIN
    resolved := resolve_telegram_identity_v8(p_telegram_user_id);
    RETURN QUERY
    SELECT jsonb_build_object(
        'telegram_user_id', p_telegram_user_id,
        'auth_user_id', resolved,
        'workspace_id', selected.workspace_id,
        'workspace_name', workspace.name,
        'project_id', selected.project_id,
        'project_name', project.name,
        'thread_id', selected.thread_id,
        'context_version', selected.context_version,
        'switched_at', selected.switched_at
    )
    FROM (SELECT 1) singleton
    LEFT JOIN telegram_contexts selected
      ON selected.telegram_user_id = p_telegram_user_id
     AND selected.auth_user_id = resolved
     AND EXISTS (
        SELECT 1 FROM workspace_members member
        WHERE member.workspace_id = selected.workspace_id
          AND member.auth_user_id = resolved
          AND member.status = 'active'
     )
    LEFT JOIN workspaces workspace ON workspace.id = selected.workspace_id
    LEFT JOIN projects project
      ON project.id = selected.project_id
     AND project.workspace_id = selected.workspace_id;
END
$function$;

CREATE OR REPLACE FUNCTION list_telegram_projects_v8(
    p_telegram_user_id BIGINT
) RETURNS TABLE (project JSONB)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE resolved UUID;
BEGIN
    resolved := resolve_telegram_identity_v8(p_telegram_user_id);
    RETURN QUERY
    SELECT jsonb_build_object(
        'workspace_id', workspace.id,
        'workspace_name', workspace.name,
        'project_id', candidate.id,
        'project_name', candidate.name,
        'project_slug', candidate.slug,
        'status', candidate.status
    )
    FROM workspace_members member
    JOIN workspaces workspace ON workspace.id = member.workspace_id
    JOIN projects candidate ON candidate.workspace_id = member.workspace_id
    WHERE member.auth_user_id = resolved
      AND member.status = 'active'
      AND workspace.status = 'active'
      AND candidate.status <> 'archived'
    ORDER BY workspace.name, candidate.name, candidate.id;
END
$function$;

CREATE OR REPLACE FUNCTION switch_telegram_context_v8(
    p_interaction_id UUID,
    p_thread_id UUID,
    p_telegram_user_id BIGINT,
    p_telegram_chat_id BIGINT,
    p_telegram_message_id BIGINT,
    p_update_id BIGINT,
    p_workspace_id UUID,
    p_project_id UUID,
    p_content_hash TEXT
) RETURNS TABLE (context JSONB)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    resolved UUID;
    selected_project projects%ROWTYPE;
    selected_thread conversation_threads%ROWTYPE;
    selected_context telegram_contexts%ROWTYPE;
BEGIN
    resolved := resolve_telegram_identity_v8(p_telegram_user_id);
    IF EXISTS (
        SELECT 1 FROM telegram_interactions
        WHERE update_id = p_update_id
          AND telegram_user_id = p_telegram_user_id
    ) THEN
        RETURN QUERY SELECT * FROM get_telegram_context_v8(
            p_telegram_user_id
        );
        RETURN;
    END IF;
    PERFORM assert_workspace_write_access_v2(p_workspace_id, resolved);
    IF p_project_id IS NOT NULL THEN
        SELECT * INTO selected_project FROM projects
        WHERE id = p_project_id
          AND workspace_id = p_workspace_id
          AND status <> 'archived';
        IF NOT FOUND THEN
            RAISE EXCEPTION 'telegram project context is invalid';
        END IF;
    END IF;
    SELECT * INTO selected_thread FROM conversation_threads
    WHERE id = p_thread_id AND workspace_id = p_workspace_id;
    IF FOUND THEN
        IF (
            p_project_id IS NULL
            AND (
                selected_thread.kind <> 'strategy_lab'
                OR selected_thread.project_id IS NOT NULL
            )
        ) OR (
            p_project_id IS NOT NULL
            AND (
                selected_thread.kind <> 'project'
                OR selected_thread.project_id <> p_project_id
            )
        ) THEN
            RAISE EXCEPTION 'telegram thread scope does not match context';
        END IF;
    ELSE
        INSERT INTO conversation_threads (
            id, workspace_id, project_id, kind, title,
            created_by_auth_user_id
        ) VALUES (
            p_thread_id,
            p_workspace_id,
            p_project_id,
            CASE
                WHEN p_project_id IS NULL THEN 'strategy_lab'
                ELSE 'project'
            END,
            CASE
                WHEN p_project_id IS NULL THEN 'Telegram · Idea Lab'
                ELSE 'Telegram · ' || selected_project.name
            END,
            resolved
        );
    END IF;
    INSERT INTO telegram_contexts (
        telegram_user_id, auth_user_id, workspace_id, project_id,
        thread_id
    ) VALUES (
        p_telegram_user_id, resolved, p_workspace_id, p_project_id,
        p_thread_id
    ) ON CONFLICT (telegram_user_id) DO UPDATE SET
        auth_user_id = EXCLUDED.auth_user_id,
        workspace_id = EXCLUDED.workspace_id,
        project_id = EXCLUDED.project_id,
        thread_id = EXCLUDED.thread_id,
        context_version = telegram_contexts.context_version + 1,
        switched_at = NOW(),
        updated_at = NOW()
    RETURNING * INTO selected_context;
    INSERT INTO telegram_interactions (
        id, update_id, telegram_user_id, telegram_chat_id,
        telegram_message_id, auth_user_id, workspace_id, project_id,
        thread_id, context_version, command, content_hash, outcome,
        target, reason
    ) VALUES (
        p_interaction_id, p_update_id, p_telegram_user_id,
        p_telegram_chat_id, p_telegram_message_id, resolved,
        selected_context.workspace_id, selected_context.project_id,
        selected_context.thread_id, selected_context.context_version,
        'context.switch', lower(p_content_hash), 'accepted',
        'workspace=' || selected_context.workspace_id::TEXT
            || ';project=' || COALESCE(
                selected_context.project_id::TEXT,
                'strategy_lab'
            ),
        'Explicit Telegram context switch'
    );
    RETURN QUERY SELECT * FROM get_telegram_context_v8(
        p_telegram_user_id
    );
END
$function$;

CREATE OR REPLACE FUNCTION record_telegram_interaction_v8(
    p_interaction_id UUID,
    p_telegram_user_id BIGINT,
    p_telegram_chat_id BIGINT,
    p_telegram_message_id BIGINT,
    p_update_id BIGINT,
    p_command TEXT,
    p_content_hash TEXT,
    p_outcome TEXT,
    p_target TEXT,
    p_reason TEXT
) RETURNS TABLE (interaction JSONB)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    resolved UUID;
    selected_context telegram_contexts%ROWTYPE;
    selected_interaction telegram_interactions%ROWTYPE;
BEGIN
    resolved := resolve_telegram_identity_v8(p_telegram_user_id);
    SELECT * INTO selected_interaction FROM telegram_interactions
    WHERE update_id = p_update_id;
    IF FOUND THEN
        IF selected_interaction.telegram_user_id <> p_telegram_user_id THEN
            RAISE EXCEPTION 'telegram update idempotency conflict';
        END IF;
        RETURN QUERY SELECT jsonb_build_object(
            'id', selected_interaction.id,
            'duplicate', TRUE,
            'workspace_id', selected_interaction.workspace_id,
            'project_id', selected_interaction.project_id,
            'thread_id', selected_interaction.thread_id,
            'context_version', selected_interaction.context_version,
            'outcome', selected_interaction.outcome
        );
        RETURN;
    END IF;
    SELECT * INTO selected_context FROM telegram_contexts
    WHERE telegram_user_id = p_telegram_user_id
      AND auth_user_id = resolved
    FOR UPDATE;
    IF FOUND AND NOT EXISTS (
        SELECT 1 FROM workspace_members member
        WHERE member.workspace_id = selected_context.workspace_id
          AND member.auth_user_id = resolved
          AND member.status = 'active'
    ) THEN
        RAISE EXCEPTION 'telegram workspace access is no longer active';
    END IF;
    INSERT INTO telegram_interactions (
        id, update_id, telegram_user_id, telegram_chat_id,
        telegram_message_id, auth_user_id, workspace_id, project_id,
        thread_id, context_version, command, content_hash, outcome,
        target, reason
    ) VALUES (
        p_interaction_id, p_update_id, p_telegram_user_id,
        p_telegram_chat_id, p_telegram_message_id, resolved,
        selected_context.workspace_id, selected_context.project_id,
        selected_context.thread_id, selected_context.context_version,
        NULLIF(lower(btrim(p_command)), ''), lower(p_content_hash),
        lower(p_outcome), NULLIF(btrim(p_target), ''),
        NULLIF(btrim(p_reason), '')
    ) RETURNING * INTO selected_interaction;
    RETURN QUERY SELECT jsonb_build_object(
        'id', selected_interaction.id,
        'duplicate', FALSE,
        'workspace_id', selected_interaction.workspace_id,
        'project_id', selected_interaction.project_id,
        'thread_id', selected_interaction.thread_id,
        'context_version', selected_interaction.context_version,
        'outcome', selected_interaction.outcome
    );
END
$function$;

CREATE OR REPLACE FUNCTION append_telegram_message_v8(
    p_interaction_id UUID,
    p_message_id UUID,
    p_telegram_user_id BIGINT,
    p_telegram_chat_id BIGINT,
    p_telegram_message_id BIGINT,
    p_update_id BIGINT,
    p_content TEXT,
    p_content_hash TEXT
) RETURNS TABLE (result JSONB)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    resolved UUID;
    selected_context telegram_contexts%ROWTYPE;
    selected_thread conversation_threads%ROWTYPE;
    existing_interaction telegram_interactions%ROWTYPE;
BEGIN
    resolved := resolve_telegram_identity_v8(p_telegram_user_id);
    SELECT * INTO existing_interaction FROM telegram_interactions
    WHERE update_id = p_update_id;
    IF FOUND THEN
        IF existing_interaction.telegram_user_id <> p_telegram_user_id THEN
            RAISE EXCEPTION 'telegram update idempotency conflict';
        END IF;
        RETURN QUERY SELECT jsonb_build_object(
            'duplicate', TRUE,
            'message_id', p_message_id,
            'workspace_id', existing_interaction.workspace_id,
            'project_id', existing_interaction.project_id,
            'thread_id', existing_interaction.thread_id,
            'context_version', existing_interaction.context_version
        );
        RETURN;
    END IF;
    SELECT * INTO selected_context FROM telegram_contexts
    WHERE telegram_user_id = p_telegram_user_id
      AND auth_user_id = resolved
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'telegram context is not selected';
    END IF;
    PERFORM assert_workspace_write_access_v2(
        selected_context.workspace_id,
        resolved
    );
    SELECT * INTO selected_thread FROM conversation_threads
    WHERE id = selected_context.thread_id
      AND workspace_id = selected_context.workspace_id
      AND status = 'active';
    IF NOT FOUND
       OR selected_thread.project_id IS DISTINCT FROM selected_context.project_id
       OR (
            selected_context.project_id IS NULL
            AND selected_thread.kind <> 'strategy_lab'
       )
       OR (
            selected_context.project_id IS NOT NULL
            AND selected_thread.kind <> 'project'
       ) THEN
        RAISE EXCEPTION 'telegram context no longer matches its thread';
    END IF;
    INSERT INTO telegram_interactions (
        id, update_id, telegram_user_id, telegram_chat_id,
        telegram_message_id, auth_user_id, workspace_id, project_id,
        thread_id, context_version, command, content_hash, outcome,
        target, reason
    ) VALUES (
        p_interaction_id, p_update_id, p_telegram_user_id,
        p_telegram_chat_id, p_telegram_message_id, resolved,
        selected_context.workspace_id, selected_context.project_id,
        selected_context.thread_id, selected_context.context_version,
        'message.save', lower(p_content_hash), 'accepted',
        'thread=' || selected_context.thread_id::TEXT,
        'Context captured atomically with canonical message'
    );
    INSERT INTO conversation_messages (
        id, workspace_id, thread_id, role, content,
        authored_by_auth_user_id
    ) VALUES (
        p_message_id, selected_context.workspace_id,
        selected_context.thread_id, 'user', btrim(p_content), resolved
    );
    UPDATE conversation_threads SET updated_at = NOW()
    WHERE id = selected_context.thread_id
      AND workspace_id = selected_context.workspace_id;
    RETURN QUERY SELECT jsonb_build_object(
        'duplicate', FALSE,
        'message_id', p_message_id,
        'workspace_id', selected_context.workspace_id,
        'project_id', selected_context.project_id,
        'thread_id', selected_context.thread_id,
        'context_version', selected_context.context_version
    );
END
$function$;

CREATE OR REPLACE FUNCTION create_telegram_confirmation_v8(
    p_confirmation_id UUID,
    p_interaction_id UUID,
    p_telegram_user_id BIGINT,
    p_telegram_chat_id BIGINT,
    p_telegram_message_id BIGINT,
    p_update_id BIGINT,
    p_action_id UUID,
    p_token_hash TEXT,
    p_target_summary TEXT,
    p_content_hash TEXT,
    p_ttl_seconds INTEGER DEFAULT 300
) RETURNS TABLE (confirmation JSONB)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    resolved UUID;
    selected_context telegram_contexts%ROWTYPE;
    selected_action action_proposals%ROWTYPE;
    target_value TEXT;
BEGIN
    resolved := resolve_telegram_identity_v8(p_telegram_user_id);
    IF EXISTS (SELECT 1 FROM telegram_interactions WHERE update_id = p_update_id) THEN
        RETURN QUERY SELECT jsonb_build_object('duplicate', TRUE);
        RETURN;
    END IF;
    IF p_ttl_seconds NOT BETWEEN 60 AND 900 THEN
        RAISE EXCEPTION 'telegram confirmation ttl is invalid';
    END IF;
    SELECT * INTO selected_context FROM telegram_contexts
    WHERE telegram_user_id = p_telegram_user_id
      AND auth_user_id = resolved
    FOR UPDATE;
    IF NOT FOUND OR selected_context.project_id IS NULL THEN
        RAISE EXCEPTION 'telegram project context is required';
    END IF;
    PERFORM assert_workspace_write_access_v2(
        selected_context.workspace_id,
        resolved
    );
    SELECT * INTO selected_action FROM action_proposals
    WHERE id = p_action_id
      AND workspace_id = selected_context.workspace_id
      AND project_id = selected_context.project_id
    FOR UPDATE;
    IF NOT FOUND OR selected_action.status <> 'needs_approval' THEN
        RAISE EXCEPTION 'action is not awaiting approval in current context';
    END IF;
    target_value := 'workspace=' || selected_context.workspace_id::TEXT
        || ';project=' || selected_context.project_id::TEXT
        || ';action=' || p_action_id::TEXT;
    UPDATE telegram_confirmations SET status = 'cancelled'
    WHERE telegram_user_id = p_telegram_user_id
      AND action_proposal_id = p_action_id
      AND status = 'pending';
    INSERT INTO telegram_confirmations (
        id, telegram_user_id, auth_user_id, workspace_id, project_id,
        action_proposal_id, token_hash, context_version, target_summary,
        expires_at
    ) VALUES (
        p_confirmation_id, p_telegram_user_id, resolved,
        selected_context.workspace_id, selected_context.project_id,
        p_action_id, lower(p_token_hash), selected_context.context_version,
        target_value,
        NOW() + make_interval(secs => p_ttl_seconds)
    );
    INSERT INTO telegram_interactions (
        id, update_id, telegram_user_id, telegram_chat_id,
        telegram_message_id, auth_user_id, workspace_id, project_id,
        thread_id, context_version, command, content_hash, outcome,
        target, reason
    ) VALUES (
        p_interaction_id, p_update_id, p_telegram_user_id,
        p_telegram_chat_id, p_telegram_message_id, resolved,
        selected_context.workspace_id, selected_context.project_id,
        selected_context.thread_id, selected_context.context_version,
        'action.challenge', lower(p_content_hash), 'accepted',
        'action=' || p_action_id::TEXT,
        'Explicit confirmation required before critical action'
    );
    RETURN QUERY SELECT jsonb_build_object(
        'duplicate', FALSE,
        'confirmation_id', p_confirmation_id,
        'workspace_id', selected_context.workspace_id,
        'project_id', selected_context.project_id,
        'project_name', (
            SELECT name FROM projects WHERE id = selected_context.project_id
        ),
        'action_id', p_action_id,
        'action_type', selected_action.action_type,
        'intent', selected_action.intent,
        'estimated_cost_minor', selected_action.estimated_cost_minor,
        'currency', selected_action.currency,
        'risk_score', selected_action.risk_score,
        'target_summary', target_value,
        'expires_at', NOW() + make_interval(secs => p_ttl_seconds)
    );
END
$function$;

CREATE OR REPLACE FUNCTION confirm_telegram_action_v8(
    p_interaction_id UUID,
    p_approval_id UUID,
    p_job_id UUID,
    p_telegram_user_id BIGINT,
    p_telegram_chat_id BIGINT,
    p_telegram_message_id BIGINT,
    p_update_id BIGINT,
    p_token_hash TEXT,
    p_content_hash TEXT,
    p_idempotency_key TEXT
) RETURNS TABLE (result JSONB)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    resolved UUID;
    selected_context telegram_contexts%ROWTYPE;
    selected_confirmation telegram_confirmations%ROWTYPE;
    selected_action action_proposals%ROWTYPE;
    outcome_value TEXT := 'rejected';
    reason_value TEXT;
BEGIN
    resolved := resolve_telegram_identity_v8(p_telegram_user_id);
    IF EXISTS (SELECT 1 FROM telegram_interactions WHERE update_id = p_update_id) THEN
        RETURN QUERY SELECT jsonb_build_object('duplicate', TRUE);
        RETURN;
    END IF;
    SELECT * INTO selected_context FROM telegram_contexts
    WHERE telegram_user_id = p_telegram_user_id
      AND auth_user_id = resolved
    FOR UPDATE;
    SELECT * INTO selected_confirmation FROM telegram_confirmations
    WHERE token_hash = lower(p_token_hash)
      AND telegram_user_id = p_telegram_user_id
    FOR UPDATE;
    IF NOT FOUND THEN
        reason_value := 'confirmation_not_found';
    ELSIF selected_confirmation.status = 'confirmed' THEN
        SELECT * INTO selected_action FROM action_proposals
        WHERE id = selected_confirmation.action_proposal_id;
        outcome_value := 'accepted';
        reason_value := 'already_confirmed';
    ELSIF selected_confirmation.status <> 'pending' THEN
        reason_value := 'confirmation_not_pending';
    ELSIF selected_confirmation.expires_at <= NOW() THEN
        UPDATE telegram_confirmations SET status = 'expired'
        WHERE id = selected_confirmation.id;
        reason_value := 'confirmation_expired';
    ELSIF selected_context.telegram_user_id IS NULL
       OR selected_context.workspace_id <> selected_confirmation.workspace_id
       OR selected_context.project_id <> selected_confirmation.project_id
       OR selected_context.context_version <> selected_confirmation.context_version
       OR selected_context.auth_user_id <> selected_confirmation.auth_user_id THEN
        reason_value := 'context_changed';
    ELSE
        SELECT * INTO selected_action FROM decide_action_v3(
            selected_confirmation.action_proposal_id,
            p_job_id,
            p_approval_id,
            selected_confirmation.workspace_id,
            resolved,
            'approved',
            'Confirmed explicitly through Telegram',
            'needs_approval',
            p_idempotency_key
        );
        UPDATE telegram_confirmations
        SET status = 'confirmed', confirmed_at = NOW()
        WHERE id = selected_confirmation.id;
        outcome_value := 'accepted';
        reason_value := 'action_confirmed';
    END IF;
    INSERT INTO telegram_interactions (
        id, update_id, telegram_user_id, telegram_chat_id,
        telegram_message_id, auth_user_id, workspace_id, project_id,
        thread_id, context_version, command, content_hash, outcome,
        target, reason
    ) VALUES (
        p_interaction_id, p_update_id, p_telegram_user_id,
        p_telegram_chat_id, p_telegram_message_id, resolved,
        selected_context.workspace_id, selected_context.project_id,
        selected_context.thread_id, selected_context.context_version,
        'action.confirm', lower(p_content_hash), outcome_value,
        CASE
            WHEN selected_confirmation.id IS NULL THEN NULL
            ELSE 'action=' || selected_confirmation.action_proposal_id::TEXT
        END,
        reason_value
    );
    RETURN QUERY SELECT jsonb_build_object(
        'duplicate', FALSE,
        'status', reason_value,
        'action_id', selected_confirmation.action_proposal_id,
        'action_status', selected_action.status,
        'workspace_id', selected_confirmation.workspace_id,
        'project_id', selected_confirmation.project_id,
        'target_summary', selected_confirmation.target_summary
    );
END
$function$;

CREATE OR REPLACE FUNCTION open_alert_v8(
    p_alert_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_severity TEXT,
    p_category TEXT,
    p_entity_type TEXT,
    p_entity_id UUID,
    p_reason_code TEXT,
    p_message TEXT,
    p_cause TEXT,
    p_recommended_action TEXT,
    p_dedupe_key TEXT,
    p_details JSONB
) RETURNS SETOF alerts
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE selected_alert alerts%ROWTYPE;
BEGIN
    IF p_severity NOT IN ('info', 'warning', 'critical')
       OR p_category !~ '^[a-z][a-z0-9_.-]{1,59}$'
       OR p_entity_type !~ '^[a-z][a-z0-9_.-]{1,59}$'
       OR p_reason_code !~ '^[a-z][a-z0-9_.-]{1,99}$'
       OR char_length(btrim(p_message)) NOT BETWEEN 1 AND 2000
       OR char_length(btrim(p_cause)) NOT BETWEEN 1 AND 2000
       OR char_length(btrim(p_recommended_action)) NOT BETWEEN 1 AND 2000
       OR char_length(btrim(p_dedupe_key)) NOT BETWEEN 8 AND 200
       OR p_dedupe_key !~ '^[A-Za-z0-9._:-]+$'
       OR jsonb_typeof(p_details) <> 'object' THEN
        RAISE EXCEPTION 'alert payload is invalid';
    END IF;
    IF p_project_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id AND workspace_id = p_workspace_id
    ) THEN
        RAISE EXCEPTION 'alert project is invalid';
    END IF;
    SELECT * INTO selected_alert FROM alerts
    WHERE workspace_id = p_workspace_id
      AND dedupe_key = p_dedupe_key
      AND status IN ('open', 'acknowledged')
    FOR UPDATE;
    IF FOUND THEN
        UPDATE alerts SET
            severity = p_severity,
            category = p_category,
            entity_type = p_entity_type,
            entity_id = p_entity_id,
            reason_code = p_reason_code,
            message = btrim(p_message),
            cause = btrim(p_cause),
            recommended_action = btrim(p_recommended_action),
            details = p_details,
            status = 'open',
            acknowledged_at = NULL,
            acknowledged_by_auth_user_id = NULL,
            resolved_at = NULL,
            updated_at = NOW(),
            version = version + 1
        WHERE id = selected_alert.id
        RETURNING * INTO selected_alert;
    ELSE
        INSERT INTO alerts (
            id, workspace_id, project_id, severity, category,
            entity_type, entity_id, reason_code, message, details,
            dedupe_key, cause, recommended_action
        ) VALUES (
            p_alert_id, p_workspace_id, p_project_id, p_severity,
            p_category, p_entity_type, p_entity_id, p_reason_code,
            btrim(p_message), p_details, p_dedupe_key, btrim(p_cause),
            btrim(p_recommended_action)
        ) RETURNING * INTO selected_alert;
    END IF;
    RETURN NEXT selected_alert;
END
$function$;

CREATE OR REPLACE FUNCTION transition_alert_v8(
    p_alert_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER,
    p_target_status TEXT
) RETURNS SETOF alerts
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE selected_alert alerts%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(
        p_workspace_id,
        p_auth_user_id
    );
    IF p_target_status NOT IN ('acknowledged', 'resolved') THEN
        RAISE EXCEPTION 'alert target status is invalid';
    END IF;
    SELECT * INTO selected_alert FROM alerts
    WHERE id = p_alert_id AND workspace_id = p_workspace_id
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'alert not found';
    END IF;
    IF selected_alert.version <> p_expected_version
       OR selected_alert.status = 'resolved'
       OR (
            p_target_status = 'acknowledged'
            AND selected_alert.status <> 'open'
       ) THEN
        RAISE EXCEPTION 'alert status changed';
    END IF;
    UPDATE alerts SET
        status = p_target_status,
        acknowledged_at = CASE
            WHEN p_target_status = 'acknowledged' THEN NOW()
            ELSE acknowledged_at
        END,
        acknowledged_by_auth_user_id = CASE
            WHEN p_target_status = 'acknowledged' THEN p_auth_user_id
            ELSE acknowledged_by_auth_user_id
        END,
        resolved_at = CASE
            WHEN p_target_status = 'resolved' THEN NOW()
            ELSE NULL
        END,
        updated_at = NOW(),
        version = version + 1
    WHERE id = p_alert_id
    RETURNING * INTO selected_alert;
    RETURN NEXT selected_alert;
END
$function$;

CREATE OR REPLACE FUNCTION upsert_integration_health_v8(
    p_health_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_integration_key TEXT,
    p_status TEXT,
    p_cause TEXT,
    p_recommended_action TEXT,
    p_details JSONB,
    p_observed_by TEXT
) RETURNS SETOF integration_health
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE selected_health integration_health%ROWTYPE;
BEGIN
    IF p_integration_key !~ '^[a-z][a-z0-9_.-]{1,79}$'
       OR p_status NOT IN (
            'healthy', 'degraded', 'auth_failed', 'unavailable'
       )
       OR char_length(btrim(p_cause)) NOT BETWEEN 1 AND 1000
       OR char_length(btrim(p_recommended_action)) NOT BETWEEN 1 AND 1000
       OR jsonb_typeof(p_details) <> 'object'
       OR char_length(btrim(p_observed_by)) NOT BETWEEN 1 AND 200 THEN
        RAISE EXCEPTION 'integration health payload is invalid';
    END IF;
    IF p_project_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id AND workspace_id = p_workspace_id
    ) THEN
        RAISE EXCEPTION 'integration health project is invalid';
    END IF;
    SELECT * INTO selected_health FROM integration_health
    WHERE workspace_id = p_workspace_id
      AND project_id IS NOT DISTINCT FROM p_project_id
      AND integration_key = p_integration_key
    FOR UPDATE;
    IF FOUND THEN
        UPDATE integration_health SET
            status = p_status,
            cause = btrim(p_cause),
            recommended_action = btrim(p_recommended_action),
            details = p_details,
            observed_at = NOW(),
            observed_by = btrim(p_observed_by),
            version = version + 1,
            updated_at = NOW()
        WHERE id = selected_health.id
        RETURNING * INTO selected_health;
    ELSE
        INSERT INTO integration_health (
            id, workspace_id, project_id, integration_key, status,
            cause, recommended_action, details, observed_at, observed_by
        ) VALUES (
            p_health_id, p_workspace_id, p_project_id,
            lower(p_integration_key), p_status, btrim(p_cause),
            btrim(p_recommended_action), p_details, NOW(),
            btrim(p_observed_by)
        ) RETURNING * INTO selected_health;
    END IF;
    IF p_status <> 'healthy' THEN
        PERFORM open_alert_v8(
            gen_random_uuid(),
            p_workspace_id,
            p_project_id,
            CASE WHEN p_status = 'auth_failed' THEN 'critical' ELSE 'warning' END,
            'integration',
            'integration_health',
            selected_health.id,
            'integration_' || p_status,
            'Integration ' || p_integration_key || ' is ' || p_status,
            btrim(p_cause),
            btrim(p_recommended_action),
            'integration:' || p_integration_key || ':'
                || COALESCE(p_project_id::TEXT, 'workspace'),
            jsonb_build_object(
                'integration_key', p_integration_key,
                'health_id', selected_health.id,
                'status', p_status
            )
        );
    END IF;
    RETURN NEXT selected_health;
END
$function$;

CREATE OR REPLACE FUNCTION schedule_report_v8(
    p_report_id UUID,
    p_job_id UUID,
    p_delivery_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_report_type TEXT,
    p_period_start TIMESTAMPTZ,
    p_period_end TIMESTAMPTZ,
    p_timezone TEXT,
    p_requested_channel TEXT,
    p_idempotency_key TEXT,
    p_delivery JSONB DEFAULT '{}'::jsonb
) RETURNS SETOF reports
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE existing reports%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(
        p_workspace_id,
        p_auth_user_id
    );
    IF p_report_type NOT IN ('daily', 'weekly', 'on_demand')
       OR p_period_end <= p_period_start
       OR p_period_end - p_period_start > INTERVAL '370 days'
       OR char_length(btrim(p_timezone)) NOT BETWEEN 1 AND 100
       OR p_requested_channel NOT IN ('dashboard', 'telegram')
       OR char_length(p_idempotency_key) NOT BETWEEN 8 AND 200
       OR p_idempotency_key !~ '^[A-Za-z0-9._:-]+$'
       OR jsonb_typeof(p_delivery) <> 'object' THEN
        RAISE EXCEPTION 'report request is invalid';
    END IF;
    PERFORM NOW() AT TIME ZONE p_timezone;
    IF p_project_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id AND workspace_id = p_workspace_id
    ) THEN
        RAISE EXCEPTION 'report project is invalid';
    END IF;
    SELECT * INTO existing FROM reports
    WHERE workspace_id = p_workspace_id
      AND idempotency_key = p_idempotency_key;
    IF FOUND THEN
        RETURN NEXT existing;
        RETURN;
    END IF;
    INSERT INTO jobs (
        id, workspace_id, project_id, job_type, handler_version,
        payload, status, priority, idempotency_key, concurrency_key,
        timeout_seconds, retry_base_seconds, max_attempts
    ) VALUES (
        p_job_id, p_workspace_id, p_project_id, 'reporting.generate', 1,
        jsonb_build_object('report_id', p_report_id),
        'queued', 55, p_idempotency_key,
        'reporting:' || p_workspace_id::TEXT || ':'
            || COALESCE(p_project_id::TEXT, 'workspace'),
        300, 15, 5
    );
    INSERT INTO reports (
        id, workspace_id, project_id, report_type, period_start,
        period_end, timezone, requested_channel,
        requested_by_auth_user_id, generic_job_id, idempotency_key
    ) VALUES (
        p_report_id, p_workspace_id, p_project_id, p_report_type,
        p_period_start, p_period_end, btrim(p_timezone),
        p_requested_channel, p_auth_user_id, p_job_id,
        p_idempotency_key
    ) RETURNING * INTO existing;
    IF p_requested_channel = 'telegram' THEN
        IF p_delivery_id IS NULL
           OR NULLIF(p_delivery->>'telegram_user_id', '') IS NULL
           OR NULLIF(p_delivery->>'telegram_chat_id', '') IS NULL
           OR COALESCE(p_delivery->>'recipient_hash', '')
                !~ '^[0-9a-f]{64}$' THEN
            RAISE EXCEPTION 'telegram report delivery is invalid';
        END IF;
        INSERT INTO report_deliveries (
            id, workspace_id, report_id, channel, telegram_user_id,
            telegram_chat_id, recipient_hash
        ) VALUES (
            p_delivery_id, p_workspace_id, p_report_id, 'telegram',
            (p_delivery->>'telegram_user_id')::BIGINT,
            (p_delivery->>'telegram_chat_id')::BIGINT,
            p_delivery->>'recipient_hash'
        );
    END IF;
    RETURN NEXT existing;
END
$function$;

CREATE OR REPLACE FUNCTION generate_report_v8(
    p_job_id UUID,
    p_lease_token UUID,
    p_worker_id TEXT
) RETURNS SETOF reports
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_job jobs%ROWTYPE;
    selected_report reports%ROWTYPE;
    updated_report reports%ROWTYPE;
    publications_value INTEGER := 0;
    publication_failures_value INTEGER := 0;
    accounts_value INTEGER := 0;
    impaired_accounts_value INTEGER := 0;
    clicks_value INTEGER := 0;
    conversions_value INTEGER := 0;
    pending_value INTEGER := 0;
    confirmed_value INTEGER := 0;
    reversed_value INTEGER := 0;
    unknown_value INTEGER := 0;
    alerts_value INTEGER := 0;
    critical_alerts_value INTEGER := 0;
    decisions_value INTEGER := 0;
    failed_jobs_value INTEGER := 0;
    actions_value INTEGER := 0;
    knowledge_value INTEGER := 0;
    experiments_value INTEGER := 0;
    coverage_value NUMERIC(7,6);
    confidence_value TEXT;
    missing_value JSONB := '[]'::jsonb;
    spend_value JSONB := '{}'::jsonb;
    revenue_value JSONB := '{}'::jsonb;
    platform_value JSONB := '[]'::jsonb;
    source_value JSONB := '[]'::jsonb;
    creative_value JSONB := '[]'::jsonb;
    recommendation_value TEXT;
    payload_value JSONB;
BEGIN
    IF char_length(btrim(p_worker_id)) NOT BETWEEN 1 AND 200 THEN
        RAISE EXCEPTION 'report worker id is invalid';
    END IF;
    SELECT * INTO selected_job FROM jobs
    WHERE id = p_job_id
      AND job_type = 'reporting.generate'
      AND status = 'running'
      AND lease_token = p_lease_token
      AND lease_owner = p_worker_id
      AND leased_until > NOW()
      AND run_deadline_at > NOW()
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'active report job lease not found';
    END IF;
    SELECT * INTO selected_report FROM reports
    WHERE id = NULLIF(selected_job.payload->>'report_id', '')::UUID
      AND workspace_id = selected_job.workspace_id
    FOR UPDATE;
    IF NOT FOUND OR selected_report.status NOT IN (
        'queued', 'retrying', 'generating'
    ) THEN
        RAISE EXCEPTION 'queued report not found';
    END IF;
    UPDATE reports SET
        status = 'generating',
        updated_at = NOW(),
        version = version + 1,
        error_summary = NULL
    WHERE id = selected_report.id;

    SELECT
        count(*) FILTER (
            WHERE publication.state IN ('published', 'metrics_active')
        )::INTEGER,
        count(*) FILTER (
            WHERE publication.state IN ('failed', 'dead_letter')
        )::INTEGER
    INTO publications_value, publication_failures_value
    FROM publication_jobs publication
    WHERE publication.workspace_id = selected_report.workspace_id
      AND (
        selected_report.project_id IS NULL
        OR publication.project_id = selected_report.project_id
      )
      AND COALESCE(
            publication.published_at,
            publication.updated_at
          ) >= selected_report.period_start
      AND COALESCE(
            publication.published_at,
            publication.updated_at
          ) < selected_report.period_end;

    SELECT
        count(*)::INTEGER,
        count(*) FILTER (
            WHERE account.status NOT IN ('active', 'warming')
               OR account.health_score < 70
        )::INTEGER
    INTO accounts_value, impaired_accounts_value
    FROM fleet_accounts account
    WHERE account.workspace_id = selected_report.workspace_id
      AND (
        selected_report.project_id IS NULL
        OR account.project_id = selected_report.project_id
      );

    SELECT count(*)::INTEGER INTO clicks_value
    FROM click_events click
    WHERE click.workspace_id = selected_report.workspace_id
      AND (
        selected_report.project_id IS NULL
        OR click.project_id = selected_report.project_id
      )
      AND click.occurred_at >= selected_report.period_start
      AND click.occurred_at < selected_report.period_end;

    WITH current_events AS (
        SELECT DISTINCT ON (COALESCE(event.root_event_id, event.id))
            event.*
        FROM conversion_events event
        WHERE event.workspace_id = selected_report.workspace_id
          AND (
            selected_report.project_id IS NULL
            OR event.project_id = selected_report.project_id
          )
          AND event.occurred_at >= selected_report.period_start
          AND event.occurred_at < selected_report.period_end
        ORDER BY
            COALESCE(event.root_event_id, event.id),
            event.received_at DESC,
            event.id DESC
    )
    SELECT
        count(*)::INTEGER,
        count(*) FILTER (
            WHERE current_events.status IN (
                'pending', 'qualified', 'approved'
            )
        )::INTEGER,
        count(*) FILTER (
            WHERE current_events.status = 'paid'
        )::INTEGER,
        count(*) FILTER (
            WHERE current_events.status = 'reversed'
        )::INTEGER,
        count(*) FILTER (
            WHERE result.attribution_status IS NULL
               OR result.attribution_status = 'attribution_unknown'
        )::INTEGER
    INTO
        conversions_value, pending_value, confirmed_value,
        reversed_value, unknown_value
    FROM current_events
    LEFT JOIN attribution_results result
      ON result.conversion_event_id = current_events.id;

    SELECT COALESCE(jsonb_object_agg(cost.currency, cost.total), '{}'::jsonb)
    INTO spend_value
    FROM (
        SELECT
            COALESCE(event.base_currency, event.currency) AS currency,
            sum(
                CASE
                    WHEN event.status = 'credited'
                        THEN -COALESCE(event.base_amount, event.amount)
                    ELSE COALESCE(event.base_amount, event.amount)
                END
            ) AS total
        FROM cost_events event
        WHERE event.workspace_id = selected_report.workspace_id
          AND (
            selected_report.project_id IS NULL
            OR event.project_id = selected_report.project_id
          )
          AND event.event_kind = 'source'
          AND event.status IN ('incurred', 'credited')
          AND event.occurred_at >= selected_report.period_start
          AND event.occurred_at < selected_report.period_end
        GROUP BY COALESCE(event.base_currency, event.currency)
    ) cost;

    SELECT COALESCE(
        jsonb_object_agg(payout.currency, payout.total),
        '{}'::jsonb
    ) INTO revenue_value
    FROM (
        SELECT
            event.currency,
            sum(
                CASE WHEN event.direction = 'credit'
                    THEN event.amount ELSE -event.amount END
            ) AS total
        FROM payout_events event
        WHERE event.workspace_id = selected_report.workspace_id
          AND (
            selected_report.project_id IS NULL
            OR event.project_id = selected_report.project_id
          )
          AND event.status = 'confirmed'
          AND event.occurred_at >= selected_report.period_start
          AND event.occurred_at < selected_report.period_end
        GROUP BY event.currency
    ) payout;

    SELECT
        count(*)::INTEGER,
        count(*) FILTER (WHERE alert.severity = 'critical')::INTEGER
    INTO alerts_value, critical_alerts_value
    FROM alerts alert
    WHERE alert.workspace_id = selected_report.workspace_id
      AND (
        selected_report.project_id IS NULL
        OR alert.project_id = selected_report.project_id
      )
      AND alert.status IN ('open', 'acknowledged');

    SELECT count(*)::INTEGER INTO decisions_value
    FROM action_proposals action
    WHERE action.workspace_id = selected_report.workspace_id
      AND (
        selected_report.project_id IS NULL
        OR action.project_id = selected_report.project_id
      )
      AND action.status = 'needs_approval';

    SELECT count(*)::INTEGER INTO failed_jobs_value
    FROM jobs job
    WHERE job.workspace_id = selected_report.workspace_id
      AND (
        selected_report.project_id IS NULL
        OR job.project_id = selected_report.project_id
      )
      AND job.status IN ('failed', 'dead_letter')
      AND job.updated_at >= selected_report.period_start
      AND job.updated_at < selected_report.period_end;

    SELECT count(*)::INTEGER INTO actions_value
    FROM audit_events event
    WHERE event.workspace_id = selected_report.workspace_id
      AND (
        selected_report.project_id IS NULL
        OR event.project_id = selected_report.project_id
      )
      AND event.created_at >= selected_report.period_start
      AND event.created_at < selected_report.period_end;

    SELECT count(*)::INTEGER INTO knowledge_value
    FROM knowledge_items item
    WHERE item.workspace_id = selected_report.workspace_id
      AND (
        selected_report.project_id IS NULL
        OR item.project_id = selected_report.project_id
      )
      AND item.captured_at >= selected_report.period_start
      AND item.captured_at < selected_report.period_end
      AND item.status IN ('active', 'verified');

    SELECT count(*)::INTEGER INTO experiments_value
    FROM experiment_learning_events experiment
    WHERE experiment.workspace_id = selected_report.workspace_id
      AND (
        selected_report.project_id IS NULL
        OR experiment.project_id = selected_report.project_id
      )
      AND experiment.recorded_at >= selected_report.period_start
      AND experiment.recorded_at < selected_report.period_end;

    SELECT COALESCE(jsonb_agg(row_value ORDER BY row_value->>'platform'), '[]')
    INTO platform_value
    FROM (
        SELECT jsonb_build_object(
            'platform', publication.platform,
            'publications', count(*),
            'confirmed', count(*) FILTER (
                WHERE publication.state IN ('published', 'metrics_active')
            ),
            'failed', count(*) FILTER (
                WHERE publication.state IN ('failed', 'dead_letter')
            )
        ) AS row_value
        FROM publication_jobs publication
        WHERE publication.workspace_id = selected_report.workspace_id
          AND (
            selected_report.project_id IS NULL
            OR publication.project_id = selected_report.project_id
          )
          AND publication.updated_at >= selected_report.period_start
          AND publication.updated_at < selected_report.period_end
        GROUP BY publication.platform
    ) comparison;

    SELECT COALESCE(jsonb_agg(row_value ORDER BY row_value->>'source'), '[]')
    INTO source_value
    FROM (
        SELECT jsonb_build_object(
            'source', event.source_key,
            'events', count(*),
            'paid', count(*) FILTER (WHERE event.status = 'paid')
        ) AS row_value
        FROM conversion_events event
        WHERE event.workspace_id = selected_report.workspace_id
          AND (
            selected_report.project_id IS NULL
            OR event.project_id = selected_report.project_id
          )
          AND event.occurred_at >= selected_report.period_start
          AND event.occurred_at < selected_report.period_end
        GROUP BY event.source_key
    ) comparison;

    SELECT COALESCE(jsonb_agg(row_value), '[]') INTO creative_value
    FROM (
        SELECT jsonb_build_object(
            'master_creative_id', publication.master_creative_id,
            'publications', count(*),
            'confirmed', count(*) FILTER (
                WHERE publication.state IN ('published', 'metrics_active')
            )
        ) AS row_value
        FROM publication_jobs publication
        WHERE publication.workspace_id = selected_report.workspace_id
          AND (
            selected_report.project_id IS NULL
            OR publication.project_id = selected_report.project_id
          )
          AND publication.updated_at >= selected_report.period_start
          AND publication.updated_at < selected_report.period_end
        GROUP BY publication.master_creative_id
        ORDER BY count(*) DESC, publication.master_creative_id
        LIMIT 20
    ) comparison;

    coverage_value := CASE
        WHEN conversions_value = 0 THEN 1
        ELSE round(
            (conversions_value - unknown_value)::NUMERIC
                / conversions_value,
            6
        )
    END;
    IF unknown_value > 0 THEN
        missing_value := missing_value || '["attribution"]'::jsonb;
    END IF;
    IF publication_failures_value > 0 THEN
        missing_value := missing_value
            || '["publication_confirmation"]'::jsonb;
    END IF;
    confidence_value := CASE
        WHEN coverage_value >= 0.9 AND conversions_value >= 30 THEN 'high'
        WHEN coverage_value >= 0.7 AND conversions_value >= 10 THEN 'medium'
        ELSE 'low'
    END;
    recommendation_value := CASE
        WHEN critical_alerts_value > 0
          OR publication_failures_value > publications_value THEN 'stop'
        WHEN confidence_value = 'high'
          AND confirmed_value >= 30 THEN 'scale'
        ELSE 'continue'
    END;

    payload_value := jsonb_build_object(
        'schema_version', 1,
        'report_type', selected_report.report_type,
        'period', jsonb_build_object(
            'start', selected_report.period_start,
            'end', selected_report.period_end,
            'timezone', selected_report.timezone
        ),
        'publications', jsonb_build_object(
            'confirmed', publications_value,
            'failures', publication_failures_value
        ),
        'account_health', jsonb_build_object(
            'total', accounts_value,
            'impaired', impaired_accounts_value
        ),
        'spend', jsonb_build_object('by_currency', spend_value),
        'clicks', clicks_value,
        'conversions', jsonb_build_object(
            'total', conversions_value,
            'pending', pending_value,
            'confirmed', confirmed_value,
            'reversed', reversed_value,
            'attribution_unknown', unknown_value
        ),
        'revenue', jsonb_build_object('by_currency', revenue_value),
        'anomalies', jsonb_build_object(
            'active_alerts', alerts_value,
            'critical_alerts', critical_alerts_value
        ),
        'actions_taken', actions_value,
        'decisions_required', decisions_value,
        'failed_jobs', failed_jobs_value,
        'knowledge_updates', knowledge_value,
        'economics', jsonb_build_object(
            'p_and_l_by_currency', jsonb_build_object(
                'revenue', revenue_value,
                'cost', spend_value
            ),
            'cost_per_conversion_by_currency', (
                SELECT COALESCE(
                    jsonb_object_agg(
                        key,
                        CASE
                            WHEN conversions_value = 0 THEN NULL
                            ELSE round((value::TEXT)::NUMERIC
                                / conversions_value, 6)
                        END
                    ),
                    '{}'::jsonb
                )
                FROM jsonb_each(spend_value)
            )
        ),
        'comparisons', jsonb_build_object(
            'platforms', platform_value,
            'sources', source_value,
            'creatives', creative_value
        ),
        'experiments', experiments_value,
        'recommendation', recommendation_value,
        'quality', jsonb_build_object(
            'coverage', coverage_value,
            'missing_events', missing_value,
            'attribution_unknown', unknown_value,
            'pending_vs_confirmed', jsonb_build_object(
                'pending', pending_value,
                'confirmed', confirmed_value
            ),
            'sample_size', conversions_value,
            'sample_sufficient', conversions_value >= 30,
            'confidence', confidence_value
        )
    );

    UPDATE reports SET
        status = 'generated',
        payload = payload_value,
        coverage = coverage_value,
        missing_events = missing_value,
        attribution_unknown = unknown_value,
        pending_conversions = pending_value,
        sample_size = conversions_value,
        confidence = confidence_value,
        error_summary = NULL,
        version = version + 1,
        updated_at = NOW(),
        generated_at = NOW()
    WHERE id = selected_report.id
    RETURNING * INTO updated_report;
    PERFORM complete_job_v2(
        p_job_id,
        p_lease_token,
        jsonb_build_object(
            'report_id', selected_report.id,
            'report_type', selected_report.report_type,
            'confidence', confidence_value
        )
    );
    RETURN NEXT updated_report;
END
$function$;

CREATE OR REPLACE FUNCTION fail_report_v8(
    p_alert_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_error_code TEXT,
    p_error_summary TEXT
) RETURNS SETOF reports
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_job jobs%ROWTYPE;
    failed_job jobs%ROWTYPE;
    selected_report reports%ROWTYPE;
BEGIN
    SELECT * INTO selected_job FROM jobs
    WHERE id = p_job_id
      AND job_type = 'reporting.generate'
      AND status = 'running'
      AND lease_token = p_lease_token
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'active report job lease not found';
    END IF;
    SELECT * INTO failed_job FROM fail_job_v2(
        p_job_id,
        p_lease_token,
        p_error_code,
        p_error_summary
    );
    UPDATE reports SET
        status = CASE
            WHEN failed_job.status = 'retry_wait' THEN 'retrying'
            ELSE 'failed'
        END,
        error_summary = failed_job.last_error_summary,
        version = version + 1,
        updated_at = NOW()
    WHERE id = NULLIF(selected_job.payload->>'report_id', '')::UUID
    RETURNING * INTO selected_report;
    IF failed_job.status IN ('failed', 'dead_letter') THEN
        PERFORM open_alert_v8(
            p_alert_id,
            selected_report.workspace_id,
            selected_report.project_id,
            'critical',
            'reporting',
            'report',
            selected_report.id,
            'report_generation_failed',
            'Report generation stopped after repeated failures',
            failed_job.last_error_summary,
            'Inspect the report worker and retry after the cause is fixed',
            'report-failed:' || selected_report.id::TEXT,
            jsonb_build_object(
                'report_id', selected_report.id,
                'job_id', p_job_id,
                'job_status', failed_job.status
            )
        );
    END IF;
    RETURN NEXT selected_report;
END
$function$;

CREATE OR REPLACE FUNCTION claim_report_delivery_v8(
    p_worker_id TEXT
) RETURNS TABLE (delivery JSONB)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_delivery report_deliveries%ROWTYPE;
    selected_report reports%ROWTYPE;
BEGIN
    IF char_length(btrim(p_worker_id)) NOT BETWEEN 1 AND 200 THEN
        RAISE EXCEPTION 'report delivery worker id is invalid';
    END IF;
    SELECT candidate.* INTO selected_delivery
    FROM report_deliveries candidate
    JOIN reports report ON report.id = candidate.report_id
    WHERE candidate.status IN ('queued', 'failed')
      AND candidate.attempts_count < 5
      AND candidate.available_at <= NOW()
      AND report.status = 'generated'
    ORDER BY candidate.created_at, candidate.id
    LIMIT 1
    FOR UPDATE OF candidate SKIP LOCKED;
    IF NOT FOUND THEN
        RETURN;
    END IF;
    UPDATE report_deliveries SET
        status = 'sending',
        attempts_count = attempts_count + 1,
        updated_at = NOW(),
        last_error_summary = NULL
    WHERE id = selected_delivery.id
    RETURNING * INTO selected_delivery;
    SELECT * INTO selected_report FROM reports
    WHERE id = selected_delivery.report_id;
    RETURN QUERY SELECT jsonb_build_object(
        'delivery', to_jsonb(selected_delivery),
        'report', to_jsonb(selected_report)
            - 'requested_by_auth_user_id'
            - 'idempotency_key'
    );
END
$function$;

CREATE OR REPLACE FUNCTION complete_report_delivery_v8(
    p_delivery_id UUID,
    p_provider_message_id TEXT
) RETURNS SETOF report_deliveries
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
BEGIN
    IF char_length(btrim(p_provider_message_id)) NOT BETWEEN 1 AND 300 THEN
        RAISE EXCEPTION 'report provider message id is invalid';
    END IF;
    RETURN QUERY
    UPDATE report_deliveries SET
        status = 'sent',
        provider_message_id = btrim(p_provider_message_id),
        sent_at = NOW(),
        updated_at = NOW()
    WHERE id = p_delivery_id AND status = 'sending'
    RETURNING *;
END
$function$;

CREATE OR REPLACE FUNCTION fail_report_delivery_v8(
    p_delivery_id UUID,
    p_error_summary TEXT
) RETURNS SETOF report_deliveries
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_delivery report_deliveries%ROWTYPE;
    selected_report reports%ROWTYPE;
BEGIN
    IF char_length(btrim(p_error_summary)) NOT BETWEEN 1 AND 1000 THEN
        RAISE EXCEPTION 'report delivery error is invalid';
    END IF;
    UPDATE report_deliveries SET
        status = 'failed',
        last_error_summary = btrim(p_error_summary),
        available_at = NOW() + make_interval(
            secs => LEAST(
                300,
                (5 * power(2, GREATEST(attempts_count - 1, 0)))::INTEGER
            )
        ),
        updated_at = NOW()
    WHERE id = p_delivery_id AND status = 'sending'
    RETURNING * INTO selected_delivery;
    IF NOT FOUND THEN
        RETURN;
    END IF;
    IF selected_delivery.attempts_count >= 5 THEN
        SELECT * INTO selected_report FROM reports
        WHERE id = selected_delivery.report_id;
        PERFORM open_alert_v8(
            gen_random_uuid(),
            selected_delivery.workspace_id,
            selected_report.project_id,
            'critical',
            'reporting',
            'report_delivery',
            selected_delivery.id,
            'report_delivery_failed',
            'Telegram report delivery stopped after repeated failures',
            btrim(p_error_summary),
            'Check Telegram bot access and retry report delivery',
            'report-delivery-failed:' || selected_delivery.id::TEXT,
            jsonb_build_object(
                'delivery_id', selected_delivery.id,
                'report_id', selected_delivery.report_id,
                'attempts', selected_delivery.attempts_count
            )
        );
    END IF;
    RETURN NEXT selected_delivery;
END
$function$;

CREATE OR REPLACE FUNCTION get_today_v8(
    p_workspace_id UUID,
    p_auth_user_id UUID
) RETURNS TABLE (snapshot JSONB)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    timezone_value TEXT := 'UTC';
    local_date_value DATE;
    day_start TIMESTAMPTZ;
    day_end TIMESTAMPTZ;
    waiting_decisions INTEGER;
    paused_actions INTEGER;
    publications_today INTEGER;
    failed_jobs INTEGER;
    accounts_total INTEGER;
    accounts_impaired INTEGER;
    budget_alerts INTEGER;
    conversions_today INTEGER;
    knowledge_updates INTEGER;
    integration_issues INTEGER;
    alert_items JSONB;
    publication_items JSONB;
    recommendations JSONB;
BEGIN
    PERFORM assert_workspace_read_access_v4(
        p_workspace_id,
        p_auth_user_id
    );
    SELECT settings.timezone INTO timezone_value
    FROM workspace_settings settings
    WHERE settings.workspace_id = p_workspace_id;
    timezone_value := COALESCE(timezone_value, 'UTC');
    local_date_value := (NOW() AT TIME ZONE timezone_value)::DATE;
    day_start := local_date_value::TIMESTAMP AT TIME ZONE timezone_value;
    day_end := (local_date_value + 1)::TIMESTAMP AT TIME ZONE timezone_value;

    SELECT count(*)::INTEGER INTO waiting_decisions
    FROM action_proposals action
    WHERE action.workspace_id = p_workspace_id
      AND action.status = 'needs_approval';
    SELECT count(*)::INTEGER INTO paused_actions
    FROM action_proposals action
    WHERE action.workspace_id = p_workspace_id
      AND action.status = 'paused';
    SELECT count(*)::INTEGER INTO publications_today
    FROM publication_jobs publication
    WHERE publication.workspace_id = p_workspace_id
      AND publication.scheduled_for >= day_start
      AND publication.scheduled_for < day_end;
    SELECT count(*)::INTEGER INTO failed_jobs
    FROM jobs job
    WHERE job.workspace_id = p_workspace_id
      AND job.status IN ('failed', 'dead_letter')
      AND job.updated_at >= day_start
      AND job.updated_at < day_end;
    SELECT
        count(*)::INTEGER,
        count(*) FILTER (
            WHERE account.status NOT IN ('active', 'warming')
               OR account.health_score < 70
        )::INTEGER
    INTO accounts_total, accounts_impaired
    FROM fleet_accounts account
    WHERE account.workspace_id = p_workspace_id;
    SELECT count(*)::INTEGER INTO budget_alerts
    FROM alerts alert
    WHERE alert.workspace_id = p_workspace_id
      AND alert.status IN ('open', 'acknowledged')
      AND (
        alert.category IN ('budget', 'economics', 'cost')
        OR alert.reason_code LIKE '%budget%'
      );
    WITH current_events AS (
        SELECT DISTINCT ON (COALESCE(event.root_event_id, event.id))
            event.*
        FROM conversion_events event
        WHERE event.workspace_id = p_workspace_id
          AND event.occurred_at >= day_start
          AND event.occurred_at < day_end
        ORDER BY
            COALESCE(event.root_event_id, event.id),
            event.received_at DESC,
            event.id DESC
    )
    SELECT count(*)::INTEGER INTO conversions_today FROM current_events;
    SELECT count(*)::INTEGER INTO knowledge_updates
    FROM knowledge_items item
    WHERE item.workspace_id = p_workspace_id
      AND item.captured_at >= day_start
      AND item.captured_at < day_end
      AND item.status IN ('active', 'verified');
    SELECT count(*)::INTEGER INTO integration_issues
    FROM integration_health health
    WHERE health.workspace_id = p_workspace_id
      AND health.status <> 'healthy';

    SELECT COALESCE(jsonb_agg(item ORDER BY
        item->>'severity' DESC, item->>'created_at' DESC), '[]'::jsonb)
    INTO alert_items
    FROM (
        SELECT jsonb_build_object(
            'id', alert.id,
            'project_id', alert.project_id,
            'severity', alert.severity,
            'category', alert.category,
            'message', alert.message,
            'cause', COALESCE(alert.cause, alert.message),
            'recommended_action', COALESCE(
                alert.recommended_action,
                'Review alert details'
            ),
            'status', alert.status,
            'version', alert.version,
            'created_at', alert.created_at
        ) AS item
        FROM alerts alert
        WHERE alert.workspace_id = p_workspace_id
          AND alert.status IN ('open', 'acknowledged')
        ORDER BY
            CASE alert.severity
                WHEN 'critical' THEN 1
                WHEN 'warning' THEN 2
                ELSE 3
            END,
            alert.created_at DESC
        LIMIT 20
    ) selected;

    SELECT COALESCE(jsonb_agg(item ORDER BY item->>'scheduled_for'), '[]')
    INTO publication_items
    FROM (
        SELECT jsonb_build_object(
            'id', publication.id,
            'project_id', publication.project_id,
            'platform', publication.platform,
            'state', publication.state,
            'scheduled_for', publication.scheduled_for,
            'published_at', publication.published_at,
            'last_error_summary', publication.last_error_summary
        ) AS item
        FROM publication_jobs publication
        WHERE publication.workspace_id = p_workspace_id
          AND publication.scheduled_for >= day_start
          AND publication.scheduled_for < day_end
        ORDER BY publication.scheduled_for, publication.id
        LIMIT 50
    ) selected;

    SELECT COALESCE(jsonb_agg(to_jsonb(action_text)), '[]'::jsonb)
    INTO recommendations
    FROM (
        SELECT DISTINCT COALESCE(
            alert.recommended_action,
            'Review alert: ' || alert.message
        ) AS action_text
        FROM alerts alert
        WHERE alert.workspace_id = p_workspace_id
          AND alert.status IN ('open', 'acknowledged')
        ORDER BY action_text
        LIMIT 10
    ) selected;

    RETURN QUERY SELECT jsonb_build_object(
        'workspace_id', p_workspace_id,
        'generated_at', NOW(),
        'timezone', timezone_value,
        'local_date', local_date_value,
        'waiting_decisions', waiting_decisions,
        'paused_actions', paused_actions,
        'publications_today', publications_today,
        'failed_jobs', failed_jobs,
        'account_health', jsonb_build_object(
            'total', accounts_total,
            'impaired', accounts_impaired
        ),
        'budget_alerts', budget_alerts,
        'conversions_today', conversions_today,
        'knowledge_updates', knowledge_updates,
        'integration_issues', integration_issues,
        'alerts', alert_items,
        'publications', publication_items,
        'recommendations', recommendations
    );
END
$function$;

CREATE OR REPLACE FUNCTION get_project_360_v8(
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID
) RETURNS TABLE (snapshot JSONB)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_project projects%ROWTYPE;
    policy_value JSONB;
    markets_value JSONB;
    campaigns_value JSONB;
    sources_value JSONB;
    accounts_value JSONB;
    content_value JSONB;
    publications_value JSONB;
    conversions_value JSONB;
    costs_value JSONB;
    reports_value JSONB;
    brain_value JSONB;
    alerts_value JSONB;
    integrations_value JSONB;
    current_conversions INTEGER;
    previous_conversions INTEGER;
BEGIN
    PERFORM assert_workspace_read_access_v4(
        p_workspace_id,
        p_auth_user_id
    );
    SELECT * INTO selected_project FROM projects
    WHERE id = p_project_id AND workspace_id = p_workspace_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'project not found';
    END IF;

    SELECT jsonb_build_object(
        'policy_id', policy.id,
        'active_version_id', policy.active_version_id,
        'version', version.version,
        'content', version.content,
        'reason', version.reason,
        'effective_from', version.effective_from
    ) INTO policy_value
    FROM project_policies policy
    LEFT JOIN policy_versions version
      ON version.id = policy.active_version_id
     AND version.project_policy_id = policy.id
    WHERE policy.workspace_id = p_workspace_id
      AND policy.project_id = p_project_id;

    SELECT COALESCE(jsonb_agg(jsonb_build_object(
        'id', market.id,
        'name', market.name,
        'geo_country_codes', market.geo_country_codes,
        'languages', market.languages,
        'timezone', market.timezone,
        'status', market.status
    ) ORDER BY market.name), '[]'::jsonb)
    INTO markets_value
    FROM markets market
    WHERE market.workspace_id = p_workspace_id
      AND market.project_id = p_project_id
      AND market.status <> 'archived';

    SELECT COALESCE(jsonb_agg(jsonb_build_object(
        'id', campaign.id,
        'name', campaign.name,
        'objective', campaign.objective,
        'model', campaign.monetization_model_key,
        'primary_conversion_key', campaign.primary_conversion_key,
        'budget_minor', campaign.budget_minor,
        'budget_currency', campaign.budget_currency,
        'status', campaign.status
    ) ORDER BY campaign.created_at DESC), '[]'::jsonb)
    INTO campaigns_value
    FROM campaigns campaign
    WHERE campaign.workspace_id = p_workspace_id
      AND campaign.project_id = p_project_id
      AND campaign.status <> 'archived';

    SELECT COALESCE(jsonb_agg(jsonb_build_object(
        'id', source.id,
        'name', source.name,
        'source_type', source.source_type,
        'status', source.status
    ) ORDER BY source.name), '[]'::jsonb)
    INTO sources_value
    FROM sources source
    WHERE source.workspace_id = p_workspace_id
      AND (
        source.project_id = p_project_id
        OR source.project_id IS NULL
      )
      AND source.status <> 'archived';

    SELECT jsonb_build_object(
        'total', count(*),
        'active', count(*) FILTER (
            WHERE account.status IN ('active', 'warming')
        ),
        'impaired', count(*) FILTER (
            WHERE account.status NOT IN ('active', 'warming')
               OR account.health_score < 70
        ),
        'items', COALESCE(jsonb_agg(jsonb_build_object(
            'id', account.id,
            'platform', account.platform,
            'display_name', account.display_name,
            'status', account.status,
            'health_score', account.health_score,
            'last_error_code', account.last_error_code,
            'last_publication_at', account.last_publication_at
        ) ORDER BY account.platform, account.display_name), '[]'::jsonb)
    ) INTO accounts_value
    FROM fleet_accounts account
    WHERE account.workspace_id = p_workspace_id
      AND account.project_id = p_project_id;

    SELECT jsonb_build_object(
        'blueprints', (
            SELECT count(*) FROM content_blueprints
            WHERE workspace_id = p_workspace_id
              AND project_id = p_project_id
        ),
        'masters', (
            SELECT count(*) FROM master_creatives
            WHERE workspace_id = p_workspace_id
              AND project_id = p_project_id
              AND status = 'active'
        ),
        'revisions', (
            SELECT count(*) FROM creative_revisions
            WHERE workspace_id = p_workspace_id
              AND project_id = p_project_id
        ),
        'platform_variants', (
            SELECT count(*) FROM platform_variants
            WHERE workspace_id = p_workspace_id
              AND project_id = p_project_id
        ),
        'account_editions', (
            SELECT count(*) FROM account_editions
            WHERE workspace_id = p_workspace_id
              AND project_id = p_project_id
        )
    ) INTO content_value;

    SELECT COALESCE(
        jsonb_object_agg(state, total),
        '{}'::jsonb
    ) INTO publications_value
    FROM (
        SELECT publication.state, count(*) AS total
        FROM publication_jobs publication
        WHERE publication.workspace_id = p_workspace_id
          AND publication.project_id = p_project_id
        GROUP BY publication.state
    ) grouped;

    WITH current_events AS (
        SELECT DISTINCT ON (COALESCE(event.root_event_id, event.id))
            event.*
        FROM conversion_events event
        WHERE event.workspace_id = p_workspace_id
          AND event.project_id = p_project_id
          AND event.occurred_at >= NOW() - INTERVAL '30 days'
        ORDER BY
            COALESCE(event.root_event_id, event.id),
            event.received_at DESC,
            event.id DESC
    )
    SELECT jsonb_build_object(
        'period_days', 30,
        'total', count(*),
        'by_status', COALESCE((
            SELECT jsonb_object_agg(status, total)
            FROM (
                SELECT status, count(*) AS total
                FROM current_events
                GROUP BY status
            ) grouped
        ), '{}'::jsonb),
        'attribution_unknown', count(*) FILTER (
            WHERE result.attribution_status IS NULL
               OR result.attribution_status = 'attribution_unknown'
        )
    ) INTO conversions_value
    FROM current_events
    LEFT JOIN attribution_results result
      ON result.conversion_event_id = current_events.id;

    SELECT COALESCE(jsonb_object_agg(currency, total), '{}'::jsonb)
    INTO costs_value
    FROM (
        SELECT
            COALESCE(event.base_currency, event.currency) AS currency,
            sum(
                CASE
                    WHEN event.status = 'credited'
                        THEN -COALESCE(event.base_amount, event.amount)
                    ELSE COALESCE(event.base_amount, event.amount)
                END
            ) AS total
        FROM cost_events event
        WHERE event.workspace_id = p_workspace_id
          AND event.project_id = p_project_id
          AND event.event_kind = 'source'
          AND event.status IN ('incurred', 'credited')
          AND event.occurred_at >= NOW() - INTERVAL '30 days'
        GROUP BY COALESCE(event.base_currency, event.currency)
    ) grouped;

    SELECT COALESCE(jsonb_agg(
        to_jsonb(report)
            - 'requested_by_auth_user_id'
            - 'idempotency_key'
            - 'generic_job_id'
        ORDER BY report.created_at DESC
    ), '[]'::jsonb) INTO reports_value
    FROM (
        SELECT * FROM reports
        WHERE workspace_id = p_workspace_id
          AND project_id = p_project_id
        ORDER BY created_at DESC, id DESC
        LIMIT 10
    ) report;

    SELECT to_jsonb(selected) INTO brain_value
    FROM (
        SELECT
            brain.id, brain.version, brain.title, brain.snapshot,
            brain.created_at
        FROM knowledge_snapshots brain
        WHERE brain.workspace_id = p_workspace_id
          AND brain.project_id = p_project_id
          AND brain.snapshot_type = 'project_brain'
        ORDER BY brain.version DESC, brain.id DESC
        LIMIT 1
    ) selected;

    SELECT COALESCE(jsonb_agg(jsonb_build_object(
        'id', alert.id,
        'severity', alert.severity,
        'category', alert.category,
        'message', alert.message,
        'cause', COALESCE(alert.cause, alert.message),
        'recommended_action', COALESCE(
            alert.recommended_action,
            'Review alert details'
        ),
        'status', alert.status,
        'version', alert.version,
        'created_at', alert.created_at
    ) ORDER BY alert.created_at DESC), '[]'::jsonb)
    INTO alerts_value
    FROM alerts alert
    WHERE alert.workspace_id = p_workspace_id
      AND alert.project_id = p_project_id
      AND alert.status IN ('open', 'acknowledged');

    SELECT COALESCE(jsonb_agg(jsonb_build_object(
        'id', health.id,
        'integration_key', health.integration_key,
        'status', health.status,
        'cause', health.cause,
        'recommended_action', health.recommended_action,
        'observed_at', health.observed_at,
        'version', health.version
    ) ORDER BY health.integration_key), '[]'::jsonb)
    INTO integrations_value
    FROM integration_health health
    WHERE health.workspace_id = p_workspace_id
      AND (
        health.project_id = p_project_id
        OR health.project_id IS NULL
      );

    SELECT count(*)::INTEGER INTO current_conversions
    FROM conversion_events event
    WHERE event.workspace_id = p_workspace_id
      AND event.project_id = p_project_id
      AND event.occurred_at >= NOW() - INTERVAL '7 days';
    SELECT count(*)::INTEGER INTO previous_conversions
    FROM conversion_events event
    WHERE event.workspace_id = p_workspace_id
      AND event.project_id = p_project_id
      AND event.occurred_at >= NOW() - INTERVAL '14 days'
      AND event.occurred_at < NOW() - INTERVAL '7 days';

    RETURN QUERY SELECT jsonb_build_object(
        'workspace_id', p_workspace_id,
        'generated_at', NOW(),
        'project', jsonb_build_object(
            'id', selected_project.id,
            'slug', selected_project.slug,
            'name', selected_project.name,
            'description', selected_project.description,
            'status', selected_project.status
        ),
        'policy', policy_value,
        'markets', markets_value,
        'campaigns', campaigns_value,
        'sources', sources_value,
        'accounts', accounts_value,
        'content', content_value,
        'publications', publications_value,
        'conversions', conversions_value,
        'costs', jsonb_build_object(
            'period_days', 30,
            'by_currency', costs_value
        ),
        'reports', reports_value,
        'project_brain', brain_value,
        'alerts', alerts_value,
        'integration_health', integrations_value,
        'trends', jsonb_build_object(
            'conversions_7d', jsonb_build_object(
                'current', current_conversions,
                'previous', previous_conversions,
                'delta', current_conversions - previous_conversions
            )
        )
    );
END
$function$;

DO $rls$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'telegram_contexts', 'telegram_interactions',
        'telegram_confirmations', 'reports', 'report_deliveries',
        'integration_health'
    ] LOOP
        EXECUTE format(
            'ALTER TABLE %I ENABLE ROW LEVEL SECURITY',
            table_name
        );
        EXECUTE format(
            'ALTER TABLE %I FORCE ROW LEVEL SECURITY',
            table_name
        );
    END LOOP;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        DROP POLICY IF EXISTS reports_member_read_v8 ON reports;
        CREATE POLICY reports_member_read_v8
            ON reports FOR SELECT TO authenticated
            USING (is_active_workspace_member(workspace_id));
        DROP POLICY IF EXISTS integration_health_member_read_v8
            ON integration_health;
        CREATE POLICY integration_health_member_read_v8
            ON integration_health FOR SELECT TO authenticated
            USING (is_active_workspace_member(workspace_id));
    END IF;
END
$rls$;

REVOKE ALL ON TABLE
    telegram_contexts, telegram_interactions, telegram_confirmations,
    reports, report_deliveries, integration_health
    FROM PUBLIC;
REVOKE ALL ON FUNCTION prevent_phase8_interaction_mutation() FROM PUBLIC;

DO $permissions$
DECLARE
    role_name TEXT;
    function_signature TEXT;
BEGIN
    FOREACH function_signature IN ARRAY ARRAY[
        'resolve_telegram_identity_v8(BIGINT)',
        'get_telegram_context_v8(BIGINT)',
        'list_telegram_projects_v8(BIGINT)',
        'switch_telegram_context_v8(UUID,UUID,BIGINT,BIGINT,BIGINT,BIGINT,UUID,UUID,TEXT)',
        'record_telegram_interaction_v8(UUID,BIGINT,BIGINT,BIGINT,BIGINT,TEXT,TEXT,TEXT,TEXT,TEXT)',
        'append_telegram_message_v8(UUID,UUID,BIGINT,BIGINT,BIGINT,BIGINT,TEXT,TEXT)',
        'create_telegram_confirmation_v8(UUID,UUID,BIGINT,BIGINT,BIGINT,BIGINT,UUID,TEXT,TEXT,TEXT,INTEGER)',
        'confirm_telegram_action_v8(UUID,UUID,UUID,BIGINT,BIGINT,BIGINT,BIGINT,TEXT,TEXT,TEXT)',
        'open_alert_v8(UUID,UUID,UUID,TEXT,TEXT,TEXT,UUID,TEXT,TEXT,TEXT,TEXT,TEXT,JSONB)',
        'transition_alert_v8(UUID,UUID,UUID,INTEGER,TEXT)',
        'upsert_integration_health_v8(UUID,UUID,UUID,TEXT,TEXT,TEXT,TEXT,JSONB,TEXT)',
        'schedule_report_v8(UUID,UUID,UUID,UUID,UUID,UUID,TEXT,TIMESTAMPTZ,TIMESTAMPTZ,TEXT,TEXT,TEXT,JSONB)',
        'generate_report_v8(UUID,UUID,TEXT)',
        'fail_report_v8(UUID,UUID,UUID,TEXT,TEXT)',
        'claim_report_delivery_v8(TEXT)',
        'complete_report_delivery_v8(UUID,TEXT)',
        'fail_report_delivery_v8(UUID,TEXT)',
        'get_today_v8(UUID,UUID)',
        'get_project_360_v8(UUID,UUID,UUID)'
    ] LOOP
        EXECUTE 'REVOKE ALL ON FUNCTION '
            || function_signature || ' FROM PUBLIC';
    END LOOP;
    FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated']
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
            EXECUTE format(
                'REVOKE ALL ON TABLE '
                'telegram_contexts, telegram_interactions, '
                'telegram_confirmations, reports, report_deliveries, '
                'integration_health FROM %I',
                role_name
            );
            FOREACH function_signature IN ARRAY ARRAY[
                'resolve_telegram_identity_v8(BIGINT)',
                'get_telegram_context_v8(BIGINT)',
                'list_telegram_projects_v8(BIGINT)',
                'switch_telegram_context_v8(UUID,UUID,BIGINT,BIGINT,BIGINT,BIGINT,UUID,UUID,TEXT)',
                'record_telegram_interaction_v8(UUID,BIGINT,BIGINT,BIGINT,BIGINT,TEXT,TEXT,TEXT,TEXT,TEXT)',
                'append_telegram_message_v8(UUID,UUID,BIGINT,BIGINT,BIGINT,BIGINT,TEXT,TEXT)',
                'create_telegram_confirmation_v8(UUID,UUID,BIGINT,BIGINT,BIGINT,BIGINT,UUID,TEXT,TEXT,TEXT,INTEGER)',
                'confirm_telegram_action_v8(UUID,UUID,UUID,BIGINT,BIGINT,BIGINT,BIGINT,TEXT,TEXT,TEXT)',
                'open_alert_v8(UUID,UUID,UUID,TEXT,TEXT,TEXT,UUID,TEXT,TEXT,TEXT,TEXT,TEXT,JSONB)',
                'transition_alert_v8(UUID,UUID,UUID,INTEGER,TEXT)',
                'upsert_integration_health_v8(UUID,UUID,UUID,TEXT,TEXT,TEXT,TEXT,JSONB,TEXT)',
                'schedule_report_v8(UUID,UUID,UUID,UUID,UUID,UUID,TEXT,TIMESTAMPTZ,TIMESTAMPTZ,TEXT,TEXT,TEXT,JSONB)',
                'generate_report_v8(UUID,UUID,TEXT)',
                'fail_report_v8(UUID,UUID,UUID,TEXT,TEXT)',
                'claim_report_delivery_v8(TEXT)',
                'complete_report_delivery_v8(UUID,TEXT)',
                'fail_report_delivery_v8(UUID,TEXT)',
                'get_today_v8(UUID,UUID)',
                'get_project_360_v8(UUID,UUID,UUID)'
            ] LOOP
                EXECUTE format(
                    'REVOKE ALL ON FUNCTION %s FROM %I',
                    function_signature,
                    role_name
                );
            END LOOP;
        END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT SELECT ON TABLE reports, integration_health
            TO authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT ALL ON TABLE
            telegram_contexts, telegram_interactions,
            telegram_confirmations, reports, report_deliveries,
            integration_health
            TO service_role;
        ALTER FUNCTION prevent_phase8_interaction_mutation()
            OWNER TO service_role;
        GRANT EXECUTE ON FUNCTION prevent_phase8_interaction_mutation()
            TO service_role;
        FOREACH function_signature IN ARRAY ARRAY[
            'resolve_telegram_identity_v8(BIGINT)',
            'get_telegram_context_v8(BIGINT)',
            'list_telegram_projects_v8(BIGINT)',
            'switch_telegram_context_v8(UUID,UUID,BIGINT,BIGINT,BIGINT,BIGINT,UUID,UUID,TEXT)',
            'record_telegram_interaction_v8(UUID,BIGINT,BIGINT,BIGINT,BIGINT,TEXT,TEXT,TEXT,TEXT,TEXT)',
            'append_telegram_message_v8(UUID,UUID,BIGINT,BIGINT,BIGINT,BIGINT,TEXT,TEXT)',
            'create_telegram_confirmation_v8(UUID,UUID,BIGINT,BIGINT,BIGINT,BIGINT,UUID,TEXT,TEXT,TEXT,INTEGER)',
            'confirm_telegram_action_v8(UUID,UUID,UUID,BIGINT,BIGINT,BIGINT,BIGINT,TEXT,TEXT,TEXT)',
            'open_alert_v8(UUID,UUID,UUID,TEXT,TEXT,TEXT,UUID,TEXT,TEXT,TEXT,TEXT,TEXT,JSONB)',
            'transition_alert_v8(UUID,UUID,UUID,INTEGER,TEXT)',
            'upsert_integration_health_v8(UUID,UUID,UUID,TEXT,TEXT,TEXT,TEXT,JSONB,TEXT)',
            'schedule_report_v8(UUID,UUID,UUID,UUID,UUID,UUID,TEXT,TIMESTAMPTZ,TIMESTAMPTZ,TEXT,TEXT,TEXT,JSONB)',
            'generate_report_v8(UUID,UUID,TEXT)',
            'fail_report_v8(UUID,UUID,UUID,TEXT,TEXT)',
            'claim_report_delivery_v8(TEXT)',
            'complete_report_delivery_v8(UUID,TEXT)',
            'fail_report_delivery_v8(UUID,TEXT)',
            'get_today_v8(UUID,UUID)',
            'get_project_360_v8(UUID,UUID,UUID)'
        ] LOOP
            EXECUTE 'ALTER FUNCTION ' || function_signature
                || ' OWNER TO service_role';
            EXECUTE 'GRANT EXECUTE ON FUNCTION ' || function_signature
                || ' TO service_role';
        END LOOP;
    END IF;
END
$permissions$;

COMMIT;
