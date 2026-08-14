-- Guarded rollback for migration 39. Never remove activation audit history.
BEGIN;
DO $guard$
BEGIN
    IF EXISTS (
        SELECT 1 FROM audit_events WHERE event_type = 'project.activated'
    ) THEN
        RAISE EXCEPTION
            'migration 39 rollback blocked: project activation history exists';
    END IF;
END
$guard$;
DROP FUNCTION IF EXISTS activate_project_v1(UUID, UUID, UUID);
COMMIT;
