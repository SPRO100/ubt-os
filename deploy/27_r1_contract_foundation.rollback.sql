-- Guarded rollback for R1 additive contract foundation.
BEGIN;

DO $guard$
BEGIN
    IF (
        SELECT col_description('campaigns'::regclass, attnum)
        FROM pg_attribute
        WHERE attrelid = 'campaigns'::regclass AND attname = 'budget_scale'
    ) IS DISTINCT FROM 'R1 migration 27 owned column'
    OR (
        SELECT col_description('action_proposals'::regclass, attnum)
        FROM pg_attribute
        WHERE attrelid = 'action_proposals'::regclass AND attname = 'estimated_cost_scale'
    ) IS DISTINCT FROM 'R1 migration 27 owned column' THEN
        RAISE EXCEPTION 'R1 rollback refused: migration ownership marker is absent';
    END IF;
    IF EXISTS (SELECT 1 FROM subprojects) THEN
        RAISE EXCEPTION 'R1 rollback refused: subprojects contain data';
    END IF;
    IF EXISTS (SELECT 1 FROM campaigns WHERE budget_scale <> 0)
       OR EXISTS (SELECT 1 FROM action_proposals WHERE estimated_cost_scale <> 0)
    THEN
        RAISE EXCEPTION 'R1 rollback refused: non-default money scale is in use';
    END IF;
END
$guard$;

DROP TRIGGER IF EXISTS campaigns_source_scope_trigger ON campaigns;
DROP TRIGGER IF EXISTS offers_source_scope_trigger ON offers;
DROP TRIGGER IF EXISTS subprojects_policy_scope ON subprojects;
DROP TRIGGER IF EXISTS subprojects_policy_immutable ON subprojects;
DROP FUNCTION IF EXISTS validate_campaign_source_scope();
DROP FUNCTION IF EXISTS validate_offer_source_scope();
DROP FUNCTION IF EXISTS validate_subproject_policy_scope();
DROP FUNCTION IF EXISTS prevent_subproject_policy_mutation();
DROP FUNCTION IF EXISTS propose_action_c1_with_scale(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, JSONB,
    BIGINT, SMALLINT, TEXT, INTEGER, JSONB, TEXT, UUID, TEXT
);
ALTER TABLE campaigns
    DROP CONSTRAINT IF EXISTS campaigns_subproject_scope_fk,
    DROP CONSTRAINT IF EXISTS campaigns_market_project_scope_fk,
    DROP CONSTRAINT IF EXISTS campaigns_offer_project_scope_fk;
REVOKE ALL ON FUNCTION propose_action_c1_with_scale(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, JSONB,
    BIGINT, SMALLINT, TEXT, INTEGER, JSONB, TEXT, UUID, TEXT
) FROM service_role;
REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLE subprojects FROM service_role;
DROP FUNCTION IF EXISTS list_thread_actions_c1(UUID, UUID, INTEGER);
ALTER TABLE offers DROP CONSTRAINT IF EXISTS offers_subproject_scope_fk;
ALTER TABLE markets DROP CONSTRAINT IF EXISTS markets_subproject_scope_fk;
ALTER TABLE campaigns DROP COLUMN IF EXISTS subproject_id;
ALTER TABLE offers DROP COLUMN IF EXISTS subproject_id;
ALTER TABLE markets DROP COLUMN IF EXISTS subproject_id;
ALTER TABLE offers DROP CONSTRAINT IF EXISTS offers_id_workspace_project_key;
ALTER TABLE markets DROP CONSTRAINT IF EXISTS markets_id_workspace_project_key;
DROP TABLE IF EXISTS subprojects;

ALTER TABLE action_proposals
    DROP CONSTRAINT IF EXISTS action_proposals_estimated_cost_scale_check,
    DROP COLUMN IF EXISTS estimated_cost_scale;
ALTER TABLE campaigns
    DROP CONSTRAINT IF EXISTS campaigns_budget_scale_check,
    DROP COLUMN IF EXISTS budget_scale;

COMMIT;
