BEGIN;
DO $guard$
BEGIN
    IF EXISTS (SELECT 1 FROM project_brain_lesson_promotions) THEN
        RAISE EXCEPTION 'rollback blocked: Project Brain lesson promotions contain data';
    END IF;
END
$guard$;
DROP FUNCTION IF EXISTS promote_project_brain_lesson_v1(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, NUMERIC, TEXT, TEXT, TIMESTAMPTZ);
DROP TABLE IF EXISTS project_brain_lesson_promotions;
COMMIT;
