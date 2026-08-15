-- Guarded rollback for migration 33. Never removes durable operation evidence.
BEGIN;
DO $guard$
BEGIN
    IF to_regclass('public.media_operations') IS NULL
       OR to_regclass('public.media_operation_attempts') IS NULL THEN
        RAISE EXCEPTION 'Migration 33 must be applied before rollback 33';
    END IF;
    IF EXISTS (SELECT 1 FROM media_operations)
       OR EXISTS (SELECT 1 FROM media_operation_attempts) THEN
        RAISE EXCEPTION 'rollback 33 refused: media operation evidence exists';
    END IF;
END
$guard$;
DROP FUNCTION IF EXISTS cleanup_media_operations_v1(TIMESTAMPTZ,INTEGER);
DROP FUNCTION IF EXISTS transition_media_operation_v1(UUID,UUID,UUID,TEXT,TEXT,JSONB,TEXT,TEXT,TEXT,TEXT);
DROP FUNCTION IF EXISTS transition_media_operation_v1(UUID,UUID,TEXT,TEXT,JSONB,TEXT,TEXT,TEXT,TEXT);
DROP FUNCTION IF EXISTS create_media_operation_v1(UUID,UUID,UUID,TEXT,TEXT,TEXT,TEXT,JSONB,TEXT,TEXT);
DROP POLICY IF EXISTS media_operation_attempts_member_select ON media_operation_attempts;
DROP POLICY IF EXISTS media_operations_member_select ON media_operations;
DROP TABLE IF EXISTS media_operation_attempts;
DROP TABLE IF EXISTS media_operations;
COMMIT;
