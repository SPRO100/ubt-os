-- Runtime rollback: EXPANSION_V10=false.
-- Schema compensation preserves prior Phase 2-9 business history.
BEGIN;

DO $guard$
BEGIN
    IF EXISTS (SELECT 1 FROM usage_meter_events)
       OR EXISTS (SELECT 1 FROM saas_hardening_assessments)
       OR EXISTS (SELECT 1 FROM workspace_platform_profiles)
       OR EXISTS (SELECT 1 FROM workspace_risk_profiles)
       OR EXISTS (
            SELECT 1 FROM domain_groups
            WHERE NOT derived_from_existing
       )
       OR EXISTS (
            SELECT 1 FROM campaigns
            WHERE monetization_model_key IN (
                'HYBRID', 'USAGE_BASED', 'LICENSE', 'RENTAL', 'DONATION'
            )
       ) THEN
        RAISE EXCEPTION
            'Rollback blocked: Phase 10 expansion schema contains history';
    END IF;
END
$guard$;

DROP TRIGGER IF EXISTS tracking_domains_group_guard_v10
    ON tracking_domains;
DROP FUNCTION IF EXISTS enforce_tracking_domain_group_v10();

DROP FUNCTION IF EXISTS get_expansion_overview_v10(UUID, UUID);
DROP FUNCTION IF EXISTS evaluate_saas_hardening_v10(
    UUID, UUID, UUID, TEXT
);
DROP FUNCTION IF EXISTS record_usage_event_v10(
    UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
);
DROP FUNCTION IF EXISTS configure_risk_profile_v10(
    UUID, UUID, UUID, INTEGER, TEXT, JSONB
);
DROP FUNCTION IF EXISTS configure_domain_group_v10(
    UUID, UUID, UUID, INTEGER, JSONB
);
DROP FUNCTION IF EXISTS configure_workspace_platform_v10(
    UUID, UUID, TEXT, INTEGER, JSONB
);
DROP FUNCTION IF EXISTS manage_workspace_member_v10(
    UUID, UUID, UUID, TEXT, TEXT, TIMESTAMPTZ
);
DROP FUNCTION IF EXISTS assert_expansion_manager_v10(
    UUID, UUID, BOOLEAN
);

DROP TRIGGER IF EXISTS saas_hardening_assessments_append_only_v10
    ON saas_hardening_assessments;
DROP TRIGGER IF EXISTS usage_meter_events_append_only_v10
    ON usage_meter_events;
DROP FUNCTION IF EXISTS prevent_expansion_evidence_mutation_v10();

DROP TABLE IF EXISTS saas_hardening_assessments;
DROP TABLE IF EXISTS usage_meter_events;
DROP TABLE IF EXISTS workspace_risk_profiles;
DROP TABLE IF EXISTS domain_groups;
DROP TABLE IF EXISTS workspace_platform_profiles;
DROP TABLE IF EXISTS tariff_catalog;
DROP TABLE IF EXISTS platform_capability_catalog;

DELETE FROM monetization_models
WHERE model_key IN (
    'HYBRID', 'USAGE_BASED', 'LICENSE', 'RENTAL', 'DONATION'
);

COMMIT;
