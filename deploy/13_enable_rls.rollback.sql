-- Emergency rollback for deploy/13_enable_rls.sql.
--
-- This deliberately restores the broad legacy Supabase browser grants.
-- Use only while the retained non-BFF dashboard artifact is required.

BEGIN;

DO $rollback$
DECLARE
    object record;
    browser_role text;
    routine_kind text;
BEGIN
    FOR object IN
        SELECT namespace.nspname AS schema_name, class.relname AS object_name
        FROM pg_class AS class
        JOIN pg_namespace AS namespace ON namespace.oid = class.relnamespace
        WHERE namespace.nspname = 'public'
          AND class.relkind IN ('r', 'p')
          AND NOT EXISTS (
              SELECT 1
              FROM pg_depend AS dependency
              WHERE dependency.classid = 'pg_class'::regclass
                AND dependency.objid = class.oid
                AND dependency.deptype = 'e'
          )
        ORDER BY class.relname
    LOOP
        EXECUTE format(
            'ALTER TABLE %I.%I NO FORCE ROW LEVEL SECURITY',
            object.schema_name,
            object.object_name
        );
        EXECUTE format(
            'ALTER TABLE %I.%I DISABLE ROW LEVEL SECURITY',
            object.schema_name,
            object.object_name
        );
        FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated']
        LOOP
            IF EXISTS (
                SELECT 1 FROM pg_roles WHERE rolname = browser_role
            ) THEN
                EXECUTE format(
                    'GRANT SELECT, INSERT, UPDATE, DELETE '
                    'ON TABLE %I.%I TO %I',
                    object.schema_name,
                    object.object_name,
                    browser_role
                );
            END IF;
        END LOOP;
    END LOOP;

    FOR object IN
        SELECT namespace.nspname AS schema_name, class.relname AS object_name
        FROM pg_class AS class
        JOIN pg_namespace AS namespace ON namespace.oid = class.relnamespace
        WHERE namespace.nspname = 'public'
          AND class.relkind IN ('v', 'm')
          AND NOT EXISTS (
              SELECT 1
              FROM pg_depend AS dependency
              WHERE dependency.classid = 'pg_class'::regclass
                AND dependency.objid = class.oid
                AND dependency.deptype = 'e'
          )
        ORDER BY class.relname
    LOOP
        FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated']
        LOOP
            IF EXISTS (
                SELECT 1 FROM pg_roles WHERE rolname = browser_role
            ) THEN
                EXECUTE format(
                    'GRANT SELECT ON TABLE %I.%I TO %I',
                    object.schema_name,
                    object.object_name,
                    browser_role
                );
            END IF;
        END LOOP;
    END LOOP;

    FOR object IN
        SELECT namespace.nspname AS schema_name, class.relname AS object_name
        FROM pg_class AS class
        JOIN pg_namespace AS namespace ON namespace.oid = class.relnamespace
        WHERE namespace.nspname = 'public'
          AND class.relkind = 'S'
          AND NOT EXISTS (
              SELECT 1
              FROM pg_depend AS dependency
              WHERE dependency.classid = 'pg_class'::regclass
                AND dependency.objid = class.oid
                AND dependency.deptype = 'e'
          )
        ORDER BY class.relname
    LOOP
        FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated']
        LOOP
            IF EXISTS (
                SELECT 1 FROM pg_roles WHERE rolname = browser_role
            ) THEN
                EXECUTE format(
                    'GRANT USAGE, SELECT ON SEQUENCE %I.%I TO %I',
                    object.schema_name,
                    object.object_name,
                    browser_role
                );
            END IF;
        END LOOP;
    END LOOP;

    FOR object IN
        SELECT
            namespace.nspname AS schema_name,
            procedure.proname AS object_name,
            procedure.prokind,
            pg_get_function_identity_arguments(procedure.oid) AS arguments
        FROM pg_proc AS procedure
        JOIN pg_namespace AS namespace
          ON namespace.oid = procedure.pronamespace
        WHERE namespace.nspname = 'public'
          AND procedure.prokind IN ('f', 'p', 'a', 'w')
          AND NOT EXISTS (
              SELECT 1
              FROM pg_depend AS dependency
              WHERE dependency.classid = 'pg_proc'::regclass
                AND dependency.objid = procedure.oid
                AND dependency.deptype = 'e'
          )
        ORDER BY procedure.proname, procedure.oid
    LOOP
        routine_kind := CASE
            WHEN object.prokind = 'p' THEN 'PROCEDURE'
            ELSE 'FUNCTION'
        END;
        FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated']
        LOOP
            IF EXISTS (
                SELECT 1 FROM pg_roles WHERE rolname = browser_role
            ) THEN
                EXECUTE format(
                    'GRANT EXECUTE ON %s %I.%I(%s) TO %I',
                    routine_kind,
                    object.schema_name,
                    object.object_name,
                    object.arguments,
                    browser_role
                );
            END IF;
        END LOOP;
    END LOOP;

    FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated']
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = browser_role) THEN
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I',
                browser_role
            );
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                'GRANT USAGE, SELECT ON SEQUENCES TO %I',
                browser_role
            );
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                'GRANT EXECUTE ON FUNCTIONS TO %I',
                browser_role
            );
        END IF;
    END LOOP;
END
$rollback$;

COMMIT;
