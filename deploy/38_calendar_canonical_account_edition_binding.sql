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
    legacy JSONB;
    result JSONB;
    item JSONB;
    data JSONB;
    binding JSONB;
    enriched_items JSONB := '[]'::JSONB;
BEGIN
    SELECT payload INTO legacy
    FROM read_publication_calendar_v7(
        p_workspace_id, p_project_id, p_entry_id, p_limit,
        p_from_at, p_to_at, p_subproject_id, p_account_id
    ) AS payload
    LIMIT 1;

    IF legacy IS NULL OR legacy->>'status' = 'unavailable' THEN
        RETURN NEXT COALESCE(legacy, jsonb_build_object(
            'status', 'unavailable', 'workspace_id', p_workspace_id,
            'project_id', p_project_id, 'items', '[]'::JSONB,
            'freshness', NULL, 'unavailable', jsonb_build_object(
                'reason', 'calendar_read_unavailable'
            )
        ));
        RETURN;
    END IF;

    FOR item IN SELECT value FROM jsonb_array_elements(COALESCE(legacy->'items', '[]'::JSONB)) AS value LOOP
        data := item->'data';
        binding := NULL;
        IF item->>'entry_kind' = 'master' THEN
            binding := jsonb_build_object(
                'status', 'not_applicable', 'binding_id', NULL,
                'account_id', NULL, 'account_edition_id', NULL, 'version', NULL,
                'provenance', 'account_edition_bindings', 'reason', 'not_applicable'
            );
        ELSE
            BEGIN
                SELECT jsonb_build_object(
                    'status', 'available', 'binding_id', b.id,
                    'account_id', b.account_id, 'account_edition_id', b.account_edition_id,
                    'version', b.version, 'provenance', 'account_edition_bindings', 'reason', NULL
                ) INTO binding
                FROM account_edition_bindings AS b
                WHERE b.workspace_id = p_workspace_id
                  AND b.project_id = p_project_id
                  AND b.account_id = NULLIF(data->>'account_id', '')::UUID
                  AND b.account_edition_id = NULLIF(data->>'account_edition_ref', '')::UUID
                  AND b.state = 'active'
                LIMIT 1;
            EXCEPTION WHEN OTHERS THEN
                binding := jsonb_build_object(
                    'status', 'unavailable', 'binding_id', NULL,
                    'account_id', data->>'account_id',
                    'account_edition_id', data->>'account_edition_ref',
                    'version', NULL, 'provenance', 'account_edition_bindings',
                    'reason', 'canonical_binding_read_failed'
                );
            END;
            IF binding IS NULL THEN
                binding := jsonb_build_object(
                    'status', 'partial', 'binding_id', NULL,
                    'account_id', data->>'account_id',
                    'account_edition_id', data->>'account_edition_ref',
                    'version', NULL, 'provenance', 'account_edition_bindings',
                    'reason', 'canonical_binding_missing'
                );
            END IF;
        END IF;
        enriched_items := enriched_items || jsonb_build_array(
            jsonb_set(item, '{data,account_edition_binding}', binding, TRUE)
        );
    END LOOP;

    result := jsonb_set(legacy, '{items}', enriched_items, TRUE);
    RETURN NEXT result;
END
$function$;

COMMIT;
