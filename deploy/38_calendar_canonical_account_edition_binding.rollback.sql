-- Guarded rollback for migration 38. It removes only the additive v8 function.
BEGIN;
DO $guard$
BEGIN
    IF to_regprocedure('public.read_publication_calendar_v8(uuid,uuid,uuid,integer,timestamptz,timestamptz,text,uuid)') IS NULL THEN
        RAISE EXCEPTION 'rollback blocked: migration 38 function is not installed';
    END IF;
END
$guard$;
DROP FUNCTION IF EXISTS read_publication_calendar_v8(UUID, UUID, UUID, INTEGER, TIMESTAMPTZ, TIMESTAMPTZ, TEXT, UUID);
COMMIT;
