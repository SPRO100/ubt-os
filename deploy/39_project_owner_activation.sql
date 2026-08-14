-- Migration 39: owner-only canonical draft -> active project activation.
-- This is the first-run bootstrap transition: a freshly created project
-- starts `draft` and only its workspace owner may bring it into `active`
-- use. It is intentionally narrower than `set_project_status_from_action_c1`
-- (deploy/26_orchestrator_integration_spine.sql), which only pairs
-- `project.pause`/`project.resume` action proposals with `paused`/`active`
-- and requires the delegated action-proposal/approval pipeline. Activating a
-- project the owner just created is a direct, owner-only decision with no
-- delegation risk, so it does not need that pipeline.
BEGIN;

DO $guard$
BEGIN
    IF to_regclass('public.projects') IS NULL
       OR to_regclass('public.workspace_members') IS NULL
       OR to_regclass('public.audit_events') IS NULL THEN
        RAISE EXCEPTION
            'Migration 39 requires the domain foundation and orchestrator control plane tables';
    END IF;
END
$guard$;

CREATE OR REPLACE FUNCTION activate_project_v1(
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID
) RETURNS TABLE (
    project_id UUID,
    workspace_id UUID,
    previous_status TEXT,
    project_status TEXT,
    replayed BOOLEAN,
    error_code TEXT,
    error_message TEXT
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_project projects%ROWTYPE;
    selected_role TEXT;
    activation_time TIMESTAMPTZ;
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
            p_project_id, p_workspace_id, NULL::TEXT, NULL::TEXT, FALSE,
            'workspace_role_forbidden'::TEXT,
            'Active workspace membership is required'::TEXT;
        RETURN;
    END IF;

    IF selected_role <> 'owner' THEN
        RETURN QUERY SELECT
            p_project_id, p_workspace_id, NULL::TEXT, NULL::TEXT, FALSE,
            'project_activation_owner_required'::TEXT,
            'Only the workspace owner may activate this project'::TEXT;
        RETURN;
    END IF;

    SELECT *
      INTO selected_project
      FROM projects
     WHERE id = p_project_id
       AND projects.workspace_id = p_workspace_id
     FOR UPDATE;

    IF NOT FOUND THEN
        RETURN QUERY SELECT
            p_project_id, p_workspace_id, NULL::TEXT, NULL::TEXT, FALSE,
            'project_not_found'::TEXT,
            'Project was not found in this workspace'::TEXT;
        RETURN;
    END IF;

    -- Idempotent by final state: activation carries no variable payload, so
    -- a retry that lands on an already-active project safely replays the
    -- same outcome instead of erroring or auditing a second time.
    IF selected_project.status = 'active' THEN
        RETURN QUERY SELECT
            selected_project.id, selected_project.workspace_id, 'active'::TEXT,
            'active'::TEXT, TRUE, NULL::TEXT, NULL::TEXT;
        RETURN;
    END IF;

    IF selected_project.status <> 'draft' THEN
        RETURN QUERY SELECT
            selected_project.id, selected_project.workspace_id,
            selected_project.status, NULL::TEXT, FALSE,
            'project_activation_invalid_state'::TEXT,
            'Only a draft project can be activated through this transition'::TEXT;
        RETURN;
    END IF;

    activation_time := clock_timestamp();

    UPDATE projects
       SET status = 'active',
           updated_at = activation_time
     WHERE id = p_project_id
       AND projects.workspace_id = p_workspace_id;

    INSERT INTO audit_events (
        workspace_id, project_id, action_proposal_id, event_type,
        actor_type, actor_id, explanation, metadata, created_at
    ) VALUES (
        p_workspace_id, p_project_id, NULL, 'project.activated',
        'user', p_auth_user_id::TEXT,
        'Project activated by its workspace owner',
        jsonb_build_object('previous_status', 'draft', 'status', 'active'),
        activation_time
    );

    RETURN QUERY SELECT
        selected_project.id, selected_project.workspace_id, 'draft'::TEXT,
        'active'::TEXT, FALSE, NULL::TEXT, NULL::TEXT;
END;
$function$;

REVOKE ALL ON FUNCTION activate_project_v1(UUID, UUID, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION activate_project_v1(UUID, UUID, UUID) TO service_role;

COMMIT;
