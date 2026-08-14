-- Runtime rollback: WHITE_PILOTS_V9=false.
-- Read-only function, no schema compensation needed beyond dropping it.
BEGIN;

DROP FUNCTION IF EXISTS get_white_pilot_stop_rule_status_v9(UUID, UUID, UUID);

COMMIT;
