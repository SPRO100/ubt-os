-- Empty-only compensation for Phase 6. Runtime rollback: PUBLICATION_V6=false.
BEGIN;

DO $guard$
DECLARE
    table_name TEXT;
    row_count BIGINT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'platform_connections', 'fleet_accounts', 'account_health_events',
        'calendar_slots', 'publication_jobs', 'publication_attempts',
        'platform_posts', 'post_metric_snapshots', 'alerts'
    ] LOOP
        IF to_regclass('public.' || table_name) IS NOT NULL THEN
            EXECUTE format('SELECT count(*) FROM %I', table_name)
                INTO row_count;
            IF row_count > 0 THEN
                RAISE EXCEPTION
                    'refusing Phase 6 compensation: % contains history',
                    table_name;
            END IF;
        END IF;
    END LOOP;
END
$guard$;

DROP FUNCTION IF EXISTS get_publication_job_v6(UUID, UUID, UUID, UUID);
DROP FUNCTION IF EXISTS record_post_metrics_v6(
    UUID, UUID, UUID, UUID, TEXT, JSONB
);
DROP FUNCTION IF EXISTS cancel_publication_v6(
    UUID, UUID, UUID, UUID, INTEGER, TEXT
);
DROP FUNCTION IF EXISTS retry_publication_v6(
    UUID, UUID, UUID, UUID, UUID, INTEGER, TEXT
);
DROP FUNCTION IF EXISTS fail_publication_v6(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, BOOLEAN, JSONB
);
DROP FUNCTION IF EXISTS confirm_publication_v6(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, JSONB
);
DROP FUNCTION IF EXISTS defer_publication_job_v6(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, INTEGER
);
DROP FUNCTION IF EXISTS get_publication_delivery_v6(UUID);
DROP FUNCTION IF EXISTS claim_publication_job_v6(TEXT, INTEGER);
DROP FUNCTION IF EXISTS sync_publication_terminal_jobs_v6();
DROP FUNCTION IF EXISTS approve_publication_v6(
    UUID, UUID, UUID, UUID, UUID, INTEGER
);
DROP FUNCTION IF EXISTS create_publication_draft_v6(
    UUID, UUID, UUID, UUID, UUID, UUID, UUID, TEXT, JSONB
);
DROP FUNCTION IF EXISTS reserve_calendar_slot_v6(
    UUID, UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS record_account_health_v6(
    UUID, UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS create_fleet_account_v6(
    UUID, UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS update_platform_connection_v6(
    UUID, UUID, UUID, UUID, INTEGER, JSONB
);
DROP FUNCTION IF EXISTS create_platform_connection_v6(
    UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS assert_publication_owner_v6(UUID, UUID);

DROP TABLE IF EXISTS post_metric_snapshots;
DROP TABLE IF EXISTS platform_posts;
DROP TABLE IF EXISTS publication_attempts;
DROP TABLE IF EXISTS publication_jobs;
DROP TABLE IF EXISTS calendar_slots;
DROP TABLE IF EXISTS account_health_events;
DROP TABLE IF EXISTS alerts;
DROP TABLE IF EXISTS fleet_accounts;
DROP TABLE IF EXISTS platform_connections;
DROP FUNCTION IF EXISTS prevent_publication_history_mutation_v6();

COMMIT;
