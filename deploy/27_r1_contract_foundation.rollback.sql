-- Guarded rollback for R1 additive contract foundation.
BEGIN;

ALTER TABLE action_proposals
    DROP CONSTRAINT IF EXISTS action_proposals_estimated_cost_scale_check,
    DROP COLUMN IF EXISTS estimated_cost_scale;
ALTER TABLE campaigns
    DROP CONSTRAINT IF EXISTS campaigns_budget_scale_check,
    DROP COLUMN IF EXISTS budget_scale;

COMMIT;
