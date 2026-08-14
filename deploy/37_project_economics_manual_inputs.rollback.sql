-- Guarded rollback for migration 37. Never remove rows or financial history.
BEGIN;
DO $guard$
BEGIN
    IF EXISTS (SELECT 1 FROM content_cost_events WHERE char_length(currency) > 3) THEN
        RAISE EXCEPTION 'migration 37 rollback blocked: wide currency history exists';
    END IF;
    IF EXISTS (SELECT 1 FROM cost_events WHERE amount_scale <> 6)
       OR EXISTS (SELECT 1 FROM content_cost_events WHERE amount_scale <> 0) THEN
        RAISE EXCEPTION 'migration 37 rollback blocked: explicit scale history exists';
    END IF;
    IF EXISTS (
        SELECT 1 FROM payout_events
        WHERE source_kind = 'manual'
           OR source_reference IS NOT NULL
           OR correction_reason IS NOT NULL
           OR created_by_type = 'user'
    ) THEN
        RAISE EXCEPTION 'migration 37 rollback blocked: manual payout history exists';
    END IF;
END
$guard$;
DROP FUNCTION IF EXISTS record_manual_payout_v1(UUID, UUID, UUID, UUID, TEXT, JSONB);
DROP FUNCTION IF EXISTS record_manual_content_cost_v1(UUID, UUID, UUID, UUID, JSONB);
DROP FUNCTION IF EXISTS record_manual_cost_v1(UUID, UUID, UUID, UUID, TEXT, JSONB);
ALTER TABLE cost_events DROP CONSTRAINT IF EXISTS cost_events_manual_scale_v1, DROP COLUMN IF EXISTS amount_scale;
ALTER TABLE content_cost_events DROP CONSTRAINT IF EXISTS content_cost_events_manual_scale_v1, DROP COLUMN IF EXISTS amount_scale;
ALTER TABLE content_cost_events
    DROP CONSTRAINT IF EXISTS content_cost_events_currency_code_v1;
ALTER TABLE content_cost_events
    ALTER COLUMN currency TYPE CHAR(3) USING btrim(currency);
ALTER TABLE content_cost_events
    ADD CONSTRAINT content_cost_events_currency_check CHECK (currency ~ '^[A-Z]{3}$');
ALTER TABLE payout_events
    DROP CONSTRAINT IF EXISTS payout_events_manual_scale_v1,
    DROP CONSTRAINT IF EXISTS payout_events_manual_source_kind_v1,
    DROP CONSTRAINT IF EXISTS payout_events_manual_provenance_v1,
    DROP CONSTRAINT IF EXISTS payout_events_manual_correction_v1,
    DROP COLUMN IF EXISTS amount_scale,
    DROP COLUMN IF EXISTS source_kind,
    DROP COLUMN IF EXISTS source_reference,
    DROP COLUMN IF EXISTS correction_reason,
    DROP COLUMN IF EXISTS created_by_type,
    DROP COLUMN IF EXISTS created_by_id;
COMMIT;
