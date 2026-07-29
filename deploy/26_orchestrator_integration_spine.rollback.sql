-- Compensation for Completion Phase C1.
-- Refuses destructive rollback after C1 data has been created.
BEGIN;

DO $rollback_guard$
DECLARE
    has_c1_data BOOLEAN := FALSE;
    has_extended_currency BOOLEAN := FALSE;
BEGIN
    SELECT
        EXISTS (
            SELECT 1 FROM campaigns
            WHERE budget_currency IS NOT NULL
              AND char_length(btrim(budget_currency::TEXT)) > 3
        )
        OR EXISTS (
            SELECT 1 FROM action_proposals
            WHERE currency IS NOT NULL
              AND char_length(btrim(currency::TEXT)) > 3
        )
    INTO has_extended_currency;
    IF has_extended_currency THEN
        RAISE EXCEPTION
            'C1 rollback refused: reconcile extended currency data first';
    END IF;
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'conversation_messages'
          AND column_name = 'metadata'
    ) THEN
        EXECUTE
            'SELECT EXISTS (SELECT 1 FROM conversation_messages '
            || 'WHERE metadata <> ''{}''::jsonb)'
        INTO has_c1_data;
    END IF;
    IF NOT has_c1_data AND EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'action_proposals'
          AND column_name = 'rationale'
    ) THEN
        EXECUTE
            'SELECT EXISTS (SELECT 1 FROM action_proposals '
            || 'WHERE project_id IS NULL '
            || 'OR rationale <> '
            || '''Legacy action without an explicit rationale'' '
            || 'OR expected_effect <> '
            || '''Legacy action without an explicit expected effect'' '
            || 'OR evidence <> ''{}''::jsonb '
            || 'OR rollback_plan <> '
            || '''Disable ORCHESTRATOR_V3 and reconcile the durable action'')'
        INTO has_c1_data;
    END IF;
    IF NOT has_c1_data AND EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'action_executions'
          AND column_name = 'attempt_no'
    ) THEN
        EXECUTE
            'SELECT EXISTS (SELECT 1 FROM action_executions '
            || 'WHERE attempt_no <> 1)'
        INTO has_c1_data;
    END IF;
    IF has_c1_data THEN
        RAISE EXCEPTION
            'C1 rollback refused: reconcile conversation/action data first';
    END IF;
END
$rollback_guard$;

DROP FUNCTION IF EXISTS set_project_status_from_action_c1(UUID, TEXT);
DROP FUNCTION IF EXISTS activate_policy_from_action_c1(UUID);
DROP FUNCTION IF EXISTS create_project_from_action_c1(UUID);
DROP FUNCTION IF EXISTS start_action_execution_c1(UUID, UUID, UUID, TEXT, INTEGER);
DROP FUNCTION IF EXISTS claim_orchestrator_action_c1(TEXT, INTEGER);
DROP FUNCTION IF EXISTS confirm_telegram_action_c1(
    UUID, UUID, UUID, BIGINT, BIGINT, BIGINT, BIGINT, TEXT, TEXT, TEXT
);
DROP FUNCTION IF EXISTS create_telegram_confirmation_c1(
    UUID, UUID, BIGINT, BIGINT, BIGINT, BIGINT, UUID, TEXT, TEXT, TEXT, INTEGER
);
DROP FUNCTION IF EXISTS set_orchestrator_pause_c1(UUID, UUID, BOOLEAN, TEXT);
DROP FUNCTION IF EXISTS decide_action_c1(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT
);
DROP FUNCTION IF EXISTS propose_action_c1(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, JSONB,
    BIGINT, TEXT, INTEGER, JSONB, TEXT, UUID, TEXT
);
DROP FUNCTION IF EXISTS enqueue_action_job_c1(action_proposals, UUID, TEXT);
DROP FUNCTION IF EXISTS list_thread_actions_c1(UUID, UUID, INTEGER);
DROP FUNCTION IF EXISTS record_conversation_turn_c1(
    UUID, UUID, UUID, UUID, TEXT, TEXT, JSONB, UUID
);
DROP FUNCTION IF EXISTS get_conversation_context_c1(UUID, UUID);

DROP INDEX IF EXISTS idx_action_executions_job_attempt;
ALTER TABLE action_executions
    DROP CONSTRAINT IF EXISTS action_executions_attempt_check,
    DROP COLUMN IF EXISTS attempt_no;
DO $restore_job_unique$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'action_executions'::regclass
          AND conname = 'action_executions_job_id_key'
    ) THEN
        ALTER TABLE action_executions
            ADD CONSTRAINT action_executions_job_id_key UNIQUE (job_id);
    END IF;
END
$restore_job_unique$;

ALTER TABLE action_proposals
    DROP CONSTRAINT IF EXISTS action_proposals_currency_code_check,
    DROP CONSTRAINT IF EXISTS action_proposals_currency_check;
ALTER TABLE action_proposals
    ALTER COLUMN currency TYPE CHAR(3)
    USING btrim(currency::TEXT);
ALTER TABLE action_proposals
    ADD CONSTRAINT action_proposals_currency_check CHECK (
        currency IS NULL OR currency ~ '^[A-Z]{3}$'
    );

ALTER TABLE action_proposals
    DROP CONSTRAINT IF EXISTS action_proposals_c1_explanation_check,
    DROP COLUMN IF EXISTS rationale,
    DROP COLUMN IF EXISTS expected_effect,
    DROP COLUMN IF EXISTS evidence,
    DROP COLUMN IF EXISTS rollback_plan,
    ALTER COLUMN project_id SET NOT NULL,
    ALTER COLUMN policy_version_id SET NOT NULL,
    ALTER COLUMN project_policy_id SET NOT NULL;

ALTER TABLE campaigns
    DROP CONSTRAINT IF EXISTS campaigns_budget_check;
ALTER TABLE campaigns
    ALTER COLUMN budget_currency TYPE CHAR(3)
    USING btrim(budget_currency::TEXT);
ALTER TABLE campaigns
    ADD CONSTRAINT campaigns_budget_check CHECK (
        (budget_minor IS NULL AND budget_currency IS NULL)
        OR (
            budget_minor >= 0
            AND budget_currency ~ '^[A-Z]{3}$'
        )
    );

ALTER TABLE conversation_messages
    DROP CONSTRAINT IF EXISTS conversation_messages_metadata_check,
    DROP COLUMN IF EXISTS metadata;

COMMIT;
