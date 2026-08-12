-- Additive Project Brain knowledge-core completion.
-- Extends the existing knowledge_items authority with an owner-approved,
-- sanitized reusable-lesson ledger. No worker or external research is enabled.
BEGIN;

DO $preflight$
BEGIN
    IF to_regclass('public.knowledge_items') IS NULL
       OR to_regclass('public.knowledge_sources') IS NULL
       OR to_regclass('public.audit_events') IS NULL
       OR to_regprocedure('public.is_active_workspace_member(uuid)') IS NULL
       OR to_regprocedure('public.assert_workspace_write_access_v2(uuid,uuid)') IS NULL
    THEN
        RAISE EXCEPTION 'Project Brain knowledge core prerequisites are missing';
    END IF;
END
$preflight$;

CREATE TABLE IF NOT EXISTS project_brain_lesson_promotions (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    source_project_id UUID NOT NULL,
    source_item_id UUID NOT NULL,
    target_scope VARCHAR(20) NOT NULL,
    language VARCHAR(20) NOT NULL DEFAULT 'und',
    geo VARCHAR(20),
    title VARCHAR(300) NOT NULL,
    generalized_content TEXT NOT NULL,
    confidence NUMERIC(4,3) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'approved',
    approved_by_auth_user_id UUID NOT NULL,
    approved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ,
    invalidated_at TIMESTAMPTZ,
    invalidation_reason VARCHAR(2000),
    idempotency_key VARCHAR(200) NOT NULL,
    reason VARCHAR(2000) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (workspace_id, idempotency_key),
    FOREIGN KEY (source_project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (source_item_id, workspace_id)
        REFERENCES knowledge_items(id, workspace_id) ON DELETE RESTRICT,
    CHECK (target_scope IN ('NICHE', 'GLOBAL')),
    CHECK (language ~ '^[A-Za-z]{2,3}([_-][A-Za-z0-9]{2,8})?$|^und$'),
    CHECK (geo IS NULL OR geo ~ '^[A-Za-z0-9_-]{2,20}$'),
    CHECK (char_length(btrim(title)) BETWEEN 1 AND 300),
    CHECK (char_length(btrim(generalized_content)) BETWEEN 1 AND 50000),
    CHECK (confidence BETWEEN 0 AND 1),
    CHECK (status IN ('approved', 'invalidated')),
    CHECK (invalidated_at IS NULL OR status = 'invalidated'),
    CHECK (invalidation_reason IS NULL OR char_length(btrim(invalidation_reason)) BETWEEN 1 AND 2000),
    CHECK (expires_at IS NULL OR expires_at > approved_at),
    CHECK (char_length(btrim(idempotency_key)) BETWEEN 8 AND 200),
    CHECK (char_length(btrim(reason)) BETWEEN 1 AND 2000)
);

CREATE INDEX IF NOT EXISTS idx_project_brain_lesson_promotions_retrieval
    ON project_brain_lesson_promotions
        (workspace_id, target_scope, language, geo, status, approved_at DESC);

ALTER TABLE project_brain_lesson_promotions ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_brain_lesson_promotions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS project_brain_lesson_promotions_select ON project_brain_lesson_promotions;
CREATE POLICY project_brain_lesson_promotions_select
    ON project_brain_lesson_promotions FOR SELECT
    USING (is_active_workspace_member(workspace_id));

DROP POLICY IF EXISTS project_brain_lesson_promotions_write ON project_brain_lesson_promotions;
CREATE POLICY project_brain_lesson_promotions_write
    ON project_brain_lesson_promotions FOR ALL
    USING (is_active_workspace_member(workspace_id))
    WITH CHECK (is_active_workspace_member(workspace_id));

REVOKE ALL ON TABLE project_brain_lesson_promotions FROM PUBLIC, anon, authenticated;

CREATE OR REPLACE FUNCTION promote_project_brain_lesson_v1(
    p_promotion_id UUID,
    p_workspace_id UUID,
    p_source_project_id UUID,
    p_source_item_id UUID,
    p_auth_user_id UUID,
    p_target_scope TEXT,
    p_language TEXT,
    p_geo TEXT,
    p_title TEXT,
    p_generalized_content TEXT,
    p_confidence NUMERIC,
    p_idempotency_key TEXT,
    p_reason TEXT,
    p_expires_at TIMESTAMPTZ DEFAULT NULL
) RETURNS SETOF project_brain_lesson_promotions
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE inserted project_brain_lesson_promotions%ROWTYPE;
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM workspace_members
        WHERE workspace_id = p_workspace_id
          AND auth_user_id = p_auth_user_id
          AND role_key = 'owner'
          AND status = 'active'
    ) THEN
        RAISE EXCEPTION 'project brain lesson promotion requires owner';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_source_project_id AND workspace_id = p_workspace_id
    ) THEN
        RAISE EXCEPTION 'source project not found';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM knowledge_items
        WHERE id = p_source_item_id
          AND workspace_id = p_workspace_id
          AND project_id = p_source_project_id
          AND status IN ('active', 'verified')
          AND (expires_at IS NULL OR expires_at > NOW())
          AND (review_at IS NULL OR review_at > NOW())
    ) THEN
        RAISE EXCEPTION 'source knowledge item is not promotable';
    END IF;
    SELECT * INTO inserted
    FROM project_brain_lesson_promotions
    WHERE workspace_id = p_workspace_id AND idempotency_key = p_idempotency_key
    FOR UPDATE;
    IF FOUND THEN
        IF inserted.source_item_id <> p_source_item_id
           OR inserted.target_scope <> upper(p_target_scope)
           OR inserted.language <> p_language
           OR COALESCE(inserted.geo, '') <> COALESCE(p_geo, '')
           OR inserted.generalized_content <> btrim(p_generalized_content) THEN
            RAISE EXCEPTION 'project brain lesson promotion idempotency conflict';
        END IF;
        RETURN NEXT inserted;
        RETURN;
    END IF;
    INSERT INTO project_brain_lesson_promotions (
        id, workspace_id, source_project_id, source_item_id, target_scope,
        language, geo, title, generalized_content, confidence,
        approved_by_auth_user_id, expires_at, idempotency_key, reason
    ) VALUES (
        p_promotion_id, p_workspace_id, p_source_project_id, p_source_item_id,
        upper(p_target_scope), p_language, NULLIF(p_geo, ''), btrim(p_title),
        btrim(p_generalized_content), p_confidence, p_auth_user_id,
        p_expires_at, btrim(p_idempotency_key), btrim(p_reason)
    ) RETURNING * INTO inserted;
    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        p_workspace_id, p_source_project_id, 'knowledge.lesson_promoted',
        'user', p_auth_user_id::TEXT,
        'Owner approved sanitized reusable Project Brain lesson',
        jsonb_build_object(
            'promotion_id', p_promotion_id,
            'source_item_id', p_source_item_id,
            'target_scope', upper(p_target_scope),
            'language', p_language,
            'geo', NULLIF(p_geo, '')
        )
    );
    RETURN NEXT inserted;
END
$function$;

REVOKE ALL ON FUNCTION promote_project_brain_lesson_v1(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, NUMERIC, TEXT, TEXT, TIMESTAMPTZ) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION promote_project_brain_lesson_v1(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, NUMERIC, TEXT, TEXT, TIMESTAMPTZ) TO service_role;

DO $grants$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT ALL ON project_brain_lesson_promotions TO service_role;
    END IF;
END
$grants$;

COMMIT;
