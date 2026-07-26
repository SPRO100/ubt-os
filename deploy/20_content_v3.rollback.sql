-- Empty-only компенсация Phase 5. Runtime rollback: CONTENT_V3=false.
BEGIN;

DO $guard$
DECLARE table_name TEXT; row_count BIGINT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'brand_profiles', 'persona_profiles', 'claims', 'claim_evidence',
        'content_blueprints', 'content_blueprint_claims', 'master_creatives',
        'creative_revisions', 'creative_revision_claims', 'platform_variants',
        'account_editions', 'experiments', 'experiment_variants',
        'experiment_results', 'content_cost_events'
    ] LOOP
        IF to_regclass('public.' || table_name) IS NOT NULL THEN
            EXECUTE format('SELECT count(*) FROM %I', table_name) INTO row_count;
            IF row_count > 0 THEN
                RAISE EXCEPTION
                    'refusing Phase 5 compensation: % contains history',
                    table_name;
            END IF;
        END IF;
    END LOOP;
END
$guard$;

DROP FUNCTION IF EXISTS get_content_lineage_v5(UUID, UUID, UUID, UUID);
DROP FUNCTION IF EXISTS record_content_cost_v5(
    UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS record_experiment_result_v5(
    UUID, UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS add_experiment_variant_v5(
    UUID, UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS create_experiment_v5(UUID, UUID, UUID, UUID, JSONB);
DROP FUNCTION IF EXISTS create_account_edition_v5(
    UUID, UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS create_platform_variant_v5(
    UUID, UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS append_creative_revision_v5(
    UUID, UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS create_master_creative_v5(
    UUID, UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS create_content_blueprint_v5(
    UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS add_claim_evidence_v5(
    UUID, UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS create_claim_v5(UUID, UUID, UUID, UUID, JSONB);
DROP FUNCTION IF EXISTS create_persona_profile_v5(
    UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS create_brand_profile_v5(
    UUID, UUID, UUID, UUID, JSONB
);
DROP FUNCTION IF EXISTS assert_content_entity_v5(UUID, UUID, TEXT, UUID);
DROP FUNCTION IF EXISTS content_json_changed_keys_v5(JSONB, JSONB);

DROP TABLE IF EXISTS experiment_results;
DROP TABLE IF EXISTS experiment_variants;
DROP TABLE IF EXISTS experiments;
DROP TABLE IF EXISTS content_cost_events;
DROP TABLE IF EXISTS account_editions;
DROP TABLE IF EXISTS platform_variants;
DROP TABLE IF EXISTS creative_revision_claims;
DROP TABLE IF EXISTS creative_revisions;
DROP TABLE IF EXISTS master_creatives;
DROP TABLE IF EXISTS content_blueprint_claims;
DROP TABLE IF EXISTS content_blueprints;
DROP TABLE IF EXISTS claim_evidence;
DROP TABLE IF EXISTS claims;
DROP TABLE IF EXISTS persona_profiles;
DROP TABLE IF EXISTS brand_profiles;
DROP FUNCTION IF EXISTS prevent_content_history_mutation_v5();

COMMIT;
