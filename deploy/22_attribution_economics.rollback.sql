-- Empty-only compensation for Phase 7. Runtime rollback: ATTRIBUTION_V7=false.
BEGIN;

DO $guard$
DECLARE
    table_name TEXT;
    row_count BIGINT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'tracking_domains', 'tracking_links', 'tracking_rate_buckets',
        'click_events', 'conversion_event_definitions',
        'conversion_events', 'attribution_results', 'payout_events',
        'lead_events', 'provider_catalog', 'provider_benchmarks',
        'exchange_rates', 'cost_events', 'project_economics_snapshots'
    ] LOOP
        IF to_regclass('public.' || table_name) IS NOT NULL THEN
            EXECUTE format('SELECT count(*) FROM %I', table_name)
                INTO row_count;
            IF row_count > 0 THEN
                RAISE EXCEPTION
                    'refusing Phase 7 compensation: % contains history',
                    table_name;
            END IF;
        END IF;
    END LOOP;
END
$guard$;

DROP FUNCTION IF EXISTS get_attribution_economics_report_v7(
    UUID, UUID, UUID, TIMESTAMPTZ, TIMESTAMPTZ, TEXT
);
DROP FUNCTION IF EXISTS capture_project_economics_v7(
    UUID, UUID, UUID, UUID, TIMESTAMPTZ, TIMESTAMPTZ, TEXT
);
DROP FUNCTION IF EXISTS record_cost_event_v7(
    UUID, UUID, UUID, UUID, TEXT, JSONB
);
DROP FUNCTION IF EXISTS record_exchange_rate_v7(
    UUID, UUID, UUID, TEXT, JSONB
);
DROP FUNCTION IF EXISTS record_provider_benchmark_v7(
    UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS update_provider_v7(
    UUID, UUID, UUID, INTEGER, JSONB
);
DROP FUNCTION IF EXISTS create_provider_v7(UUID, UUID, UUID, JSONB);
DROP FUNCTION IF EXISTS ingest_lead_v7(
    UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
);
DROP FUNCTION IF EXISTS ingest_conversion_v7(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
);
DROP FUNCTION IF EXISTS record_tracking_click_v7(
    UUID, TEXT, TEXT, TIMESTAMPTZ, TEXT, TEXT, TEXT,
    JSONB, JSONB, JSONB, JSONB
);
DROP FUNCTION IF EXISTS create_conversion_definition_v7(
    UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS update_tracking_link_v7(
    UUID, UUID, UUID, UUID, INTEGER, JSONB
);
DROP FUNCTION IF EXISTS create_tracking_link_v7(
    UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS update_tracking_domain_v7(
    UUID, UUID, UUID, INTEGER, JSONB
);
DROP FUNCTION IF EXISTS create_tracking_domain_v7(
    UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS assert_attribution_owner_v7(UUID, UUID);

DROP TABLE IF EXISTS project_economics_snapshots;
DROP TABLE IF EXISTS cost_events;
DROP TABLE IF EXISTS exchange_rates;
DROP TABLE IF EXISTS provider_benchmarks;
DROP TABLE IF EXISTS provider_catalog;
DROP TABLE IF EXISTS lead_events;
DROP TABLE IF EXISTS payout_events;
DROP TABLE IF EXISTS attribution_results;
DROP TABLE IF EXISTS conversion_events;
DROP TABLE IF EXISTS conversion_event_definitions;
DROP TABLE IF EXISTS click_events;
DROP TABLE IF EXISTS tracking_rate_buckets;
DROP TABLE IF EXISTS tracking_links;
DROP TABLE IF EXISTS tracking_domains;
DROP FUNCTION IF EXISTS prevent_attribution_history_mutation_v7();

COMMIT;
