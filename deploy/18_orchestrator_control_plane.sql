-- Phase 3 additive orchestrator control plane.
-- Requires migrations 16 and 17. Legacy orchestrator paths remain untouched.
BEGIN;

CREATE TABLE IF NOT EXISTS conversation_threads (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    kind VARCHAR(20) NOT NULL,
    title VARCHAR(200) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (kind IN ('strategy_lab', 'project')),
    CHECK ((kind = 'strategy_lab' AND project_id IS NULL)
        OR (kind = 'project' AND project_id IS NOT NULL)),
    CHECK (status IN ('active', 'archived')),
    CHECK (char_length(btrim(title)) BETWEEN 1 AND 200)
);

CREATE TABLE IF NOT EXISTS conversation_messages (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    thread_id UUID NOT NULL,
    role VARCHAR(20) NOT NULL,
    content TEXT NOT NULL,
    authored_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (thread_id, workspace_id)
        REFERENCES conversation_threads(id, workspace_id) ON DELETE CASCADE,
    CHECK (role IN ('user', 'assistant', 'system')),
    CHECK (char_length(btrim(content)) BETWEEN 1 AND 20000)
);

CREATE TABLE IF NOT EXISTS action_proposals (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    thread_id UUID,
    policy_version_id UUID NOT NULL,
    project_policy_id UUID NOT NULL,
    action_domain VARCHAR(80) NOT NULL,
    action_type VARCHAR(100) NOT NULL,
    intent VARCHAR(2000) NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    estimated_cost_minor BIGINT NOT NULL DEFAULT 0,
    currency CHAR(3),
    risk_score SMALLINT NOT NULL,
    autonomy_level VARCHAR(40) NOT NULL,
    status VARCHAR(30) NOT NULL,
    policy_decision JSONB NOT NULL,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (thread_id, workspace_id)
        REFERENCES conversation_threads(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (policy_version_id, project_policy_id)
        REFERENCES policy_versions(id, project_policy_id) ON DELETE RESTRICT,
    CHECK (action_domain ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (action_type ~ '^[a-z][a-z0-9_.-]{1,99}$'),
    CHECK (char_length(btrim(intent)) BETWEEN 1 AND 2000),
    CHECK (jsonb_typeof(payload) = 'object'),
    CHECK (estimated_cost_minor >= 0),
    CHECK (currency IS NULL OR currency ~ '^[A-Z]{3}$'),
    CHECK (estimated_cost_minor = 0 OR currency IS NOT NULL),
    CHECK (risk_score BETWEEN 0 AND 100),
    CHECK (autonomy_level IN (
        'L0_ADVISORY', 'L1_APPROVED_RUNBOOK',
        'L2_BOUNDED_AUTONOMY', 'L3_EMERGENCY_CONTROL'
    )),
    CHECK (status IN (
        'needs_approval', 'approved', 'queued', 'running', 'succeeded',
        'partially_succeeded', 'failed', 'paused', 'evaluated', 'blocked',
        'rejected', 'cancelled'
    )),
    CHECK (jsonb_typeof(policy_decision) = 'object')
);

CREATE TABLE IF NOT EXISTS approvals (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    action_proposal_id UUID NOT NULL,
    decision VARCHAR(20) NOT NULL,
    reason VARCHAR(2000) NOT NULL,
    decided_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (action_proposal_id, workspace_id)
        REFERENCES action_proposals(id, workspace_id) ON DELETE RESTRICT,
    CHECK (decision IN ('approved', 'rejected')),
    CHECK (char_length(btrim(reason)) BETWEEN 1 AND 2000)
);

CREATE TABLE IF NOT EXISTS action_executions (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    action_proposal_id UUID NOT NULL,
    job_id UUID NOT NULL,
    worker_id VARCHAR(200) NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'running',
    result JSONB,
    error_summary VARCHAR(2000),
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    UNIQUE (id, workspace_id),
    UNIQUE (job_id),
    FOREIGN KEY (action_proposal_id, workspace_id)
        REFERENCES action_proposals(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (job_id, workspace_id)
        REFERENCES jobs(id, workspace_id) ON DELETE RESTRICT,
    CHECK (status IN ('running', 'succeeded', 'partially_succeeded', 'failed')),
    CHECK (result IS NULL OR jsonb_typeof(result) = 'object'),
    CHECK ((status = 'running' AND completed_at IS NULL)
        OR (status <> 'running' AND completed_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS audit_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    action_proposal_id UUID,
    event_type VARCHAR(100) NOT NULL,
    actor_type VARCHAR(20) NOT NULL,
    actor_id VARCHAR(200) NOT NULL,
    explanation VARCHAR(2000) NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (action_proposal_id, workspace_id)
        REFERENCES action_proposals(id, workspace_id) ON DELETE RESTRICT,
    CHECK (event_type ~ '^[a-z][a-z0-9_.-]{1,99}$'),
    CHECK (actor_type IN ('user', 'policy', 'worker', 'system')),
    CHECK (char_length(btrim(actor_id)) BETWEEN 1 AND 200),
    CHECK (char_length(btrim(explanation)) BETWEEN 1 AND 2000),
    CHECK (jsonb_typeof(metadata) = 'object')
);

CREATE TABLE IF NOT EXISTS orchestrator_control_state (
    workspace_id UUID PRIMARY KEY REFERENCES workspaces(id) ON DELETE CASCADE,
    paused BOOLEAN NOT NULL DEFAULT FALSE,
    reason VARCHAR(2000),
    version INTEGER NOT NULL DEFAULT 1,
    changed_by_auth_user_id UUID,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (version > 0),
    CHECK ((paused AND char_length(btrim(reason)) BETWEEN 1 AND 2000)
        OR (NOT paused))
);

ALTER TABLE jobs ADD COLUMN IF NOT EXISTS action_proposal_id UUID;

DO $constraints$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'jobs_action_proposal_workspace_fk'
          AND conrelid = 'jobs'::regclass
    ) THEN
        ALTER TABLE jobs ADD CONSTRAINT jobs_action_proposal_workspace_fk
            FOREIGN KEY (action_proposal_id, workspace_id)
            REFERENCES action_proposals(id, workspace_id) ON DELETE RESTRICT;
    END IF;
END
$constraints$;

CREATE INDEX IF NOT EXISTS idx_threads_workspace_updated
    ON conversation_threads (workspace_id, updated_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_messages_thread_created
    ON conversation_messages (workspace_id, thread_id, created_at, id);
CREATE INDEX IF NOT EXISTS idx_actions_workspace_status
    ON action_proposals (workspace_id, status, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_audit_action_created
    ON audit_events (workspace_id, action_proposal_id, created_at, id);
CREATE INDEX IF NOT EXISTS idx_jobs_action_proposal
    ON jobs (workspace_id, action_proposal_id);

CREATE OR REPLACE FUNCTION prevent_orchestrator_history_mutation_v3()
RETURNS TRIGGER LANGUAGE plpgsql AS $function$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END
$function$;

DROP TRIGGER IF EXISTS approvals_append_only_v3 ON approvals;
CREATE TRIGGER approvals_append_only_v3 BEFORE UPDATE OR DELETE ON approvals
FOR EACH ROW EXECUTE FUNCTION prevent_orchestrator_history_mutation_v3();
DROP TRIGGER IF EXISTS audit_events_append_only_v3 ON audit_events;
CREATE TRIGGER audit_events_append_only_v3 BEFORE UPDATE OR DELETE ON audit_events
FOR EACH ROW EXECUTE FUNCTION prevent_orchestrator_history_mutation_v3();

CREATE OR REPLACE FUNCTION create_conversation_thread_v3(
    p_thread_id UUID, p_workspace_id UUID, p_project_id UUID,
    p_kind TEXT, p_title TEXT, p_auth_user_id UUID
) RETURNS SETOF conversation_threads
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF (p_kind = 'strategy_lab' AND p_project_id IS NOT NULL)
       OR (p_kind = 'project' AND p_project_id IS NULL)
       OR p_kind NOT IN ('strategy_lab', 'project') THEN
        RAISE EXCEPTION 'thread scope is invalid';
    END IF;
    INSERT INTO conversation_threads (
        id, workspace_id, project_id, kind, title, created_by_auth_user_id
    ) VALUES (
        p_thread_id, p_workspace_id, p_project_id, p_kind, btrim(p_title),
        p_auth_user_id
    ) ON CONFLICT (id) DO NOTHING;
    RETURN QUERY SELECT * FROM conversation_threads WHERE id = p_thread_id;
END
$function$;

CREATE OR REPLACE FUNCTION append_conversation_message_v3(
    p_message_id UUID, p_thread_id UUID, p_workspace_id UUID,
    p_role TEXT, p_content TEXT, p_auth_user_id UUID
) RETURNS SETOF conversation_messages
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    INSERT INTO conversation_messages (
        id, workspace_id, thread_id, role, content, authored_by_auth_user_id
    ) VALUES (
        p_message_id, p_workspace_id, p_thread_id, p_role, btrim(p_content),
        p_auth_user_id
    ) ON CONFLICT (id) DO NOTHING;
    UPDATE conversation_threads SET updated_at = NOW()
    WHERE id = p_thread_id AND workspace_id = p_workspace_id;
    RETURN QUERY SELECT * FROM conversation_messages WHERE id = p_message_id;
END
$function$;

CREATE OR REPLACE FUNCTION enqueue_action_job_v3(
    p_action action_proposals, p_job_id UUID, p_idempotency_key TEXT
) RETURNS VOID
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
BEGIN
    INSERT INTO jobs (
        id, workspace_id, project_id, action_proposal_id, job_type,
        handler_version, payload, status, priority, idempotency_key,
        concurrency_key, timeout_seconds, max_attempts
    ) VALUES (
        p_job_id, p_action.workspace_id, p_action.project_id, p_action.id,
        'orchestrator.action', 1,
        jsonb_build_object(
            'action_id', p_action.id,
            'action_type', p_action.action_type,
            'action_domain', p_action.action_domain,
            'policy_version_id', p_action.policy_version_id,
            'payload', p_action.payload
        ),
        'queued', 60, p_idempotency_key,
        p_action.workspace_id::text || ':orchestrator:' || p_action.action_domain,
        900, 5
    ) ON CONFLICT (workspace_id, job_type, idempotency_key) DO NOTHING;
END
$function$;

CREATE OR REPLACE FUNCTION propose_action_v3(
    p_action_id UUID, p_job_id UUID, p_workspace_id UUID, p_project_id UUID,
    p_thread_id UUID, p_action_domain TEXT, p_action_type TEXT, p_intent TEXT,
    p_payload JSONB, p_estimated_cost_minor BIGINT, p_currency TEXT,
    p_risk_score INTEGER, p_auth_user_id UUID, p_idempotency_key TEXT
) RETURNS SETOF action_proposals
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE
    selected_policy project_policies%ROWTYPE;
    selected_version policy_versions%ROWTYPE;
    selected_thread conversation_threads%ROWTYPE;
    autonomy TEXT;
    decision_status TEXT;
    decision_reason TEXT;
    threshold BIGINT;
    budget_limit BIGINT;
    selected_action action_proposals%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'action payload must be an object';
    END IF;
    IF p_thread_id IS NOT NULL THEN
        SELECT * INTO selected_thread FROM conversation_threads
        WHERE id = p_thread_id AND workspace_id = p_workspace_id;
        IF NOT FOUND OR selected_thread.kind <> 'project'
           OR selected_thread.project_id <> p_project_id THEN
            RAISE EXCEPTION 'action requires a matching project thread';
        END IF;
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

    IF selected_version.content->'prohibited_actions' ? p_action_type THEN
        decision_status := 'blocked';
        decision_reason := 'action_is_prohibited';
    ELSIF autonomy = 'L0_ADVISORY' THEN
        decision_status := 'blocked';
        decision_reason := 'advisory_only';
    ELSIF p_risk_score >= 80 THEN
        decision_status := 'needs_approval';
        decision_reason := 'high_risk';
    ELSIF threshold IS NOT NULL AND p_estimated_cost_minor > threshold THEN
        decision_status := 'needs_approval';
        decision_reason := 'expensive_action';
    ELSIF budget_limit IS NOT NULL AND p_estimated_cost_minor > budget_limit THEN
        decision_status := 'blocked';
        decision_reason := 'budget_exceeded';
    ELSIF autonomy = 'L1_APPROVED_RUNBOOK' THEN
        decision_status := 'needs_approval';
        decision_reason := 'runbook_approval_required';
    ELSIF autonomy = 'L2_BOUNDED_AUTONOMY' THEN
        decision_status := 'queued';
        decision_reason := 'within_bounded_autonomy';
    ELSIF autonomy = 'L3_EMERGENCY_CONTROL'
          AND p_action_domain = 'emergency' THEN
        decision_status := 'queued';
        decision_reason := 'emergency_control_allowed';
    ELSE
        decision_status := 'needs_approval';
        decision_reason := 'explicit_approval_required';
    END IF;

    INSERT INTO action_proposals (
        id, workspace_id, project_id, thread_id, policy_version_id,
        project_policy_id, action_domain, action_type, intent, payload,
        estimated_cost_minor, currency, risk_score, autonomy_level, status,
        policy_decision, created_by_auth_user_id
    ) VALUES (
        p_action_id, p_workspace_id, p_project_id, p_thread_id,
        selected_version.id, selected_policy.id, p_action_domain, p_action_type,
        btrim(p_intent), p_payload, p_estimated_cost_minor, p_currency,
        p_risk_score, autonomy, decision_status,
        jsonb_build_object(
            'allowed', decision_status NOT IN ('blocked', 'needs_approval'),
            'reason', decision_reason,
            'policy_version', selected_version.version,
            'autonomy_level', autonomy,
            'estimated_cost_minor', p_estimated_cost_minor,
            'risk_score', p_risk_score
        ), p_auth_user_id
    ) ON CONFLICT (id) DO NOTHING
    RETURNING * INTO selected_action;

    IF NOT FOUND THEN
        SELECT * INTO selected_action FROM action_proposals WHERE id = p_action_id;
    ELSE
        INSERT INTO audit_events (
            workspace_id, project_id, action_proposal_id, event_type,
            actor_type, actor_id, explanation, metadata
        ) VALUES (
            p_workspace_id, p_project_id, p_action_id, 'action.policy_checked',
            'policy', selected_version.id::text, decision_reason,
            selected_action.policy_decision
        );
        IF decision_status = 'queued' THEN
            PERFORM enqueue_action_job_v3(selected_action, p_job_id, p_idempotency_key);
        END IF;
    END IF;
    RETURN NEXT selected_action;
END
$function$;

CREATE OR REPLACE FUNCTION decide_action_v3(
    p_action_id UUID, p_job_id UUID, p_approval_id UUID, p_workspace_id UUID,
    p_auth_user_id UUID, p_decision TEXT, p_reason TEXT,
    p_expected_status TEXT, p_idempotency_key TEXT
) RETURNS SETOF action_proposals
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE selected_action action_proposals%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    SELECT * INTO selected_action FROM action_proposals
    WHERE id = p_action_id AND workspace_id = p_workspace_id FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'action not found'; END IF;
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
    ) ON CONFLICT (id) DO NOTHING;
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
        'action.' || p_decision, 'user', p_auth_user_id::text, btrim(p_reason),
        jsonb_build_object('approval_id', p_approval_id)
    );
    IF p_decision = 'approved' THEN
        PERFORM enqueue_action_job_v3(selected_action, p_job_id, p_idempotency_key);
    END IF;
    RETURN NEXT selected_action;
END
$function$;

CREATE OR REPLACE FUNCTION set_orchestrator_pause_v3(
    p_workspace_id UUID, p_auth_user_id UUID, p_paused BOOLEAN, p_reason TEXT
) RETURNS SETOF orchestrator_control_state
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE selected_state orchestrator_control_state%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    INSERT INTO orchestrator_control_state (
        workspace_id, paused, reason, changed_by_auth_user_id
    ) VALUES (
        p_workspace_id, p_paused, btrim(p_reason), p_auth_user_id
    ) ON CONFLICT (workspace_id) DO UPDATE SET
        paused = EXCLUDED.paused,
        reason = EXCLUDED.reason,
        version = orchestrator_control_state.version + 1,
        changed_by_auth_user_id = EXCLUDED.changed_by_auth_user_id,
        changed_at = NOW()
    RETURNING * INTO selected_state;
    INSERT INTO audit_events (
        workspace_id, event_type, actor_type, actor_id, explanation, metadata
    ) VALUES (
        p_workspace_id,
        CASE WHEN p_paused THEN 'queue.emergency_paused' ELSE 'queue.resumed' END,
        'user', p_auth_user_id::text, btrim(p_reason),
        jsonb_build_object('state_version', selected_state.version)
    );
    RETURN NEXT selected_state;
END
$function$;

CREATE OR REPLACE FUNCTION claim_orchestrator_action_v3(
    p_worker_id TEXT, p_lease_seconds INTEGER DEFAULT 60
) RETURNS SETOF jobs
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE selected_job jobs%ROWTYPE; new_lease_token UUID := gen_random_uuid();
BEGIN
    IF char_length(btrim(p_worker_id)) NOT BETWEEN 1 AND 200 THEN
        RAISE EXCEPTION 'worker id is invalid';
    END IF;
    IF p_lease_seconds NOT BETWEEN 5 AND 3600 THEN
        RAISE EXCEPTION 'lease duration is invalid';
    END IF;
    PERFORM reap_expired_jobs_v2(100);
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
        UPDATE jobs SET status = 'running', attempts_count = attempts_count + 1,
            lease_owner = p_worker_id, lease_token = new_lease_token,
            leased_until = NOW() + make_interval(
                secs => LEAST(p_lease_seconds, timeout_seconds)),
            run_deadline_at = NOW() + make_interval(secs => timeout_seconds),
            heartbeat_at = NOW(), started_at = COALESCE(started_at, NOW()),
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

CREATE OR REPLACE FUNCTION start_action_execution_v3(
    p_action_id UUID, p_execution_id UUID, p_job_id UUID, p_worker_id TEXT
) RETURNS SETOF action_executions
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE selected_action action_proposals%ROWTYPE;
BEGIN
    SELECT * INTO selected_action FROM action_proposals
    WHERE id = p_action_id AND status = 'queued' FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'queued action not found'; END IF;
    UPDATE action_proposals SET status = 'running', updated_at = NOW()
    WHERE id = p_action_id;
    INSERT INTO action_executions (
        id, workspace_id, action_proposal_id, job_id, worker_id
    ) VALUES (
        p_execution_id, selected_action.workspace_id, p_action_id, p_job_id,
        p_worker_id
    ) ON CONFLICT (id) DO NOTHING;
    INSERT INTO audit_events (
        workspace_id, project_id, action_proposal_id, event_type,
        actor_type, actor_id, explanation, metadata
    ) VALUES (
        selected_action.workspace_id, selected_action.project_id, p_action_id,
        'action.started', 'worker', p_worker_id, 'Approved action execution started',
        jsonb_build_object('job_id', p_job_id, 'execution_id', p_execution_id)
    );
    RETURN QUERY SELECT * FROM action_executions WHERE id = p_execution_id;
END
$function$;

CREATE OR REPLACE FUNCTION finish_action_execution_v3(
    p_action_id UUID, p_execution_id UUID, p_status TEXT,
    p_result JSONB, p_error_summary TEXT
) RETURNS SETOF action_executions
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE selected_execution action_executions%ROWTYPE;
BEGIN
    IF p_status NOT IN ('succeeded', 'partially_succeeded', 'failed', 'retrying')
       OR jsonb_typeof(p_result) <> 'object' THEN
        RAISE EXCEPTION 'execution result is invalid';
    END IF;
    UPDATE action_executions SET
        status = CASE WHEN p_status = 'retrying' THEN 'failed' ELSE p_status END,
        result = p_result,
        error_summary = p_error_summary, completed_at = NOW()
    WHERE id = p_execution_id AND action_proposal_id = p_action_id
      AND status = 'running' RETURNING * INTO selected_execution;
    IF NOT FOUND THEN RAISE EXCEPTION 'running execution not found'; END IF;
    UPDATE action_proposals SET
        status = CASE WHEN p_status = 'retrying' THEN 'queued' ELSE p_status END,
        updated_at = NOW(),
        completed_at = CASE WHEN p_status = 'retrying' THEN NULL ELSE NOW() END
    WHERE id = p_action_id;
    INSERT INTO audit_events (
        workspace_id, action_proposal_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        selected_execution.workspace_id, p_action_id, 'action.' || p_status,
        'worker', selected_execution.worker_id,
        COALESCE(p_error_summary, 'Action execution completed'),
        jsonb_build_object('execution_id', p_execution_id, 'result', p_result)
    );
    RETURN NEXT selected_execution;
END
$function$;

DO $rls$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'conversation_threads', 'conversation_messages', 'action_proposals',
        'approvals', 'action_executions', 'audit_events',
        'orchestrator_control_state'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
        EXECUTE format('DROP POLICY IF EXISTS %I ON %I',
            table_name || '_member_read_v3', table_name);
        EXECUTE format(
            'CREATE POLICY %I ON %I FOR SELECT TO authenticated '
            'USING (is_active_workspace_member(workspace_id))',
            table_name || '_member_read_v3', table_name
        );
    END LOOP;
END
$rls$;

REVOKE ALL ON TABLE conversation_threads, conversation_messages,
    action_proposals, approvals, action_executions, audit_events,
    orchestrator_control_state FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION create_conversation_thread_v3(UUID, UUID, UUID, TEXT, TEXT, UUID) FROM PUBLIC;
REVOKE ALL ON FUNCTION append_conversation_message_v3(UUID, UUID, UUID, TEXT, TEXT, UUID) FROM PUBLIC;
REVOKE ALL ON FUNCTION propose_action_v3(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, BIGINT, TEXT, INTEGER, UUID, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION decide_action_v3(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION set_orchestrator_pause_v3(UUID, UUID, BOOLEAN, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION claim_orchestrator_action_v3(TEXT, INTEGER) FROM PUBLIC;
REVOKE ALL ON FUNCTION start_action_execution_v3(UUID, UUID, UUID, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION finish_action_execution_v3(UUID, UUID, TEXT, JSONB, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION enqueue_action_job_v3(action_proposals, UUID, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION prevent_orchestrator_history_mutation_v3() FROM PUBLIC;

DO $grants$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT SELECT ON conversation_threads, conversation_messages,
            action_proposals, approvals, action_executions, audit_events,
            orchestrator_control_state TO authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION create_conversation_thread_v3(UUID, UUID, UUID, TEXT, TEXT, UUID) TO service_role;
        GRANT EXECUTE ON FUNCTION append_conversation_message_v3(UUID, UUID, UUID, TEXT, TEXT, UUID) TO service_role;
        GRANT EXECUTE ON FUNCTION enqueue_action_job_v3(action_proposals, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION propose_action_v3(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, BIGINT, TEXT, INTEGER, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION decide_action_v3(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION set_orchestrator_pause_v3(UUID, UUID, BOOLEAN, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION claim_orchestrator_action_v3(TEXT, INTEGER) TO service_role;
        GRANT EXECUTE ON FUNCTION start_action_execution_v3(UUID, UUID, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION finish_action_execution_v3(UUID, UUID, TEXT, JSONB, TEXT) TO service_role;
        GRANT SELECT, INSERT, UPDATE ON conversation_threads,
            conversation_messages, action_proposals, action_executions,
            orchestrator_control_state TO service_role;
        GRANT SELECT, INSERT ON approvals, audit_events TO service_role;
        GRANT EXECUTE ON FUNCTION create_conversation_thread_v3(UUID, UUID, UUID, TEXT, TEXT, UUID) TO service_role;
        GRANT EXECUTE ON FUNCTION append_conversation_message_v3(UUID, UUID, UUID, TEXT, TEXT, UUID) TO service_role;
        GRANT EXECUTE ON FUNCTION propose_action_v3(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, BIGINT, TEXT, INTEGER, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION decide_action_v3(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION set_orchestrator_pause_v3(UUID, UUID, BOOLEAN, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION claim_orchestrator_action_v3(TEXT, INTEGER) TO service_role;
        GRANT EXECUTE ON FUNCTION start_action_execution_v3(UUID, UUID, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION finish_action_execution_v3(UUID, UUID, TEXT, JSONB, TEXT) TO service_role;
    END IF;
END
$grants$;

COMMIT;
