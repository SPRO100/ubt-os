-- Runtime rollback: WHITE_PILOTS_V9=false.
-- Schema compensation is intentionally empty-only.
BEGIN;

DO $guard$
BEGIN
    IF EXISTS (SELECT 1 FROM white_pilot_canary_runs)
       OR EXISTS (SELECT 1 FROM backup_restore_rehearsals)
       OR EXISTS (SELECT 1 FROM white_pilot_profiles) THEN
        RAISE EXCEPTION
            'Rollback blocked: Phase 9 white pilot schema contains history';
    END IF;
END
$guard$;

DROP FUNCTION IF EXISTS get_white_pilot_program_gate_v9(UUID, UUID);
DROP FUNCTION IF EXISTS evaluate_white_pilot_v9(
    UUID, UUID, UUID, UUID, TEXT
);
DROP FUNCTION IF EXISTS enhance_white_pilot_report_v9(UUID);
DROP FUNCTION IF EXISTS record_backup_restore_rehearsal_v9(
    UUID, UUID, UUID, TEXT, JSONB
);
DROP FUNCTION IF EXISTS ingest_white_pilot_lead_v9(
    UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
);
DROP FUNCTION IF EXISTS configure_white_pilot_v9(
    UUID, UUID, UUID, UUID, INTEGER, JSONB
);
DROP FUNCTION IF EXISTS assert_white_pilot_manager_v9(UUID, UUID);

DROP TRIGGER IF EXISTS white_pilot_canary_runs_append_only_v9
    ON white_pilot_canary_runs;
DROP TRIGGER IF EXISTS backup_restore_rehearsals_append_only_v9
    ON backup_restore_rehearsals;
DROP FUNCTION IF EXISTS prevent_white_pilot_evidence_mutation_v9();

DROP TABLE IF EXISTS white_pilot_canary_runs;
DROP TABLE IF EXISTS backup_restore_rehearsals;
DROP TABLE IF EXISTS white_pilot_profiles;

COMMIT;
