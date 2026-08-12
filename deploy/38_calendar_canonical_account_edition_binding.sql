-- Migration 38: add canonical Account Edition binding to the Calendar read model.
-- The legacy v7 RPC remains intact for compatibility; v8 is the canonical
-- read contract and has no provider, worker, or external side effects.
BEGIN;

DO $preflight$
BEGIN
    IF to_regclass('public.account_edition_bindings') IS NULL
       OR to_regprocedure('public.read_publication_calendar_v7(uuid,uuid,uuid,integer,timestamptz,timestamptz,text,uuid)') IS NULL
       OR NOT EXISTS (
            SELECT 1 FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relname = 'account_edition_bindings'
              AND c.relrowsecurity
       ) THEN
        RAISE EXCEPTION 'migration 38 requires migration 34 calendar RPC and migration 36 canonical bindings';
    END IF;
END
$preflight$;

CREATE OR REPLACE FUNCTION read_publication_calendar_v8(
    p_workspace_id UUID, p_project_id UUID, p_entry_id UUID DEFAULT NULL, p_limit INTEGER DEFAULT 100,
    p_from_at TIMESTAMPTZ DEFAULT NULL, p_to_at TIMESTAMPTZ DEFAULT NULL,
    p_subproject_id TEXT DEFAULT NULL, p_account_id UUID DEFAULT NULL
) RETURNS SETOF JSONB
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE
    result JSONB;
BEGIN
  BEGIN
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
                'media_operation', NULL, 'error_code', m.error_code,
                'account_edition_binding', jsonb_build_object(
                    'status', 'not_applicable', 'binding_id', NULL, 'account_id', NULL,
                    'account_edition_id', NULL, 'version', NULL,
                    'provenance', 'account_edition_bindings', 'reason', 'not_applicable'
                )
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
                -- Backward-compatible raw field; it is never used to establish identity.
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
                'media_operation', NULL, 'error_code', e.error_code,
                'account_edition_binding', CASE
                    WHEN b.id IS NOT NULL THEN jsonb_build_object(
                        'status', 'available', 'binding_id', b.id, 'account_id', b.account_id,
                        'account_edition_id', b.account_edition_id, 'version', b.version,
                        'provenance', 'account_edition_bindings', 'reason', NULL
                    )
                    ELSE jsonb_build_object(
                        'status', 'partial', 'binding_id', NULL, 'account_id', e.account_id,
                        'account_edition_id', e.account_edition_id, 'version', NULL,
                        'provenance', 'account_edition_bindings', 'reason', 'canonical_binding_missing'
                    )
                END
            ) AS item
        FROM publication_schedule_editions e
        LEFT JOIN account_edition_bindings b
          ON b.workspace_id = e.workspace_id
         AND b.project_id = e.project_id
         AND b.account_id = e.account_id
         AND b.account_edition_id = e.account_edition_id
         AND b.state = 'active'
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
        'items', COALESCE(jsonb_agg(jsonb_build_object('entry_id', entry_id, 'entry_kind', entry_kind, 'version', version, 'data', item) ORDER BY entry_id), '[]'::JSONB),
        'freshness', jsonb_build_object('as_of', NOW(), 'complete', TRUE), 'unavailable', NULL
    ) INTO result FROM combined;
    RETURN NEXT result;
  EXCEPTION WHEN OTHERS THEN
    RETURN NEXT jsonb_build_object(
        'status', 'unavailable', 'workspace_id', p_workspace_id,
        'project_id', p_project_id, 'items', '[]'::JSONB,
        'freshness', NULL,
        'unavailable', jsonb_build_object('reason', 'canonical_binding_read_failed')
    );
  END;
END
$function$;

COMMIT;
