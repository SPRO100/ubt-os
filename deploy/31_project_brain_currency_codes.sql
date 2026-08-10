-- Align Project Brain monetary columns with the shared CurrencyCode contract.
-- Migration 19 pre-dates USDT support and used CHAR(3)/^[A-Z]{3}$/.
-- This migration is additive and does not change amount/scale semantics.
BEGIN;

DO $guard$
BEGIN
    IF to_regclass('public.workspace_learning_settings') IS NULL
       OR to_regclass('public.learning_runs') IS NULL
       OR to_regclass('public.experiment_learning_events') IS NULL THEN
        RAISE EXCEPTION
            'Project Brain migration 19 must be applied before migration 31';
    END IF;
END
$guard$;

-- Migration 19 also validates experiment cost_currency inside its RPC before
-- the row reaches the table constraint. Rewrite only that predicate while
-- preserving the existing function body and security boundary.
DO $function_patch$
DECLARE
    definition TEXT;
    updated_definition TEXT;
BEGIN
    -- Matched by name and argument count, not a hardcoded identity-arguments
    -- string: migration 19 names its parameters (p_event_id uuid, ...), so
    -- pg_get_function_identity_arguments() returns "p_event_id uuid, ..."
    -- rather than the bare "uuid, uuid, ..." an earlier version of this
    -- guard compared against -- that never matched, so the guard fired on
    -- every real run. There is exactly one overload of this function.
    SELECT pg_get_functiondef(p.oid)
      INTO definition
      FROM pg_proc p
      JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname = 'public'
       AND p.proname = 'record_experiment_learning_v4'
       AND p.pronargs = 7;
    IF definition IS NULL THEN
        RAISE EXCEPTION
            'record_experiment_learning_v4 must be present before migration 31';
    END IF;
    updated_definition := replace(
        definition,
        '!~ ''^[A-Z]{3}$''',
        '!~ ''^[A-Z0-9]{3,12}$'''
    );
    IF updated_definition = definition THEN
        IF position('^[A-Z0-9]{3,12}' IN definition) = 0 THEN
            RAISE EXCEPTION
                'record_experiment_learning_v4 currency guard was not found';
        END IF;
    ELSE
        EXECUTE updated_definition;
    END IF;
END
$function_patch$;

ALTER TABLE workspace_learning_settings
    DROP CONSTRAINT IF EXISTS workspace_learning_settings_currency_check,
    DROP CONSTRAINT IF EXISTS workspace_learning_settings_currency_code_check;
ALTER TABLE learning_runs
    DROP CONSTRAINT IF EXISTS learning_runs_currency_check,
    DROP CONSTRAINT IF EXISTS learning_runs_currency_code_check;
ALTER TABLE experiment_learning_events
    DROP CONSTRAINT IF EXISTS experiment_learning_events_cost_currency_check,
    DROP CONSTRAINT IF EXISTS experiment_learning_events_cost_currency_code_check;

ALTER TABLE workspace_learning_settings
    ALTER COLUMN currency TYPE VARCHAR(12)
    USING btrim(currency::TEXT);
ALTER TABLE learning_runs
    ALTER COLUMN currency TYPE VARCHAR(12)
    USING btrim(currency::TEXT);
ALTER TABLE experiment_learning_events
    ALTER COLUMN cost_currency TYPE VARCHAR(12)
    USING btrim(cost_currency::TEXT);

ALTER TABLE workspace_learning_settings
    ADD CONSTRAINT workspace_learning_settings_currency_code_check
    CHECK (currency ~ '^[A-Z0-9]{3,12}$');
ALTER TABLE learning_runs
    ADD CONSTRAINT learning_runs_currency_code_check
    CHECK (currency ~ '^[A-Z0-9]{3,12}$');
ALTER TABLE experiment_learning_events
    ADD CONSTRAINT experiment_learning_events_cost_currency_code_check
    CHECK (cost_currency ~ '^[A-Z0-9]{3,12}$');

COMMIT;
