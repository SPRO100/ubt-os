BEGIN;
DO $guard$
BEGIN
    IF EXISTS (SELECT 1 FROM publication_schedule_editions)
       OR EXISTS (SELECT 1 FROM publication_schedule_masters)
       OR EXISTS (SELECT 1 FROM publication_calendar_transition_keys) THEN
        RAISE EXCEPTION 'migration 34 rollback refused while publication calendar rows exist';
    END IF;
END
$guard$;
DROP FUNCTION IF EXISTS read_publication_calendar_v7(UUID, UUID, UUID, INTEGER, TIMESTAMPTZ, TIMESTAMPTZ, TEXT, UUID);
DROP FUNCTION IF EXISTS transition_publication_schedule_v7(UUID, TEXT, UUID, UUID, UUID, TEXT, INTEGER, UUID, TEXT, TEXT, TEXT);
DROP FUNCTION IF EXISTS create_publication_schedule_edition_v7(UUID, UUID, UUID, UUID, UUID, UUID, TEXT, TIMESTAMP, TEXT, SMALLINT, TEXT, UUID);
DROP FUNCTION IF EXISTS create_publication_schedule_master_v7(UUID, UUID, UUID, TEXT, TEXT, TIMESTAMP, TEXT, SMALLINT, UUID, TEXT, UUID);
DROP TABLE IF EXISTS publication_schedule_editions;
DROP TABLE IF EXISTS publication_schedule_masters;
DROP TABLE IF EXISTS publication_calendar_transition_keys;
COMMIT;
