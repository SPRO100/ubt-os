-- Guarded rollback for R2 migration 28. Never remove evidence-bearing data implicitly.
BEGIN;
DO $guard$
BEGIN
    EXECUTE 'ALTER TABLE r2_migration_28_ownership NO FORCE ROW LEVEL SECURITY';
    IF NOT EXISTS (SELECT 1 FROM r2_migration_28_ownership WHERE migration_id = '28') THEN
        RAISE EXCEPTION 'R2 rollback refused: ownership ledger is absent';
    END IF;
    IF obj_description('r2_migration_28_ownership'::regclass, 'pg_class') <> 'UBT-OS R2 migration 28 ownership ledger' THEN
        RAISE EXCEPTION 'R2 rollback refused: ownership ledger marker is absent or foreign';
    END IF;
    IF obj_description('brain_documents'::regclass, 'pg_class') <> 'UBT-OS R2 migration 28 owned table'
       OR obj_description('brain_candidates'::regclass, 'pg_class') <> 'UBT-OS R2 migration 28 owned table'
       OR obj_description('brain_data_gaps'::regclass, 'pg_class') <> 'UBT-OS R2 migration 28 owned table'
       OR obj_description('brain_runs'::regclass, 'pg_class') <> 'UBT-OS R2 migration 28 owned table' THEN
        RAISE EXCEPTION 'R2 rollback refused: Project Brain Core ownership markers are absent or foreign';
    END IF;
    IF EXISTS (SELECT 1 FROM brain_documents)
       OR EXISTS (SELECT 1 FROM brain_candidates)
       OR EXISTS (SELECT 1 FROM brain_data_gaps)
       OR EXISTS (SELECT 1 FROM brain_runs) THEN
        RAISE EXCEPTION 'R2 rollback refused: Project Brain Core data exists';
    END IF;
END
$guard$;
DROP TABLE IF EXISTS brain_runs, brain_data_gaps, brain_candidates, brain_documents;
DROP TABLE IF EXISTS r2_migration_28_ownership;
COMMIT;
