-- Completion Phase C1: canonical conversation runtime and internal action spine.
-- Requires migrations 16-19. This migration does not enable feature flags.
BEGIN;

-- Migration 16/18 used CHAR(3), which rejects the base USDT currency.
-- Widen only the two columns used by the C1 project/action path.
DROP FUNCTION IF EXISTS list_thread_actions_c1(UUID, UUID, INTEGER);

ALTER TABLE campaigns
    DROP CONSTRAINT IF EXISTS campaigns_budget_check;
ALTER TABLE campaigns
    ALTER COLUMN budget_currency TYPE VARCHAR(12)
    USING btrim(budget_currency::TEXT);
ALTER TABLE campaigns
    ADD CONSTRAINT campaigns_budget_check CHECK (
        (budget_minor IS NULL AND budget_currency IS NULL)
        OR (
            budget_minor >= 0
            AND budget_currency ~ '^[A-Z0-9]{3,12}$'
        )
    );

ALTER TABLE action_proposals
    DROP CONSTRAINT IF EXISTS action_proposals_currency_check,
    DROP CONSTRAINT IF EXISTS action_proposals_currency_code_check;
ALTER TABLE action_proposals
    ALTER COLUMN currency TYPE VARCHAR(12)
    USING btrim(currency::TEXT);
ALTER TABLE action_proposals
    ADD CONSTRAINT action_proposals_currency_code_check CHECK (
        currency IS NULL OR currency ~ '^[A-Z0-9]{3,12}$'
    );

ALTER TABLE conversation_messages
    ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE conversation_messages
    DROP CONSTRAINT IF EXISTS conversation_messages_metadata_check;
ALTER TABLE conversation_messages
    ADD CONSTRAINT conversation_messages_metadata_check
    CHECK (jsonb_typeof(metadata) = 'object');

ALTER TABLE action_proposals
    ALTER COLUMN project_id DROP NOT NULL,
    ALTER COLUMN policy_version_id DROP NOT NULL,
    ALTER COLUMN project_policy_id DROP NOT NULL,
    ADD COLUMN IF NOT EXISTS rationale VARCHAR(2000)
        NOT NULL DEFAULT 'Legacy action without an explicit rationale',
    ADD COLUMN IF NOT EXISTS expected_effect VARCHAR(2000)
        NOT NULL DEFAULT 'Legacy action without an explicit expected effect',
    ADD COLUMN IF NOT EXISTS evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS rollback_plan VARCHAR(2000)
        NOT NULL DEFAULT 'Disable ORCHESTRATOR_V3 and reconcile the durable action';

ALTER TABLE action_proposals
    DROP CONSTRAINT IF EXISTS action_proposals_c1_explanation_check;
ALTER TABLE action_proposals
    ADD CONSTRAINT action_proposals_c1_explanation_check CHECK (
        char_length(btrim(rationale)) BETWEEN 1 AND 2000
        AND char_length(btrim(expected_effect)) BETWEEN 1 AND 2000
        AND char_length(btrim(rollback_plan)) BETWEEN 1 AND 2000
        AND jsonb_typeof(evidence) = 'object'
        AND (
            (
                action_type IN ('project.propose', 'project.create')
                AND project_id IS NULL
                AND policy_version_id IS NULL
                AND project_policy_id IS NULL
                AND thread_id IS NOT NULL
            )
            OR (
                action_type NOT IN ('project.propose', 'project.create')
                AND project_id IS NOT NULL
                AND policy_version_id IS NOT NULL
                AND project_policy_id IS NOT NULL
            )
        )
    );

ALTER TABLE action_executions
    ADD COLUMN IF NOT EXISTS attempt_no INTEGER NOT NULL DEFAULT 1;
ALTER TABLE action_executions
    DROP CONSTRAINT IF EXISTS action_executions_job_id_key;
ALTER TABLE action_executions
    DROP CONSTRAINT IF EXISTS action_executions_attempt_check;
ALTER TABLE action_executions
    ADD CONSTRAINT action_executions_attempt_check CHECK (attempt_no > 0);
CREATE UNIQUE INDEX IF NOT EXISTS idx_action_executions_job_attempt
    ON action_executions (job_id, attempt_no);

CREATE OR REPLACE FUNCTION get_conversation_context_c1(
    p_workspace_id UUID,
    p_thread_id UUID
) RETURNS TABLE (
    workspace_id UUID,
    thread_id UUID,
    thread_kind TEXT,
    project_id UUID,
    project_name TEXT,
    policy_version_id UUID,
    knowledge_items INTEGER,
    knowledge_available BOOLEAN,
    uncertainty TEXT[]
)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
    SELECT
        thread.workspace_id,
        thread.id,
        thread.kind::TEXT,
        thread.project_id,
        project.name::TEXT,
        policy.active_version_id,
        0,
        FALSE,
        ARRAY[]::TEXT[]
    FROM conversation_threads thread
    LEFT JOIN projects project
      ON project.id = thread.project_id
     AND project.workspace_id = thread.workspace_id
    LEFT JOIN project_policies policy
      ON policy.project_id = thread.project_id
     AND policy.workspace_id = thread.workspace_id
    WHERE thread.id = p_thread_id
      AND thread.workspace_id = p_workspace_id
      AND thread.status = 'active'
$function$;

CREATE OR REPLACE FUNCTION record_conversation_turn_c1(
    p_user_message_id UUID,
    p_assistant_message_id UUID,
    p_thread_id UUID,
    p_workspace_id UUID,
    p_user_content TEXT,
    p_assistant_content TEXT,
    p_assistant_metadata JSONB,
    p_auth_user_id UUID
) RETURNS TABLE (user_message JSONB, assistant_message JSONB)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_thread conversation_threads%ROWTYPE;
    selected_user conversation_messages%ROWTYPE;
    selected_assistant conversation_messages%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF p_user_message_id = p_assistant_message_id
       OR jsonb_typeof(p_assistant_metadata) <> 'object' THEN
        RAISE EXCEPTION 'conversation turn is invalid';
    END IF;
    SELECT * INTO selected_thread
    FROM conversation_threads
    WHERE id = p_thread_id
      AND workspace_id = p_workspace_id
      AND status = 'active'
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'active conversation thread not found'; END IF;

    SELECT * INTO selected_user FROM conversation_messages
    WHERE id = p_user_message_id;
    IF FOUND THEN
        IF selected_user.workspace_id <> p_workspace_id
           OR selected_user.thread_id <> p_thread_id
           OR selected_user.role <> 'user'
           OR selected_user.content <> btrim(p_user_content)
           OR selected_user.authored_by_auth_user_id <> p_auth_user_id THEN
            RAISE EXCEPTION 'user message idempotency conflict';
        END IF;
    ELSE
        INSERT INTO conversation_messages (
            id, workspace_id, thread_id, role, content, metadata,
            authored_by_auth_user_id
        ) VALUES (
            p_user_message_id, p_workspace_id, p_thread_id, 'user',
            btrim(p_user_content), '{}'::jsonb, p_auth_user_id
        ) RETURNING * INTO selected_user;
    END IF;

    SELECT * INTO selected_assistant FROM conversation_messages
    WHERE id = p_assistant_message_id;
    IF FOUND THEN
        IF selected_assistant.workspace_id <> p_workspace_id
           OR selected_assistant.thread_id <> p_thread_id
           OR selected_assistant.role <> 'assistant'
           OR selected_assistant.content <> btrim(p_assistant_content)
           OR selected_assistant.metadata <> p_assistant_metadata THEN
            RAISE EXCEPTION 'assistant message idempotency conflict';
        END IF;
    ELSE
        INSERT INTO conversation_messages (
            id, workspace_id, thread_id, role, content, metadata,
            authored_by_auth_user_id
        ) VALUES (
            p_assistant_message_id, p_workspace_id, p_thread_id, 'assistant',
            btrim(p_assistant_content), p_assistant_metadata, p_auth_user_id
        ) RETURNING * INTO selected_assistant;
    END IF;

    UPDATE conversation_threads SET updated_at = NOW()
    WHERE id = p_thread_id;
    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        p_workspace_id, selected_thread.project_id, 'conversation.turn_recorded',
        'user', p_auth_user_id::TEXT, 'Conversation turn recorded atomically',
        jsonb_build_object(
            'thread_id', p_thread_id,
            'user_message_id', p_user_message_id,
            'assistant_message_id', p_assistant_message_id
        )
    );
    RETURN QUERY SELECT to_jsonb(selected_user), to_jsonb(selected_assistant);
END
$function$;

CREATE OR REPLACE FUNCTION list_thread_actions_c1(
    p_workspace_id UUID,
    p_thread_id UUID,
    p_limit INTEGER DEFAULT 100
) RETURNS TABLE (
    id UUID,
    workspace_id UUID,
    project_id UUID,
    thread_id UUID,
    policy_version_id UUID,
    action_domain VARCHAR,
    action_type VARCHAR,
    intent VARCHAR,
    rationale VARCHAR,
    expected_effect VARCHAR,
    payload JSONB,
    estimated_cost_minor BIGINT,
    currency VARCHAR(12),
    risk_score SMALLINT,
    autonomy_level VARCHAR,
    status VARCHAR,
    policy_decision JSONB,
    evidence JSONB,
    rollback_plan VARCHAR,
    latest_result JSONB,
    latest_error_summary VARCHAR,
    created_by_auth_user_id UUID,
    created_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ
)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
    SELECT
        action.id, action.workspace_id, action.project_id, action.thread_id,
        action.policy_version_id, action.action_domain, action.action_type,
        action.intent, action.rationale, action.expected_effect, action.payload,
        action.estimated_cost_minor, action.currency, action.risk_score,
        action.autonomy_level, action.status, action.policy_decision,
        action.evidence, action.rollback_plan, execution.result,
        execution.error_summary, action.created_by_auth_user_id,
        action.created_at, action.updated_at
    FROM action_proposals action
    LEFT JOIN LATERAL (
        SELECT item.result, item.error_summary
        FROM action_executions item
        WHERE item.action_proposal_id = action.id
        ORDER BY item.attempt_no DESC, item.started_at DESC
        LIMIT 1
    ) execution ON TRUE
    WHERE action.workspace_id = p_workspace_id
      AND action.thread_id = p_thread_id
    ORDER BY action.created_at DESC, action.id DESC
    LIMIT LEAST(GREATEST(p_limit, 1), 100)
$function$;

CREATE OR REPLACE FUNCTION enqueue_action_job_c1(
    p_action action_proposals,
    p_job_id UUID,
    p_idempotency_key TEXT
) RETURNS VOID
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
BEGIN
    INSERT INTO jobs (
        id, workspace_id, project_id, action_proposal_id, job_type,
        handler_version, payload, status, priority, idempotency_key,
        concurrency_key, timeout_seconds, max_attempts
    ) VALUES (
        p_job_id, p_action.workspace_id, p_action.project_id, p_action.id,
        'orchestrator.action', 2,
        jsonb_build_object(
            'action_id', p_action.id,
            'action_type', p_action.action_type,
            'action_domain', p_action.action_domain,
            'policy_version_id', p_action.policy_version_id,
            'created_by_auth_user_id', p_action.created_by_auth_user_id,
            'payload', p_action.payload
        ),
        'queued', 60, p_idempotency_key,
        p_action.workspace_id::TEXT || ':orchestrator:' || p_action.action_domain,
        900, 5
    ) ON CONFLICT (workspace_id, job_type, idempotency_key) DO NOTHING;
END
$function$;

CREATE OR REPLACE FUNCTION propose_action_c1(
    p_action_id UUID,
    p_job_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_thread_id UUID,
    p_action_domain TEXT,
    p_action_type TEXT,
    p_intent TEXT,
    p_rationale TEXT,
    p_expected_effect TEXT,
    p_payload JSONB,
    p_estimated_cost_minor BIGINT,
    p_currency TEXT,
    p_risk_score INTEGER,
    p_evidence JSONB,
    p_rollback_plan TEXT,
    p_auth_user_id UUID,
    p_idempotency_key TEXT
) RETURNS SETOF action_proposals
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_thread conversation_threads%ROWTYPE;
    selected_policy project_policies%ROWTYPE;
    selected_version policy_versions%ROWTYPE;
    selected_action action_proposals%ROWTYPE;
    autonomy TEXT := 'L0_ADVISORY';
    decision_status TEXT;
    decision_reason TEXT;
    threshold BIGINT;
    budget_limit BIGINT;
    budget_scale SMALLINT := 0;
    budget_currency TEXT;
    estimated_cost_scale SMALLINT := COALESCE(
        NULLIF(p_evidence->>'estimated_cost_scale', '')::SMALLINT, 0
    );
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(p_evidence) <> 'object' THEN
        RAISE EXCEPTION 'action payload and evidence must be objects';
    END IF;
    IF p_currency IS NOT NULL
       AND p_currency !~ '^[A-Z0-9]{3,12}$' THEN
        RAISE EXCEPTION 'unsupported C1 currency';
    END IF;
    IF p_estimated_cost_minor > 0 AND p_currency IS NULL THEN
        RAISE EXCEPTION 'currency is required for a non-zero estimate';
    END IF;
    SELECT * INTO selected_thread FROM conversation_threads
    WHERE id = p_thread_id AND workspace_id = p_workspace_id
      AND status = 'active';
    IF NOT FOUND THEN RAISE EXCEPTION 'active action thread not found'; END IF;

    IF p_action_type IN ('project.propose', 'project.create') THEN
        IF p_project_id IS NOT NULL OR selected_thread.kind <> 'strategy_lab' THEN
            RAISE EXCEPTION 'workspace project action requires Strategy Lab';
        END IF;
        autonomy := 'L0_ADVISORY';
        IF p_action_type = 'project.propose' THEN
            decision_status := 'evaluated';
            decision_reason := 'proposal_only';
        ELSE
            decision_status := 'needs_approval';
            decision_reason := 'project_creation_requires_approval';
        END IF;
    ELSE
        IF p_project_id IS NULL
           OR selected_thread.kind <> 'project'
           OR selected_thread.project_id <> p_project_id THEN
            RAISE EXCEPTION 'action requires a matching Project Thread';
        END IF;
        SELECT * INTO selected_policy FROM project_policies
        WHERE workspace_id = p_workspace_id AND project_id = p_project_id;
        IF NOT FOUND OR selected_policy.active_version_id IS NULL THEN
            RAISE EXCEPTION 'active project policy not found';
        END IF;
        SELECT * INTO selected_version FROM policy_versions
        WHERE id = selected_policy.active_version_id;
        autonomy := COALESCE(
            selected_version.content->'autonomy_levels'->>p_action_domain,
            'L0_ADVISORY'
        );
        threshold := NULLIF(
            selected_version.content->>'expensive_action_threshold_minor', ''
        )::BIGINT;
        budget_limit := NULLIF(
            selected_version.content->'budget_envelope'->>'limit_minor', ''
        )::BIGINT;
        budget_currency :=
            selected_version.content->'budget_envelope'->>'currency';
        budget_scale := COALESCE(
            NULLIF(selected_version.content->'budget_envelope'->>'scale', '')::SMALLINT,
            0
        );
        IF selected_version.content->'prohibited_actions' ? p_action_type THEN
            decision_status := 'blocked';
            decision_reason := 'action_is_prohibited';
        ELSIF budget_limit IS NOT NULL
              AND p_estimated_cost_minor > 0
              AND p_currency IS DISTINCT FROM budget_currency THEN
            decision_status := 'needs_approval';
            decision_reason := 'mixed_currency_requires_exchange_rate';
        ELSIF budget_limit IS NOT NULL
              AND p_estimated_cost_minor::NUMERIC
                    * power(10::NUMERIC, budget_scale)
                    > budget_limit::NUMERIC
                    * power(10::NUMERIC, estimated_cost_scale) THEN
            decision_status := 'blocked';
            decision_reason := 'budget_exceeded';
        ELSIF autonomy = 'L0_ADVISORY' THEN
            decision_status := 'blocked';
            decision_reason := 'advisory_only';
        ELSIF p_risk_score >= 80 THEN
            decision_status := 'needs_approval';
            decision_reason := 'high_risk_requires_approval';
        ELSIF threshold IS NOT NULL
              AND p_estimated_cost_minor > threshold THEN
            decision_status := 'needs_approval';
            decision_reason := 'expensive_action_requires_approval';
        ELSIF COALESCE(
            (p_evidence->>'requires_explicit_approval')::BOOLEAN,
            FALSE
        ) THEN
            decision_status := 'needs_approval';
            decision_reason := 'dialogue_requires_explicit_approval';
        ELSIF autonomy = 'L1_APPROVED_RUNBOOK'
              AND selected_version.content->'approved_runbooks'
                    ? p_action_type THEN
            decision_status := 'queued';
            decision_reason := 'explicitly_approved_l1_runbook';
        ELSIF autonomy IN ('L1_APPROVED_RUNBOOK', 'L2_BOUNDED_AUTONOMY',
                           'L3_EMERGENCY_CONTROL') THEN
            decision_status := 'needs_approval';
            decision_reason := 'explicit_approval_required';
        ELSE
            decision_status := 'blocked';
            decision_reason := 'unknown_autonomy_level';
        END IF;
    END IF;

    INSERT INTO action_proposals (
        id, workspace_id, project_id, thread_id, policy_version_id,
        project_policy_id, action_domain, action_type, intent, rationale,
        expected_effect, payload, estimated_cost_minor, currency, risk_score,
        autonomy_level, status, policy_decision, evidence, rollback_plan,
        created_by_auth_user_id
    ) VALUES (
        p_action_id, p_workspace_id, p_project_id, p_thread_id,
        selected_version.id, selected_policy.id, p_action_domain, p_action_type,
        btrim(p_intent), btrim(p_rationale), btrim(p_expected_effect), p_payload,
        p_estimated_cost_minor, p_currency, p_risk_score, autonomy,
        decision_status,
        jsonb_build_object(
            'allowed', decision_status = 'queued',
            'reason', decision_reason,
            'policy_version', selected_version.version,
            'autonomy_level', autonomy,
            'estimated_cost_minor', p_estimated_cost_minor,
            'estimated_cost_scale', estimated_cost_scale,
            'currency', p_currency,
            'budget_currency', budget_currency,
            'risk_score', p_risk_score
        ),
        p_evidence, btrim(p_rollback_plan), p_auth_user_id
    ) ON CONFLICT (id) DO NOTHING
    RETURNING * INTO selected_action;

    IF NOT FOUND THEN
        SELECT * INTO selected_action FROM action_proposals
        WHERE id = p_action_id;
        IF selected_action.workspace_id <> p_workspace_id
           OR selected_action.created_by_auth_user_id <> p_auth_user_id
           OR selected_action.action_type <> p_action_type
           OR selected_action.payload <> p_payload THEN
            RAISE EXCEPTION 'action idempotency conflict';
        END IF;
    ELSE
        INSERT INTO audit_events (
            workspace_id, project_id, action_proposal_id, event_type,
            actor_type, actor_id, explanation, metadata
        ) VALUES (
            p_workspace_id, p_project_id, p_action_id, 'action.policy_checked',
            'policy', COALESCE(selected_version.id::TEXT, 'workspace-policy'),
            decision_reason, selected_action.policy_decision
        );
        IF decision_status = 'queued' THEN
            PERFORM enqueue_action_job_c1(
                selected_action, p_job_id, p_idempotency_key
            );
        END IF;
    END IF;
    RETURN NEXT selected_action;
END
$function$;

CREATE OR REPLACE FUNCTION decide_action_c1(
    p_action_id UUID,
    p_job_id UUID,
    p_approval_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_decision TEXT,
    p_reason TEXT,
    p_expected_status TEXT,
    p_idempotency_key TEXT
) RETURNS SETOF action_proposals
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_action action_proposals%ROWTYPE;
    existing_approval approvals%ROWTYPE;
    selected_role TEXT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    SELECT * INTO selected_action FROM action_proposals
    WHERE id = p_action_id AND workspace_id = p_workspace_id FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'action not found'; END IF;
    SELECT role_key INTO selected_role
    FROM workspace_members
    WHERE workspace_id = p_workspace_id
      AND auth_user_id = p_auth_user_id
      AND status = 'active';
    IF selected_role NOT IN ('owner', 'admin') THEN
        RAISE EXCEPTION 'final decision requires owner or admin';
    END IF;
    IF (
        selected_action.risk_score >= 80
        OR selected_action.autonomy_level = 'L3_EMERGENCY_CONTROL'
        OR selected_action.action_type IN (
            'project.create', 'policy.activate', 'project.resume'
        )
    ) AND selected_role <> 'owner' THEN
        RAISE EXCEPTION 'action requires owner decision';
    END IF;
    SELECT * INTO existing_approval FROM approvals WHERE id = p_approval_id;
    IF FOUND THEN
        IF existing_approval.action_proposal_id <> p_action_id
           OR existing_approval.decision <> p_decision
           OR existing_approval.reason <> btrim(p_reason)
           OR existing_approval.decided_by_auth_user_id <> p_auth_user_id THEN
            RAISE EXCEPTION 'approval idempotency conflict';
        END IF;
        RETURN NEXT selected_action;
        RETURN;
    END IF;
    IF selected_action.status <> p_expected_status THEN
        RAISE EXCEPTION 'action status changed';
    END IF;
    IF p_decision NOT IN ('approved', 'rejected') THEN
        RAISE EXCEPTION 'approval decision is invalid';
    END IF;
    INSERT INTO approvals (
        id, workspace_id, action_proposal_id, decision, reason,
        decided_by_auth_user_id
    ) VALUES (
        p_approval_id, p_workspace_id, p_action_id, p_decision,
        btrim(p_reason), p_auth_user_id
    );
    UPDATE action_proposals SET
        status = CASE WHEN p_decision = 'approved' THEN 'queued' ELSE 'rejected' END,
        updated_at = NOW(),
        completed_at = CASE WHEN p_decision = 'rejected' THEN NOW() ELSE NULL END
    WHERE id = p_action_id RETURNING * INTO selected_action;
    INSERT INTO audit_events (
        workspace_id, project_id, action_proposal_id, event_type,
        actor_type, actor_id, explanation, metadata
    ) VALUES (
        p_workspace_id, selected_action.project_id, p_action_id,
        'action.' || p_decision, 'user', p_auth_user_id::TEXT, btrim(p_reason),
        jsonb_build_object('approval_id', p_approval_id)
    );
    IF p_decision = 'approved' THEN
        PERFORM enqueue_action_job_c1(
            selected_action, p_job_id, p_idempotency_key
        );
    END IF;
    RETURN NEXT selected_action;
END
$function$;

CREATE OR REPLACE FUNCTION set_orchestrator_pause_c1(
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_paused BOOLEAN,
    p_reason TEXT
) RETURNS SETOF orchestrator_control_state
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_role TEXT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    SELECT role_key INTO selected_role
    FROM workspace_members
    WHERE workspace_id = p_workspace_id
      AND auth_user_id = p_auth_user_id
      AND status = 'active';
    IF NOT p_paused AND selected_role <> 'owner' THEN
        RAISE EXCEPTION 'only owner can resume orchestrator';
    END IF;
    RETURN QUERY SELECT * FROM set_orchestrator_pause_v3(
        p_workspace_id, p_auth_user_id, p_paused, p_reason
    );
END
$function$;

CREATE OR REPLACE FUNCTION create_telegram_confirmation_c1(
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
    IF NOT FOUND OR selected_context.thread_id IS NULL THEN
        RAISE EXCEPTION 'telegram conversation context is required';
    END IF;
    PERFORM assert_workspace_write_access_v2(
        selected_context.workspace_id, resolved
    );
    SELECT * INTO selected_action FROM action_proposals
    WHERE id = p_action_id
      AND workspace_id = selected_context.workspace_id
      AND project_id IS NOT DISTINCT FROM selected_context.project_id
      AND thread_id = selected_context.thread_id
    FOR UPDATE;
    IF NOT FOUND OR selected_action.status <> 'needs_approval' THEN
        RAISE EXCEPTION 'action is not awaiting approval in current context';
    END IF;
    target_value := 'workspace=' || selected_context.workspace_id::TEXT
        || ';project=' || COALESCE(selected_context.project_id::TEXT, 'none')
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
        target_value, NOW() + make_interval(secs => p_ttl_seconds)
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
        'Explicit confirmation required before C1 action'
    );
    RETURN QUERY SELECT jsonb_build_object(
        'duplicate', FALSE,
        'confirmation_id', p_confirmation_id,
        'workspace_id', selected_context.workspace_id,
        'project_id', selected_context.project_id,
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

CREATE OR REPLACE FUNCTION confirm_telegram_action_c1(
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
    selected_role TEXT;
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
       OR selected_context.project_id IS DISTINCT FROM
            selected_confirmation.project_id
       OR selected_context.context_version <> selected_confirmation.context_version
       OR selected_context.auth_user_id <> selected_confirmation.auth_user_id THEN
        reason_value := 'context_changed';
    ELSE
        SELECT * INTO selected_action FROM action_proposals
        WHERE id = selected_confirmation.action_proposal_id;
        SELECT role_key INTO selected_role FROM workspace_members
        WHERE workspace_id = selected_confirmation.workspace_id
          AND auth_user_id = resolved
          AND status = 'active';
        IF selected_role NOT IN ('owner', 'admin') THEN
            reason_value := 'final_decision_role_denied';
        ELSIF (
            selected_action.risk_score >= 80
            OR selected_action.autonomy_level = 'L3_EMERGENCY_CONTROL'
            OR selected_action.action_type IN (
                'project.create', 'policy.activate', 'project.resume'
            )
        ) AND selected_role <> 'owner' THEN
            reason_value := 'owner_decision_required';
        ELSE
            SELECT * INTO selected_action FROM decide_action_c1(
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
        CASE WHEN selected_confirmation.id IS NULL THEN NULL
             ELSE 'action=' || selected_confirmation.action_proposal_id::TEXT END,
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

CREATE OR REPLACE FUNCTION claim_orchestrator_action_c1(
    p_worker_id TEXT,
    p_lease_seconds INTEGER DEFAULT 60
) RETURNS SETOF jobs
LANGUAGE plpgsql SECURITY DEFINER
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
    UPDATE action_executions execution SET
        status = 'failed',
        error_summary = 'Worker lease expired; durable retry scheduled',
        completed_at = NOW()
    FROM jobs job
    WHERE execution.job_id = job.id
      AND execution.status = 'running'
      AND job.status IN ('queued', 'retry_wait', 'dead_letter', 'failed');
    UPDATE action_proposals action SET
        status = CASE
            WHEN job.status IN ('dead_letter', 'failed') THEN 'failed'
            ELSE 'queued'
        END,
        updated_at = NOW(),
        completed_at = CASE
            WHEN job.status IN ('dead_letter', 'failed') THEN NOW()
            ELSE NULL
        END
    FROM jobs job
    WHERE job.action_proposal_id = action.id
      AND action.status = 'running'
      AND job.status IN ('queued', 'retry_wait', 'dead_letter', 'failed');

    SELECT job.* INTO selected_job FROM jobs job
    JOIN action_proposals action ON action.id = job.action_proposal_id
    LEFT JOIN orchestrator_control_state control
      ON control.workspace_id = job.workspace_id
    WHERE job.job_type = 'orchestrator.action'
      AND job.status IN ('scheduled', 'queued', 'retry_wait')
      AND job.available_at <= NOW()
      AND job.attempts_count < job.max_attempts
      AND COALESCE(control.paused, FALSE) = FALSE
      AND action.status = 'queued'
      AND NOT EXISTS (
          SELECT 1 FROM jobs running
          WHERE running.workspace_id = job.workspace_id
            AND running.concurrency_key = job.concurrency_key
            AND running.status = 'running'
      )
    ORDER BY job.priority DESC, job.available_at, job.created_at, job.id
    LIMIT 1 FOR UPDATE OF job SKIP LOCKED;
    IF NOT FOUND THEN RETURN; END IF;
    BEGIN
        UPDATE jobs SET
            status = 'running',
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
        WHERE id = selected_job.id RETURNING * INTO selected_job;
    EXCEPTION WHEN unique_violation THEN RETURN;
    END;
    INSERT INTO job_attempts (
        id, workspace_id, job_id, attempt_no, worker_id, lease_token
    ) VALUES (
        gen_random_uuid(), selected_job.workspace_id, selected_job.id,
        selected_job.attempts_count, p_worker_id, new_lease_token
    );
    RETURN NEXT selected_job;
END
$function$;

CREATE OR REPLACE FUNCTION start_action_execution_c1(
    p_action_id UUID,
    p_execution_id UUID,
    p_job_id UUID,
    p_worker_id TEXT,
    p_attempt_no INTEGER
) RETURNS SETOF action_executions
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_action action_proposals%ROWTYPE;
    selected_execution action_executions%ROWTYPE;
BEGIN
    SELECT * INTO selected_action FROM action_proposals
    WHERE id = p_action_id AND status = 'queued' FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'queued action not found'; END IF;
    SELECT * INTO selected_execution FROM action_executions
    WHERE job_id = p_job_id AND attempt_no = p_attempt_no;
    IF FOUND THEN
        IF selected_execution.action_proposal_id <> p_action_id
           OR selected_execution.worker_id <> p_worker_id THEN
            RAISE EXCEPTION 'execution attempt idempotency conflict';
        END IF;
        RETURN NEXT selected_execution;
        RETURN;
    END IF;
    UPDATE action_proposals SET status = 'running', updated_at = NOW()
    WHERE id = p_action_id;
    INSERT INTO action_executions (
        id, workspace_id, action_proposal_id, job_id, worker_id, attempt_no
    ) VALUES (
        p_execution_id, selected_action.workspace_id, p_action_id, p_job_id,
        p_worker_id, p_attempt_no
    ) RETURNING * INTO selected_execution;
    INSERT INTO audit_events (
        workspace_id, project_id, action_proposal_id, event_type,
        actor_type, actor_id, explanation, metadata
    ) VALUES (
        selected_action.workspace_id, selected_action.project_id, p_action_id,
        'action.started', 'worker', p_worker_id,
        'Approved internal action execution started',
        jsonb_build_object(
            'job_id', p_job_id,
            'execution_id', p_execution_id,
            'attempt_no', p_attempt_no
        )
    );
    RETURN NEXT selected_execution;
END
$function$;

CREATE OR REPLACE FUNCTION create_project_from_action_c1(
    p_action_id UUID
) RETURNS TABLE (
    project_id UUID,
    market_id UUID,
    source_id UUID,
    offer_id UUID,
    campaign_id UUID,
    policy_version_id UUID,
    brain_snapshot_id UUID,
    status TEXT,
    external_side_effects BOOLEAN
)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_action action_proposals%ROWTYPE;
    ids JSONB;
    project_payload JSONB;
    market_payload JSONB;
    source_payload JSONB;
    offer_payload JSONB;
    campaign_payload JSONB;
    created_project_id UUID;
    created_market_id UUID;
    created_source_id UUID;
    created_offer_id UUID;
    created_campaign_id UUID;
    created_policy_version_id UUID;
    created_brain_snapshot_id UUID;
BEGIN
    SELECT * INTO selected_action FROM action_proposals
    WHERE id = p_action_id FOR UPDATE;
    IF NOT FOUND OR selected_action.action_type <> 'project.create'
       OR selected_action.status <> 'running'
       OR selected_action.project_id IS NOT NULL THEN
        RAISE EXCEPTION 'running workspace project creation action not found';
    END IF;
    ids := selected_action.payload->'resource_ids';
    project_payload := selected_action.payload->'project';
    market_payload := selected_action.payload->'market';
    source_payload := selected_action.payload->'source';
    offer_payload := selected_action.payload->'offer';
    campaign_payload := selected_action.payload->'campaign';
    IF selected_action.payload->>'schema_version' <> '1'
       OR jsonb_typeof(ids) <> 'object' THEN
        RAISE EXCEPTION 'project bootstrap payload is invalid';
    END IF;
    created_project_id := (ids->>'project_id')::UUID;
    created_market_id := (ids->>'market_id')::UUID;
    created_source_id := (ids->>'source_id')::UUID;
    created_offer_id := (ids->>'offer_id')::UUID;
    created_campaign_id := (ids->>'campaign_id')::UUID;
    created_policy_version_id := (ids->>'policy_version_id')::UUID;
    created_brain_snapshot_id := (ids->>'brain_snapshot_id')::UUID;

    PERFORM create_project_v2(
        created_project_id,
        selected_action.workspace_id,
        (ids->>'policy_id')::UUID,
        created_policy_version_id,
        selected_action.created_by_auth_user_id,
        project_payload->>'slug',
        project_payload->>'name',
        project_payload->>'description',
        selected_action.payload->'initial_policy',
        selected_action.payload->>'policy_reason'
    );
    INSERT INTO markets (
        id, workspace_id, project_id, name, geo_country_codes, languages,
        timezone, local_policy
    ) VALUES (
        created_market_id, selected_action.workspace_id, created_project_id,
        market_payload->>'name',
        ARRAY(SELECT jsonb_array_elements_text(
            market_payload->'geo_country_codes'
        )),
        ARRAY(SELECT jsonb_array_elements_text(market_payload->'languages')),
        market_payload->>'timezone',
        COALESCE(market_payload->'local_policy', '{}'::jsonb)
    ) ON CONFLICT (id) DO NOTHING;
    INSERT INTO sources (
        id, workspace_id, project_id, source_type, name, external_ref,
        configuration
    ) VALUES (
        created_source_id, selected_action.workspace_id, created_project_id,
        source_payload->>'source_type', source_payload->>'name',
        source_payload->>'external_ref',
        COALESCE(source_payload->'configuration', '{}'::jsonb)
    ) ON CONFLICT (id) DO NOTHING;
    INSERT INTO offers (
        id, workspace_id, project_id, source_id, name, external_ref,
        destination_url, terms
    ) VALUES (
        created_offer_id, selected_action.workspace_id, created_project_id,
        created_source_id, offer_payload->>'name',
        offer_payload->>'external_ref', offer_payload->>'destination_url',
        COALESCE(offer_payload->'terms', '{}'::jsonb)
    ) ON CONFLICT (id) DO NOTHING;
    INSERT INTO campaigns (
        id, workspace_id, project_id, market_id, source_id, offer_id,
        monetization_model_key, name, objective, primary_conversion_key,
        conversion_schema, budget_minor, budget_currency, starts_at, ends_at
    ) VALUES (
        created_campaign_id, selected_action.workspace_id, created_project_id,
        created_market_id, created_source_id, created_offer_id,
        campaign_payload->>'monetization_model_key', campaign_payload->>'name',
        campaign_payload->>'objective',
        campaign_payload->>'primary_conversion_key',
        campaign_payload->'conversion_schema',
        (campaign_payload->>'budget_minor')::BIGINT,
        campaign_payload->>'budget_currency',
        (campaign_payload->>'starts_at')::TIMESTAMPTZ,
        (campaign_payload->>'ends_at')::TIMESTAMPTZ
    ) ON CONFLICT (id) DO NOTHING;
    PERFORM bootstrap_project_brain_v4(
        created_brain_snapshot_id,
        selected_action.workspace_id,
        created_project_id,
        selected_action.created_by_auth_user_id
    );
    INSERT INTO audit_events (
        workspace_id, project_id, action_proposal_id, event_type,
        actor_type, actor_id, explanation, metadata
    ) VALUES (
        selected_action.workspace_id, created_project_id, selected_action.id,
        'project.bootstrap_created', 'worker', 'orchestrator-c1',
        'Project, policy, market, source, offer and campaign created atomically',
        jsonb_build_object(
            'market_id', created_market_id,
            'source_id', created_source_id,
            'offer_id', created_offer_id,
            'campaign_id', created_campaign_id,
            'policy_version_id', created_policy_version_id,
            'brain_snapshot_id', created_brain_snapshot_id,
            'external_side_effects', FALSE
        )
    );
    RETURN QUERY SELECT
        created_project_id, created_market_id, created_source_id,
        created_offer_id, created_campaign_id, created_policy_version_id,
        created_brain_snapshot_id, 'draft'::TEXT, FALSE;
END
$function$;

CREATE OR REPLACE FUNCTION activate_policy_from_action_c1(
    p_action_id UUID
) RETURNS TABLE (
    project_id UUID,
    policy_version_id UUID,
    version INTEGER,
    external_side_effects BOOLEAN
)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_action action_proposals%ROWTYPE;
    selected_version policy_versions%ROWTYPE;
BEGIN
    SELECT * INTO selected_action FROM action_proposals action
    WHERE action.id = p_action_id
      AND action.action_type = 'policy.activate'
      AND action.status = 'running' FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'running policy activation not found'; END IF;
    SELECT * INTO selected_version FROM append_project_policy_v2(
        (selected_action.payload->>'policy_version_id')::UUID,
        selected_action.workspace_id,
        selected_action.project_id,
        selected_action.created_by_auth_user_id,
        selected_action.payload->'content',
        selected_action.payload->>'reason',
        COALESCE(
            (selected_action.payload->>'applies_to_existing_actions')::BOOLEAN,
            FALSE
        )
    );
    RETURN QUERY SELECT
        selected_action.project_id, selected_version.id,
        selected_version.version, FALSE;
END
$function$;

CREATE OR REPLACE FUNCTION set_project_status_from_action_c1(
    p_action_id UUID,
    p_target_status TEXT
) RETURNS TABLE (
    project_id UUID,
    previous_status TEXT,
    status TEXT,
    external_side_effects BOOLEAN
)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_action action_proposals%ROWTYPE;
    selected_project projects%ROWTYPE;
    old_status TEXT;
BEGIN
    SELECT * INTO selected_action FROM action_proposals action
    WHERE action.id = p_action_id AND action.status = 'running' FOR UPDATE;
    IF NOT FOUND
       OR (selected_action.action_type = 'project.pause'
           AND p_target_status <> 'paused')
       OR (selected_action.action_type = 'project.resume'
           AND p_target_status <> 'active')
       OR selected_action.action_type NOT IN ('project.pause', 'project.resume') THEN
        RAISE EXCEPTION 'project status action is invalid';
    END IF;
    SELECT * INTO selected_project FROM projects
    WHERE id = selected_action.project_id
      AND workspace_id = selected_action.workspace_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'project not found'; END IF;
    old_status := selected_project.status;
    UPDATE projects SET status = p_target_status, updated_at = NOW()
    WHERE id = selected_project.id;
    INSERT INTO audit_events (
        workspace_id, project_id, action_proposal_id, event_type,
        actor_type, actor_id, explanation, metadata
    ) VALUES (
        selected_action.workspace_id, selected_project.id, selected_action.id,
        'project.status_changed', 'worker', 'orchestrator-c1',
        'Project status changed by approved internal action',
        jsonb_build_object(
            'previous_status', old_status,
            'status', p_target_status,
            'external_side_effects', FALSE
        )
    );
    RETURN QUERY SELECT
        selected_project.id, old_status, p_target_status, FALSE;
END
$function$;

DO $function_owners$
DECLARE
    signature TEXT;
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        FOREACH signature IN ARRAY ARRAY[
            'get_conversation_context_c1(UUID, UUID)',
            'record_conversation_turn_c1(UUID, UUID, UUID, UUID, TEXT, TEXT, JSONB, UUID)',
            'list_thread_actions_c1(UUID, UUID, INTEGER)',
            'enqueue_action_job_c1(action_proposals, UUID, TEXT)',
            'propose_action_c1(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, JSONB, BIGINT, TEXT, INTEGER, JSONB, TEXT, UUID, TEXT)',
            'decide_action_c1(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT)',
            'set_orchestrator_pause_c1(UUID, UUID, BOOLEAN, TEXT)',
            'create_telegram_confirmation_c1(UUID, UUID, BIGINT, BIGINT, BIGINT, BIGINT, UUID, TEXT, TEXT, TEXT, INTEGER)',
            'confirm_telegram_action_c1(UUID, UUID, UUID, BIGINT, BIGINT, BIGINT, BIGINT, TEXT, TEXT, TEXT)',
            'claim_orchestrator_action_c1(TEXT, INTEGER)',
            'start_action_execution_c1(UUID, UUID, UUID, TEXT, INTEGER)',
            'create_project_from_action_c1(UUID)',
            'activate_policy_from_action_c1(UUID)',
            'set_project_status_from_action_c1(UUID, TEXT)'
        ] LOOP
            EXECUTE 'GRANT EXECUTE ON FUNCTION ' || signature || ' TO service_role';
        END LOOP;
    END IF;
END
$function_owners$;

REVOKE ALL ON FUNCTION get_conversation_context_c1(UUID, UUID) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_conversation_turn_c1(
    UUID, UUID, UUID, UUID, TEXT, TEXT, JSONB, UUID
) FROM PUBLIC;
REVOKE ALL ON FUNCTION list_thread_actions_c1(UUID, UUID, INTEGER) FROM PUBLIC;
REVOKE ALL ON FUNCTION enqueue_action_job_c1(
    action_proposals, UUID, TEXT
) FROM PUBLIC;
REVOKE ALL ON FUNCTION propose_action_c1(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, JSONB,
    BIGINT, TEXT, INTEGER, JSONB, TEXT, UUID, TEXT
) FROM PUBLIC;
REVOKE ALL ON FUNCTION decide_action_c1(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT
) FROM PUBLIC;
REVOKE ALL ON FUNCTION set_orchestrator_pause_c1(
    UUID, UUID, BOOLEAN, TEXT
) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_telegram_confirmation_c1(
    UUID, UUID, BIGINT, BIGINT, BIGINT, BIGINT, UUID, TEXT, TEXT, TEXT, INTEGER
) FROM PUBLIC;
REVOKE ALL ON FUNCTION confirm_telegram_action_c1(
    UUID, UUID, UUID, BIGINT, BIGINT, BIGINT, BIGINT, TEXT, TEXT, TEXT
) FROM PUBLIC;
REVOKE ALL ON FUNCTION claim_orchestrator_action_c1(
    TEXT, INTEGER
) FROM PUBLIC;
REVOKE ALL ON FUNCTION start_action_execution_c1(
    UUID, UUID, UUID, TEXT, INTEGER
) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_project_from_action_c1(UUID) FROM PUBLIC;
REVOKE ALL ON FUNCTION activate_policy_from_action_c1(UUID) FROM PUBLIC;
REVOKE ALL ON FUNCTION set_project_status_from_action_c1(UUID, TEXT) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION get_conversation_context_c1(
    UUID, UUID
) TO service_role;
GRANT EXECUTE ON FUNCTION record_conversation_turn_c1(
    UUID, UUID, UUID, UUID, TEXT, TEXT, JSONB, UUID
) TO service_role;
GRANT EXECUTE ON FUNCTION list_thread_actions_c1(
    UUID, UUID, INTEGER
) TO service_role;
GRANT EXECUTE ON FUNCTION propose_action_c1(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, JSONB,
    BIGINT, TEXT, INTEGER, JSONB, TEXT, UUID, TEXT
) TO service_role;
GRANT EXECUTE ON FUNCTION decide_action_c1(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT
) TO service_role;
GRANT EXECUTE ON FUNCTION set_orchestrator_pause_c1(
    UUID, UUID, BOOLEAN, TEXT
) TO service_role;
GRANT EXECUTE ON FUNCTION create_telegram_confirmation_c1(
    UUID, UUID, BIGINT, BIGINT, BIGINT, BIGINT, UUID, TEXT, TEXT, TEXT, INTEGER
) TO service_role;
GRANT EXECUTE ON FUNCTION confirm_telegram_action_c1(
    UUID, UUID, UUID, BIGINT, BIGINT, BIGINT, BIGINT, TEXT, TEXT, TEXT
) TO service_role;
GRANT EXECUTE ON FUNCTION claim_orchestrator_action_c1(
    TEXT, INTEGER
) TO service_role;
GRANT EXECUTE ON FUNCTION start_action_execution_c1(
    UUID, UUID, UUID, TEXT, INTEGER
) TO service_role;
GRANT EXECUTE ON FUNCTION create_project_from_action_c1(UUID) TO service_role;
GRANT EXECUTE ON FUNCTION activate_policy_from_action_c1(UUID) TO service_role;
GRANT EXECUTE ON FUNCTION set_project_status_from_action_c1(
    UUID, TEXT
) TO service_role;

COMMIT;
