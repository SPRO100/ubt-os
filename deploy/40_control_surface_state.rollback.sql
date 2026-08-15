-- Guarded rollback for migration 40. Never drop live control-surface state.
BEGIN;
DO $guard$
BEGIN
    IF EXISTS (SELECT 1 FROM control_surface_state) THEN
        RAISE EXCEPTION
            'migration 40 rollback blocked: control-surface state exists';
    END IF;
END
$guard$;
DROP TABLE IF EXISTS control_surface_reservations;
DROP TABLE IF EXISTS control_surface_state;
COMMIT;
