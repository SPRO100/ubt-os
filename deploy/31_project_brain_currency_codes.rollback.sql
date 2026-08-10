-- Guarded rollback for migration 31.
-- A rollback is refused while any Project Brain monetary value needs more
-- than three characters; silently truncating USDT would corrupt history.
BEGIN;

DO $guard$
BEGIN
    IF to_regclass('public.workspace_learning_settings') IS NULL
       OR to_regclass('public.learning_runs') IS NULL
       OR to_regclass('public.experiment_learning_events') IS NULL THEN
        RAISE EXCEPTION
            'Project Brain migration 19 must be applied before rollback 31';
    END IF;

    IF EXISTS (
        SELECT 1 FROM workspace_learning_settings
        WHERE char_length(btrim(currency)) > 3
    ) OR EXISTS (
        SELECT 1 FROM learning_runs
        WHERE char_length(btrim(currency)) > 3
    ) OR EXISTS (
        SELECT 1 FROM experiment_learning_events
        WHERE char_length(btrim(cost_currency)) > 3
    ) THEN
        RAISE EXCEPTION
            'rollback 31 refused: Project Brain contains an extended currency code';
    END IF;
END
$guard$;

-- Restore the migration 19 RPC guard as part of rollback. The function is
-- read from PostgreSQL rather than copied here so unrelated security and
-- validation changes in its body are not silently overwritten.
DO $function_restore$
DECLARE
    definition TEXT;
    restored_definition TEXT;
BEGIN
    -- See migration 31's matching comment: named parameters mean
    -- pg_get_function_identity_arguments() never equals a bare
    -- "uuid, uuid, ..." string, so this matches by name and argument count.
    SELECT pg_get_functiondef(p.oid)
      INTO definition
      FROM pg_proc p
      JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname = 'public'
       AND p.proname = 'record_experiment_learning_v4'
       AND p.pronargs = 7;
    IF definition IS NULL THEN
        RAISE EXCEPTION
            'record_experiment_learning_v4 must be present before rollback 31';
    END IF;
    restored_definition := replace(
        definition,
        '!~ ''^[A-Z0-9]{3,12}$''',
        '!~ ''^[A-Z]{3}$'''
    );
    IF restored_definition <> definition THEN
        EXECUTE restored_definition;
    END IF;
END
$function_restore$;

ALTER TABLE workspace_learning_settings
    DROP CONSTRAINT IF EXISTS workspace_learning_settings_currency_code_check,
    DROP CONSTRAINT IF EXISTS workspace_learning_settings_currency_check;
ALTER TABLE learning_runs
    DROP CONSTRAINT IF EXISTS learning_runs_currency_code_check,
    DROP CONSTRAINT IF EXISTS learning_runs_currency_check;
ALTER TABLE experiment_learning_events
    DROP CONSTRAINT IF EXISTS experiment_learning_events_cost_currency_code_check,
    DROP CONSTRAINT IF EXISTS experiment_learning_events_cost_currency_check;

ALTER TABLE workspace_learning_settings
    ALTER COLUMN currency TYPE CHAR(3)
    USING btrim(currency::TEXT);
ALTER TABLE learning_runs
    ALTER COLUMN currency TYPE CHAR(3)
    USING btrim(currency::TEXT);
ALTER TABLE experiment_learning_events
    ALTER COLUMN cost_currency TYPE CHAR(3)
    USING btrim(cost_currency::TEXT);

ALTER TABLE workspace_learning_settings
    ADD CONSTRAINT workspace_learning_settings_currency_check
    CHECK (currency ~ '^[A-Z]{3}$');
ALTER TABLE learning_runs
    ADD CONSTRAINT learning_runs_currency_check
    CHECK (currency ~ '^[A-Z]{3}$');
ALTER TABLE experiment_learning_events
    ADD CONSTRAINT experiment_learning_events_cost_currency_check
    CHECK (cost_currency ~ '^[A-Z]{3}$');

COMMIT;
