-- Empty-only Phase 8 compensation.
-- Runtime rollback: TELEGRAM_V2=false and DASHBOARD_V3=false.
BEGIN;

DO $guard$
DECLARE
    phase8_table_name TEXT;
    row_count BIGINT;
    phase8_alert_count BIGINT;
BEGIN
    FOREACH phase8_table_name IN ARRAY ARRAY[
        'telegram_contexts', 'telegram_interactions',
        'telegram_confirmations', 'reports', 'report_deliveries',
        'integration_health'
    ] LOOP
        IF to_regclass('public.' || phase8_table_name) IS NOT NULL THEN
            EXECUTE format('SELECT count(*) FROM %I', phase8_table_name)
                INTO row_count;
            IF row_count > 0 THEN
                RAISE EXCEPTION
                    'refusing Phase 8 compensation: % contains history',
                    phase8_table_name;
            END IF;
        END IF;
    END LOOP;
    IF to_regclass('public.alerts') IS NOT NULL
       AND EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'alerts'
              AND column_name = 'dedupe_key'
       ) THEN
        SELECT count(*) INTO phase8_alert_count
        FROM alerts
        WHERE dedupe_key IS NOT NULL
           OR cause IS NOT NULL
           OR recommended_action IS NOT NULL
           OR version <> 1;
        IF phase8_alert_count > 0 THEN
            RAISE EXCEPTION
                'refusing Phase 8 compensation: alerts contain Phase 8 history';
        END IF;
    END IF;
END
$guard$;

DROP FUNCTION IF EXISTS get_project_360_v8(UUID, UUID, UUID);
DROP FUNCTION IF EXISTS get_today_v8(UUID, UUID);
DROP FUNCTION IF EXISTS fail_report_delivery_v8(UUID, TEXT);
DROP FUNCTION IF EXISTS complete_report_delivery_v8(UUID, TEXT);
DROP FUNCTION IF EXISTS claim_report_delivery_v8(TEXT);
DROP FUNCTION IF EXISTS fail_report_v8(UUID, UUID, UUID, TEXT, TEXT);
DROP FUNCTION IF EXISTS generate_report_v8(UUID, UUID, TEXT);
DROP FUNCTION IF EXISTS schedule_report_v8(
    UUID, UUID, UUID, UUID, UUID, UUID, TEXT,
    TIMESTAMPTZ, TIMESTAMPTZ, TEXT, TEXT, TEXT, JSONB
);
DROP FUNCTION IF EXISTS upsert_integration_health_v8(
    UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, JSONB, TEXT
);
DROP FUNCTION IF EXISTS transition_alert_v8(
    UUID, UUID, UUID, INTEGER, TEXT
);
DROP FUNCTION IF EXISTS open_alert_v8(
    UUID, UUID, UUID, TEXT, TEXT, TEXT, UUID,
    TEXT, TEXT, TEXT, TEXT, TEXT, JSONB
);
DROP FUNCTION IF EXISTS confirm_telegram_action_v8(
    UUID, UUID, UUID, BIGINT, BIGINT, BIGINT, BIGINT,
    TEXT, TEXT, TEXT
);
DROP FUNCTION IF EXISTS create_telegram_confirmation_v8(
    UUID, UUID, BIGINT, BIGINT, BIGINT, BIGINT, UUID,
    TEXT, TEXT, TEXT, INTEGER
);
DROP FUNCTION IF EXISTS append_telegram_message_v8(
    UUID, UUID, BIGINT, BIGINT, BIGINT, BIGINT, TEXT, TEXT
);
DROP FUNCTION IF EXISTS record_telegram_interaction_v8(
    UUID, BIGINT, BIGINT, BIGINT, BIGINT,
    TEXT, TEXT, TEXT, TEXT, TEXT
);
DROP FUNCTION IF EXISTS switch_telegram_context_v8(
    UUID, UUID, BIGINT, BIGINT, BIGINT, BIGINT,
    UUID, UUID, TEXT
);
DROP FUNCTION IF EXISTS list_telegram_projects_v8(BIGINT);
DROP FUNCTION IF EXISTS get_telegram_context_v8(BIGINT);
DROP FUNCTION IF EXISTS resolve_telegram_identity_v8(BIGINT);

DROP TRIGGER IF EXISTS telegram_interactions_append_only_v8
    ON telegram_interactions;
DROP FUNCTION IF EXISTS prevent_phase8_interaction_mutation();

DROP TABLE IF EXISTS report_deliveries;
DROP TABLE IF EXISTS telegram_confirmations;
DROP TABLE IF EXISTS telegram_interactions;
DROP TABLE IF EXISTS telegram_contexts;
DROP TABLE IF EXISTS integration_health;
DROP TABLE IF EXISTS reports;

DROP INDEX IF EXISTS idx_alerts_open_dedupe_v8;
ALTER TABLE alerts
    DROP COLUMN IF EXISTS dedupe_key,
    DROP COLUMN IF EXISTS cause,
    DROP COLUMN IF EXISTS recommended_action,
    DROP COLUMN IF EXISTS updated_at,
    DROP COLUMN IF EXISTS version;

COMMIT;
