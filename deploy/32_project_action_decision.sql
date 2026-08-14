-- Project-scoped, decision-only action proposal mutations.
-- Approve records intent only: it never creates a job or starts execution.
BEGIN;

DO $guard$
BEGIN
    IF to_regclass('public.action_proposals') IS NULL
       OR to_regclass('public.approvals') IS NULL
       OR to_regclass('public.audit_events') IS NULL
       OR to_regclass('public.workspace_members') IS NULL THEN
        RAISE EXCEPTION
            'Migration 32 requires the orchestrator control plane and workspace membership tables';
    END IF;
END
$guard$;

ALTER TABLE action_proposals
    DROP CONSTRAINT IF EXISTS action_proposals_status_check;
ALTER TABLE action_proposals
    ADD CONSTRAINT action_proposals_status_check
    CHECK (status IN (
        'needs_approval', 'approved', 'queued', 'running', 'succeeded',
        'partially_succeeded', 'failed', 'paused', 'evaluated', 'blocked',
        'rejected', 'cancelled', 'revision_requested'
    ));

ALTER TABLE approvals
    DROP CONSTRAINT IF EXISTS approvals_decision_check;
ALTER TABLE approvals
    ADD CONSTRAINT approvals_decision_check
    CHECK (decision IN ('approved', 'rejected', 'revised'));

CREATE OR REPLACE FUNCTION decide_project_scoped_action_v1(
    p_decision_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_action_id UUID,
    p_auth_user_id UUID,
    p_decision TEXT,
    p_reason TEXT,
    p_expected_status TEXT
) RETURNS TABLE (
    action_id UUID,
    workspace_id UUID,
    project_id UUID,
    status TEXT,
    previous_status TEXT,
    decided_by_auth_user_id UUID,
    decided_at TIMESTAMPTZ,
    reason TEXT,
    replayed BOOLEAN,
    error_code TEXT,
    error_message TEXT
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_action action_proposals%ROWTYPE;
    existing_approval approvals%ROWTYPE;
    selected_role TEXT;
    decision_value TEXT := (CASE lower(btrim(p_decision))
        WHEN 'revised' THEN 'revise'
        ELSE lower(btrim(p_decision))
    END);
    reason_value TEXT := btrim(p_reason);
    final_status TEXT;
    approval_decision TEXT;
    decision_time TIMESTAMPTZ;
BEGIN
    -- The API performs the same role check for fast failure. This database
    -- check remains authoritative for direct RPC calls and race safety.
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);

    SELECT member.role_key
      INTO selected_role
      FROM workspace_members member
     WHERE member.workspace_id = p_workspace_id
       AND member.auth_user_id = p_auth_user_id
       AND member.status = 'active';

    IF selected_role IS NULL THEN
        RETURN QUERY SELECT
            p_action_id, p_workspace_id, p_project_id, NULL::TEXT, NULL::TEXT,
            p_auth_user_id, NULL::TIMESTAMPTZ, NULL::TEXT, FALSE,
            'workspace_role_forbidden'::TEXT,
            'Active workspace membership is required'::TEXT;
        RETURN;
    END IF;

    SELECT *
      INTO selected_action
      FROM action_proposals
     WHERE id = p_action_id
       AND workspace_id = p_workspace_id
       AND project_id = p_project_id
     FOR UPDATE;

    IF NOT FOUND THEN
        RETURN QUERY SELECT
            p_action_id, p_workspace_id, p_project_id, NULL::TEXT, NULL::TEXT,
            p_auth_user_id, NULL::TIMESTAMPTZ, NULL::TEXT, FALSE,
            'action_not_found'::TEXT,
            'Action proposal was not found in this project'::TEXT;
        RETURN;
    END IF;

    IF selected_role NOT IN ('owner', 'admin') THEN
        RETURN QUERY SELECT
            p_action_id, p_workspace_id, p_project_id, NULL::TEXT, NULL::TEXT,
            p_auth_user_id, NULL::TIMESTAMPTZ, NULL::TEXT, FALSE,
            'orchestrator_final_decision_denied'::TEXT,
            'Only owner or admin can make this final decision'::TEXT;
        RETURN;
    END IF;

    IF (
        selected_action.risk_score >= 80
        OR selected_action.autonomy_level = 'L3_EMERGENCY_CONTROL'
        OR selected_action.action_type IN (
            'project.create', 'policy.activate', 'project.resume'
        )
    ) AND selected_role <> 'owner' THEN
        RETURN QUERY SELECT
            p_action_id, p_workspace_id, p_project_id, NULL::TEXT, NULL::TEXT,
            p_auth_user_id, NULL::TIMESTAMPTZ, NULL::TEXT, FALSE,
            'orchestrator_owner_approval_required'::TEXT,
            'This action requires an owner decision'::TEXT;
        RETURN;
    END IF;

    -- Durable second-layer idempotency. The approval primary key is the
    -- deterministic decision ID computed by the API.
    SELECT *
      INTO existing_approval
      FROM approvals
     WHERE id = p_decision_id
       AND workspace_id = p_workspace_id
     FOR UPDATE;
    IF FOUND THEN
        IF existing_approval.action_proposal_id <> p_action_id
           OR existing_approval.decision <> (CASE
                WHEN decision_value = 'revise' THEN 'revised'
                ELSE decision_value
              END)
           OR existing_approval.reason <> reason_value
           OR existing_approval.decided_by_auth_user_id <> p_auth_user_id THEN
            RETURN QUERY SELECT
                p_action_id, p_workspace_id, p_project_id, NULL::TEXT,
                NULL::TEXT, p_auth_user_id, NULL::TIMESTAMPTZ, NULL::TEXT,
                FALSE, 'decision_idempotency_conflict'::TEXT,
                'Decision ID was already used with different details'::TEXT;
            RETURN;
        END IF;
        RETURN QUERY SELECT
            selected_action.id,
            selected_action.workspace_id,
            selected_action.project_id,
            selected_action.status::TEXT,
            'needs_approval'::TEXT,
            existing_approval.decided_by_auth_user_id,
            existing_approval.created_at,
            existing_approval.reason,
            TRUE,
            NULL::TEXT,
            NULL::TEXT;
        RETURN;
    END IF;

    -- Both the caller's optimistic value and the locked row must be pending.
    IF p_expected_status <> 'needs_approval'
       OR selected_action.status <> 'needs_approval' THEN
        RETURN QUERY SELECT
            selected_action.id, selected_action.workspace_id,
            selected_action.project_id, selected_action.status::TEXT,
            selected_action.status::TEXT, p_auth_user_id, NULL::TIMESTAMPTZ,
            NULL::TEXT, FALSE, 'action_status_changed'::TEXT,
            'Action status changed before the decision was recorded'::TEXT;
        RETURN;
    END IF;

    IF decision_value NOT IN ('approved', 'revise', 'rejected')
       OR reason_value = ''
       OR char_length(reason_value) > 2000 THEN
        RETURN QUERY SELECT
            selected_action.id, selected_action.workspace_id,
            selected_action.project_id, NULL::TEXT, NULL::TEXT,
            p_auth_user_id, NULL::TIMESTAMPTZ, NULL::TEXT, FALSE,
            'decision_invalid'::TEXT,
            'Decision and reason are invalid'::TEXT;
        RETURN;
    END IF;

    final_status := CASE decision_value
        WHEN 'approved' THEN 'approved'
        WHEN 'revise' THEN 'revision_requested'
        ELSE 'rejected'
    END;
    approval_decision := CASE decision_value
        WHEN 'revise' THEN 'revised'
        ELSE decision_value
    END;
    decision_time := clock_timestamp();

    INSERT INTO approvals (
        id, workspace_id, action_proposal_id, decision, reason,
        decided_by_auth_user_id, created_at
    ) VALUES (
        p_decision_id, p_workspace_id, p_action_id, approval_decision,
        reason_value, p_auth_user_id, decision_time
    );

    UPDATE action_proposals
       SET status = final_status,
           updated_at = decision_time,
           completed_at = CASE
               WHEN final_status IN ('rejected', 'revision_requested')
               THEN decision_time
               ELSE NULL
           END
     WHERE id = p_action_id
       AND workspace_id = p_workspace_id
       AND project_id = p_project_id;

    INSERT INTO audit_events (
        workspace_id, project_id, action_proposal_id, event_type,
        actor_type, actor_id, explanation, metadata, created_at
    ) VALUES (
        p_workspace_id, p_project_id, p_action_id,
        'action.' || CASE
            WHEN decision_value = 'revise' THEN 'revision_requested'
            ELSE decision_value
        END,
        'user', p_auth_user_id::TEXT, reason_value,
        jsonb_build_object(
            'decision_id', p_decision_id,
            'previous_status', 'needs_approval'
        ),
        decision_time
    );

    RETURN QUERY SELECT
        p_action_id, p_workspace_id, p_project_id, final_status,
        'needs_approval'::TEXT, p_auth_user_id, decision_time, reason_value,
        FALSE, NULL::TEXT, NULL::TEXT;
END;
$function$;

REVOKE ALL ON FUNCTION decide_project_scoped_action_v1(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION decide_project_scoped_action_v1(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT
) TO service_role;

COMMIT;
