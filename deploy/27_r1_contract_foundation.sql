-- R1 additive contract foundation: explicit money scale and canonical subproject mapping.
-- Run with ON_ERROR_STOP=1 after migrations 16 and 26. No flags or external side effects.
BEGIN;

COMMENT ON TABLE markets IS
    'Canonical v3 Subproject: project-local GEO/language/timezone and policy boundary';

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

COMMIT;
