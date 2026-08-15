-- Guarded rollback for migration 32.
BEGIN;

DO $guard$
BEGIN
    IF to_regclass('public.action_proposals') IS NULL
       OR to_regclass('public.approvals') IS NULL THEN
        RAISE EXCEPTION
            'Migration 32 must be applied before rollback 32';
    END IF;

    IF EXISTS (
        SELECT 1 FROM action_proposals
        WHERE status = 'revision_requested'
    ) OR EXISTS (
        SELECT 1 FROM approvals
        WHERE decision = 'revised'
    ) THEN
        RAISE EXCEPTION
            'rollback 32 refused: decision-only revision data exists';
    END IF;
END
$guard$;

DROP FUNCTION IF EXISTS decide_project_scoped_action_v1(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT
);

ALTER TABLE action_proposals
    DROP CONSTRAINT IF EXISTS action_proposals_status_check;
ALTER TABLE action_proposals
    ADD CONSTRAINT action_proposals_status_check
    CHECK (status IN (
        'needs_approval', 'approved', 'queued', 'running', 'succeeded',
        'partially_succeeded', 'failed', 'paused', 'evaluated', 'blocked',
        'rejected', 'cancelled'
    ));

ALTER TABLE approvals
    DROP CONSTRAINT IF EXISTS approvals_decision_check;
ALTER TABLE approvals
    ADD CONSTRAINT approvals_decision_check
    CHECK (decision IN ('approved', 'rejected'));

COMMIT;
