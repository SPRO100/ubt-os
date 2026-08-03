-- R2 Project Brain Core: provider-neutral ingestion provenance and idempotent run ledger.
-- Repository-only contract; no external provider, worker or feature flag is enabled.
BEGIN;

DO $role_preflight$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        RAISE EXCEPTION 'R2 migration 28 requires the service_role database role';
    END IF;
END
$role_preflight$;

DO $ledger_guard$
DECLARE known_marker BOOLEAN;
BEGIN
    IF to_regclass('public.r2_migration_28_ownership') IS NOT NULL THEN
        -- The migration owner must inspect its own marker despite FORCE RLS;
        -- restore FORCE before leaving this transaction. A foreign table fails closed.
        EXECUTE 'ALTER TABLE r2_migration_28_ownership NO FORCE ROW LEVEL SECURITY';
        EXECUTE 'SELECT EXISTS (SELECT 1 FROM r2_migration_28_ownership WHERE migration_id = ''28'')'
            INTO known_marker;
        EXECUTE 'ALTER TABLE r2_migration_28_ownership FORCE ROW LEVEL SECURITY';
        IF obj_description('r2_migration_28_ownership'::regclass, 'pg_class') <> 'UBT-OS R2 migration 28 ownership ledger' THEN
            RAISE EXCEPTION 'R2 migration 28 refused: ownership ledger marker is absent or foreign';
        END IF;
        IF NOT known_marker THEN
            RAISE EXCEPTION 'R2 migration 28 refused: foreign or unrecognized ownership ledger';
        END IF;
    END IF;
END
$ledger_guard$;

CREATE TABLE IF NOT EXISTS r2_migration_28_ownership (
    migration_id TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
COMMENT ON TABLE r2_migration_28_ownership IS 'UBT-OS R2 migration 28 ownership ledger';
ALTER TABLE r2_migration_28_ownership ENABLE ROW LEVEL SECURITY;
ALTER TABLE r2_migration_28_ownership FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS r2_migration_28_service_role ON r2_migration_28_ownership;
CREATE POLICY r2_migration_28_service_role ON r2_migration_28_ownership
    FOR ALL TO service_role USING (TRUE) WITH CHECK (TRUE);
GRANT SELECT, INSERT ON r2_migration_28_ownership TO service_role;

DO $preflight$
BEGIN
    EXECUTE 'ALTER TABLE r2_migration_28_ownership NO FORCE ROW LEVEL SECURITY';
    IF NOT EXISTS (SELECT 1 FROM r2_migration_28_ownership WHERE migration_id = '28')
       AND (to_regclass('public.brain_documents') IS NOT NULL
            OR to_regclass('public.brain_candidates') IS NOT NULL
            OR to_regclass('public.brain_data_gaps') IS NOT NULL
            OR to_regclass('public.brain_runs') IS NOT NULL) THEN
        RAISE EXCEPTION 'R2 migration 28 refused: pre-existing Project Brain Core schema requires reconciliation';
    END IF;
    EXECUTE 'ALTER TABLE r2_migration_28_ownership FORCE ROW LEVEL SECURITY';
END
$preflight$;

CREATE TABLE IF NOT EXISTS brain_documents (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    source_type VARCHAR(40) NOT NULL,
    source_reference VARCHAR(2000) NOT NULL,
    title VARCHAR(300) NOT NULL,
    mime_type VARCHAR(100) NOT NULL,
    content_hash VARCHAR(64) NOT NULL,
    byte_size INTEGER NOT NULL,
    captured_at TIMESTAMPTZ NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id, project_id),
    UNIQUE (workspace_id, project_id, content_hash),
    FOREIGN KEY (project_id, workspace_id) REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (source_type ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (char_length(btrim(source_reference)) BETWEEN 1 AND 2000),
    CHECK (char_length(btrim(title)) BETWEEN 1 AND 300),
    CHECK (mime_type IN ('text/plain', 'text/markdown', 'text/html', 'application/json')),
    CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    CHECK (byte_size BETWEEN 1 AND 5000000),
    CHECK (jsonb_typeof(metadata) = 'object')
);
COMMENT ON TABLE brain_documents IS 'UBT-OS R2 migration 28 owned table';

CREATE TABLE IF NOT EXISTS brain_candidates (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    document_id UUID,
    normalized_content TEXT NOT NULL,
    content_hash VARCHAR(64) NOT NULL,
    state VARCHAR(20) NOT NULL,
    confidence NUMERIC(4,3) NOT NULL DEFAULT 0,
    provenance JSONB NOT NULL DEFAULT '{}'::jsonb,
    data_gaps TEXT[] NOT NULL DEFAULT '{}'::TEXT[],
    conflict_group UUID,
    error JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id, project_id),
    UNIQUE (workspace_id, project_id, content_hash),
    FOREIGN KEY (project_id, workspace_id) REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (document_id, workspace_id, project_id) REFERENCES brain_documents(id, workspace_id, project_id) ON DELETE RESTRICT,
    CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    CHECK (state IN ('changed', 'accepted', 'duplicate', 'stale', 'conflicting', 'malicious', 'unavailable', 'rate_limited')),
    CHECK (confidence BETWEEN 0 AND 1),
    CHECK (jsonb_typeof(provenance) = 'object'),
    CHECK (error IS NULL OR jsonb_typeof(error) = 'object'),
    CHECK (array_position(data_gaps, NULL) IS NULL)
);
COMMENT ON TABLE brain_candidates IS 'UBT-OS R2 migration 28 owned table';

CREATE TABLE IF NOT EXISTS brain_data_gaps (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    query TEXT NOT NULL,
    reason VARCHAR(300) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (workspace_id, project_id, query, reason),
    FOREIGN KEY (project_id, workspace_id) REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (char_length(btrim(query)) BETWEEN 1 AND 5000),
    CHECK (char_length(btrim(reason)) BETWEEN 1 AND 300)
);
COMMENT ON TABLE brain_data_gaps IS 'UBT-OS R2 migration 28 owned table';

CREATE TABLE IF NOT EXISTS brain_runs (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    run_key VARCHAR(200) NOT NULL,
    state VARCHAR(20) NOT NULL DEFAULT 'scheduled',
    digest_hash VARCHAR(64),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    error JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (workspace_id, project_id, run_key),
    FOREIGN KEY (project_id, workspace_id) REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (char_length(btrim(run_key)) BETWEEN 1 AND 200),
    CHECK (state IN ('scheduled', 'running', 'succeeded', 'failed')),
    CHECK (digest_hash IS NULL OR digest_hash ~ '^[0-9a-f]{64}$'),
    CHECK (error IS NULL OR jsonb_typeof(error) = 'object')
);
COMMENT ON TABLE brain_runs IS 'UBT-OS R2 migration 28 owned table';

CREATE INDEX IF NOT EXISTS idx_brain_candidates_project_state
    ON brain_candidates (workspace_id, project_id, state, confidence DESC, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_brain_documents_project
    ON brain_documents (workspace_id, project_id, captured_at DESC);

DO $append_only$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY['brain_documents', 'brain_candidates', 'brain_data_gaps', 'brain_runs'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
        EXECUTE format('DROP POLICY IF EXISTS %I ON %I', table_name || '_workspace_member', table_name);
        EXECUTE format(
            'CREATE POLICY %I ON %I FOR ALL USING (is_active_workspace_member(workspace_id)) WITH CHECK (is_active_workspace_member(workspace_id))',
            table_name || '_workspace_member', table_name
        );
    END LOOP;
END
$append_only$;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE brain_documents, brain_candidates,
    brain_data_gaps, brain_runs TO service_role;

INSERT INTO r2_migration_28_ownership (migration_id) VALUES ('28') ON CONFLICT DO NOTHING;
COMMIT;
