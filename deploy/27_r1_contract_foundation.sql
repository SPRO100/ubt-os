-- R1 additive contract foundation: explicit money scale and canonical subproject mapping.
-- Run with ON_ERROR_STOP=1 after migrations 16 and 26. No flags or external side effects.
BEGIN;

CREATE TABLE IF NOT EXISTS r1_migration_markers (
    migration_key TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO r1_migration_markers (migration_key)
VALUES ('27_r1_contract_foundation')
ON CONFLICT (migration_key) DO NOTHING;

COMMENT ON TABLE markets IS
    'Canonical v3 Subproject: project-local GEO/language/timezone and policy boundary';

CREATE TABLE IF NOT EXISTS subprojects (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    project_policy_id UUID,
    policy_version_id UUID,
    slug VARCHAR(80) NOT NULL,
    name VARCHAR(160) NOT NULL,
    geo_country_codes TEXT[] NOT NULL,
    languages TEXT[] NOT NULL,
    timezone VARCHAR(100) NOT NULL,
    local_policy JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'draft',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (workspace_id, project_id, slug),
    UNIQUE (id, workspace_id, project_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE CASCADE,
    CONSTRAINT subprojects_policy_project_fk FOREIGN KEY (project_policy_id, workspace_id)
        REFERENCES project_policies(id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT subprojects_policy_version_fk FOREIGN KEY (policy_version_id, project_policy_id)
        REFERENCES policy_versions(id, project_policy_id) ON DELETE RESTRICT,
    CONSTRAINT subprojects_policy_pair_check
        CHECK ((project_policy_id IS NULL) = (policy_version_id IS NULL)),
    CONSTRAINT subprojects_slug_check
        CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$'),
    CONSTRAINT subprojects_name_check
        CHECK (char_length(btrim(name)) BETWEEN 1 AND 160),
    CONSTRAINT subprojects_geo_check
        CHECK (cardinality(geo_country_codes) BETWEEN 1 AND 20),
    CONSTRAINT subprojects_languages_check
        CHECK (cardinality(languages) BETWEEN 1 AND 20),
    CONSTRAINT subprojects_policy_check
        CHECK (jsonb_typeof(local_policy) = 'object'),
    CONSTRAINT subprojects_status_check
        CHECK (status IN ('draft', 'active', 'paused', 'archived'))
);

ALTER TABLE subprojects ADD COLUMN IF NOT EXISTS project_policy_id UUID;
ALTER TABLE subprojects ADD COLUMN IF NOT EXISTS policy_version_id UUID;
DO $subproject_policy_constraints$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'subprojects_policy_project_fk') THEN
        ALTER TABLE subprojects ADD CONSTRAINT subprojects_policy_project_fk
            FOREIGN KEY (project_policy_id, workspace_id)
            REFERENCES project_policies(id, workspace_id) ON DELETE RESTRICT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'subprojects_policy_version_fk') THEN
        ALTER TABLE subprojects ADD CONSTRAINT subprojects_policy_version_fk
            FOREIGN KEY (policy_version_id, project_policy_id)
            REFERENCES policy_versions(id, project_policy_id) ON DELETE RESTRICT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'subprojects_policy_pair_check') THEN
        ALTER TABLE subprojects ADD CONSTRAINT subprojects_policy_pair_check
            CHECK ((project_policy_id IS NULL) = (policy_version_id IS NULL));
    END IF;
END
$subproject_policy_constraints$;

ALTER TABLE subprojects ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS subprojects_workspace_member_select ON subprojects;
CREATE POLICY subprojects_workspace_member_select
    ON subprojects FOR SELECT
    USING (is_active_workspace_member(workspace_id));
DROP POLICY IF EXISTS subprojects_workspace_member_write ON subprojects;
CREATE POLICY subprojects_workspace_member_write
    ON subprojects FOR ALL
    USING (is_active_workspace_member(workspace_id))
    WITH CHECK (is_active_workspace_member(workspace_id));

CREATE OR REPLACE FUNCTION prevent_subproject_policy_mutation()
RETURNS TRIGGER LANGUAGE plpgsql AS $function$
BEGIN
    IF OLD.project_policy_id IS DISTINCT FROM NEW.project_policy_id
       OR OLD.policy_version_id IS DISTINCT FROM NEW.policy_version_id THEN
        RAISE EXCEPTION 'subproject policy references are immutable';
    END IF;
    RETURN NEW;
END
$function$;
DROP TRIGGER IF EXISTS subprojects_policy_immutable ON subprojects;
CREATE TRIGGER subprojects_policy_immutable
    BEFORE UPDATE ON subprojects FOR EACH ROW
    EXECUTE FUNCTION prevent_subproject_policy_mutation();

ALTER TABLE markets ADD COLUMN IF NOT EXISTS subproject_id UUID;
ALTER TABLE offers ADD COLUMN IF NOT EXISTS subproject_id UUID;
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS subproject_id UUID;

DO $constraints$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'markets_id_workspace_project_key'
    ) THEN
        ALTER TABLE markets ADD CONSTRAINT markets_id_workspace_project_key
            UNIQUE (id, workspace_id, project_id);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'offers_id_workspace_project_key'
    ) THEN
        ALTER TABLE offers ADD CONSTRAINT offers_id_workspace_project_key
            UNIQUE (id, workspace_id, project_id);
    END IF;
END
$constraints$;

ALTER TABLE markets
    DROP CONSTRAINT IF EXISTS markets_subproject_scope_fk;
ALTER TABLE markets
    ADD CONSTRAINT markets_subproject_scope_fk
        FOREIGN KEY (subproject_id, workspace_id, project_id)
        REFERENCES subprojects(id, workspace_id, project_id)
        ON DELETE RESTRICT NOT VALID;
ALTER TABLE offers
    DROP CONSTRAINT IF EXISTS offers_subproject_scope_fk;
ALTER TABLE offers
    ADD CONSTRAINT offers_subproject_scope_fk
        FOREIGN KEY (subproject_id, workspace_id, project_id)
        REFERENCES subprojects(id, workspace_id, project_id)
        ON DELETE RESTRICT NOT VALID;
ALTER TABLE campaigns
    DROP CONSTRAINT IF EXISTS campaigns_subproject_scope_fk,
    DROP CONSTRAINT IF EXISTS campaigns_market_project_scope_fk,
    DROP CONSTRAINT IF EXISTS campaigns_offer_project_scope_fk;
ALTER TABLE campaigns
    ADD CONSTRAINT campaigns_subproject_scope_fk
        FOREIGN KEY (subproject_id, workspace_id, project_id)
        REFERENCES subprojects(id, workspace_id, project_id)
        ON DELETE RESTRICT NOT VALID,
    ADD CONSTRAINT campaigns_market_project_scope_fk
        FOREIGN KEY (market_id, workspace_id, project_id)
        REFERENCES markets(id, workspace_id, project_id)
        ON DELETE RESTRICT NOT VALID,
    ADD CONSTRAINT campaigns_offer_project_scope_fk
        FOREIGN KEY (offer_id, workspace_id, project_id)
        REFERENCES offers(id, workspace_id, project_id)
        ON DELETE RESTRICT NOT VALID;

CREATE OR REPLACE FUNCTION validate_campaign_source_scope()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $function$
BEGIN
    IF NEW.source_id IS NOT NULL AND EXISTS (
        SELECT 1 FROM sources source
        WHERE source.id = NEW.source_id
          AND source.workspace_id = NEW.workspace_id
          AND source.project_id IS NOT NULL
          AND source.project_id <> NEW.project_id
    ) THEN
        RAISE EXCEPTION 'campaign source crosses project boundary' USING ERRCODE = '23503';
    END IF;
    RETURN NEW;
END
$function$;
DROP TRIGGER IF EXISTS campaigns_source_scope_trigger ON campaigns;
CREATE TRIGGER campaigns_source_scope_trigger
    BEFORE INSERT OR UPDATE OF source_id, project_id ON campaigns
    FOR EACH ROW EXECUTE FUNCTION validate_campaign_source_scope();

ALTER TABLE campaigns
    ADD COLUMN IF NOT EXISTS budget_scale SMALLINT NOT NULL DEFAULT 0;
ALTER TABLE campaigns
    DROP CONSTRAINT IF EXISTS campaigns_budget_scale_check;
ALTER TABLE campaigns
    ADD CONSTRAINT campaigns_budget_scale_check CHECK (budget_scale BETWEEN 0 AND 18);

ALTER TABLE action_proposals
    ADD COLUMN IF NOT EXISTS estimated_cost_scale SMALLINT NOT NULL DEFAULT 0;
ALTER TABLE action_proposals
    DROP CONSTRAINT IF EXISTS action_proposals_estimated_cost_scale_check;
ALTER TABLE action_proposals
    ADD CONSTRAINT action_proposals_estimated_cost_scale_check
        CHECK (estimated_cost_scale BETWEEN 0 AND 18);

CREATE OR REPLACE FUNCTION propose_action_c1_with_scale(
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
    p_estimated_cost_scale SMALLINT,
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
    selected action_proposals%ROWTYPE;
BEGIN
    IF p_estimated_cost_scale < 0 OR p_estimated_cost_scale > 18 THEN
        RAISE EXCEPTION 'unsupported money scale';
    END IF;
    SELECT * INTO selected FROM propose_action_c1(
        p_action_id, p_job_id, p_workspace_id, p_project_id, p_thread_id,
        p_action_domain, p_action_type, p_intent, p_rationale,
        p_expected_effect, p_payload, p_estimated_cost_minor, p_currency,
        p_risk_score, p_evidence, p_rollback_plan, p_auth_user_id,
        p_idempotency_key
    );
    IF selected.estimated_cost_scale <> 0
       AND selected.estimated_cost_scale <> p_estimated_cost_scale THEN
        RAISE EXCEPTION 'action idempotency conflict: money scale differs';
    END IF;
    UPDATE action_proposals
    SET estimated_cost_scale = p_estimated_cost_scale,
        policy_decision = policy_decision
            || jsonb_build_object('estimated_cost_scale', p_estimated_cost_scale)
    WHERE id = p_action_id;
    RETURN QUERY SELECT * FROM action_proposals WHERE id = p_action_id;
END
$function$;

COMMIT;
