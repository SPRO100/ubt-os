-- Empty-only compensation for Phase 3. Runtime rollback is ORCHESTRATOR_V3=false.
BEGIN;

DO $guard$
DECLARE table_name TEXT; row_count BIGINT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'conversation_threads', 'conversation_messages', 'action_proposals',
        'approvals', 'action_executions', 'audit_events',
        'orchestrator_control_state'
    ] LOOP
        IF to_regclass('public.' || table_name) IS NOT NULL THEN
            EXECUTE format('SELECT count(*) FROM %I', table_name) INTO row_count;
            IF row_count > 0 THEN
                RAISE EXCEPTION 'refusing Phase 3 compensation: % contains history',
                    table_name;
            END IF;
        END IF;
    END LOOP;
END
$guard$;

DROP FUNCTION IF EXISTS finish_action_execution_v3(UUID, UUID, TEXT, JSONB, TEXT);
DROP FUNCTION IF EXISTS start_action_execution_v3(UUID, UUID, UUID, TEXT);
DROP FUNCTION IF EXISTS claim_orchestrator_action_v3(TEXT, INTEGER);
DROP FUNCTION IF EXISTS set_orchestrator_pause_v3(UUID, UUID, BOOLEAN, TEXT);
DROP FUNCTION IF EXISTS decide_action_v3(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT);
DROP FUNCTION IF EXISTS propose_action_v3(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, BIGINT, TEXT, INTEGER, UUID, TEXT);
DROP FUNCTION IF EXISTS append_conversation_message_v3(UUID, UUID, UUID, TEXT, TEXT, UUID);
DROP FUNCTION IF EXISTS create_conversation_thread_v3(UUID, UUID, UUID, TEXT, TEXT, UUID);
DROP FUNCTION IF EXISTS enqueue_action_job_v3(action_proposals, UUID, TEXT);

ALTER TABLE jobs DROP CONSTRAINT IF EXISTS jobs_action_proposal_workspace_fk;
ALTER TABLE jobs DROP COLUMN IF EXISTS action_proposal_id;

DROP TABLE IF EXISTS action_executions;
DROP TABLE IF EXISTS approvals;
DROP TABLE IF EXISTS audit_events;
DROP TABLE IF EXISTS conversation_messages;
DROP TABLE IF EXISTS orchestrator_control_state;
DROP TABLE IF EXISTS action_proposals;
DROP TABLE IF EXISTS conversation_threads;
DROP FUNCTION IF EXISTS prevent_orchestrator_history_mutation_v3();

COMMIT;
