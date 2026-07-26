-- Empty-only компенсация Phase 4. Runtime rollback: PROJECT_BRAIN_V4=false.
BEGIN;

DO $guard$
DECLARE table_name TEXT; row_count BIGINT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'workspace_learning_settings', 'knowledge_sources', 'knowledge_items',
        'knowledge_relations', 'knowledge_conflicts', 'knowledge_snapshots',
        'learning_runs', 'research_queue', 'experiment_learning_events'
    ] LOOP
        IF to_regclass('public.' || table_name) IS NOT NULL THEN
            EXECUTE format('SELECT count(*) FROM %I', table_name) INTO row_count;
            IF row_count > 0 THEN
                RAISE EXCEPTION
                    'refusing Phase 4 compensation: % contains history',
                    table_name;
            END IF;
        END IF;
    END LOOP;
    IF to_regclass('public.jobs') IS NOT NULL
       AND EXISTS (
            SELECT 1 FROM jobs WHERE job_type = 'project_brain.nightly'
       ) THEN
        RAISE EXCEPTION
            'refusing Phase 4 compensation: Project Brain jobs contain history';
    END IF;
END
$guard$;

DROP FUNCTION IF EXISTS record_experiment_learning_v4(
    UUID, UUID, UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS finish_learning_run_v4(
    UUID, TEXT, INTEGER, INTEGER, JSONB, TEXT
);
DROP FUNCTION IF EXISTS finish_research_item_v4(
    UUID, UUID, TEXT, BIGINT, TEXT
);
DROP FUNCTION IF EXISTS start_learning_run_v4(UUID, UUID, TEXT);
DROP FUNCTION IF EXISTS claim_project_brain_job_v4(TEXT, INTEGER);
DROP FUNCTION IF EXISTS schedule_due_learning_runs_v4(TIMESTAMPTZ, INTEGER);
DROP FUNCTION IF EXISTS schedule_learning_run_v4(
    UUID, UUID, UUID, UUID, UUID, TEXT
);
DROP FUNCTION IF EXISTS seed_research_queue_v4(UUID);
DROP FUNCTION IF EXISTS upsert_learning_settings_v4(UUID, UUID, JSONB);
DROP FUNCTION IF EXISTS bootstrap_project_brain_v4(UUID, UUID, UUID, UUID);
DROP FUNCTION IF EXISTS search_project_knowledge_v4(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER
);
DROP FUNCTION IF EXISTS verify_knowledge_item_v4(UUID, UUID, UUID, UUID, TEXT);
DROP FUNCTION IF EXISTS record_knowledge_item_v4(
    UUID, UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS assert_workspace_read_access_v4(UUID, UUID);

DROP TABLE IF EXISTS experiment_learning_events;
DROP TABLE IF EXISTS knowledge_relations;
DROP TABLE IF EXISTS knowledge_conflicts;
DROP TABLE IF EXISTS knowledge_snapshots;
DROP TABLE IF EXISTS research_queue;
DROP TABLE IF EXISTS learning_runs;
DROP TABLE IF EXISTS knowledge_items;
DROP TABLE IF EXISTS knowledge_sources;
DROP TABLE IF EXISTS workspace_learning_settings;
DROP FUNCTION IF EXISTS prevent_project_brain_history_mutation_v4();

COMMIT;
