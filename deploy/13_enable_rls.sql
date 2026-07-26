-- Phase 1 security boundary: deny direct browser access to application-owned
-- objects in public while preserving the server-only service_role path.
--
-- This migration intentionally creates no permissive policies. Workspace
-- owner/member policies arrive with the Phase 2 membership model. Until then,
-- every browser role is denied and the authenticated BFF is the only data path.
--
-- Run only after scripts/backup-before-migration.sh and with ON_ERROR_STOP=1.

BEGIN;

DO $migration$
DECLARE
    object record;
    browser_role text;
    routine_kind text;
BEGIN
    -- Tables and partitioned tables: RLS is both enabled and forced so an
    -- accidental table-owner connection cannot bypass it.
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
            'ALTER TABLE %I.%I ENABLE ROW LEVEL SECURITY',
            object.schema_name,
            object.object_name
        );
        EXECUTE format(
            'ALTER TABLE %I.%I FORCE ROW LEVEL SECURITY',
            object.schema_name,
            object.object_name
        );
        EXECUTE format(
            'REVOKE ALL PRIVILEGES ON TABLE %I.%I FROM PUBLIC',
            object.schema_name,
            object.object_name
        );

        FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated']
        LOOP
            IF EXISTS (
                SELECT 1 FROM pg_roles WHERE rolname = browser_role
            ) THEN
                EXECUTE format(
                    'REVOKE ALL PRIVILEGES ON TABLE %I.%I FROM %I',
                    object.schema_name,
                    object.object_name,
                    browser_role
                );
            END IF;
        END LOOP;

        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE format(
                'GRANT ALL PRIVILEGES ON TABLE %I.%I TO service_role',
                object.schema_name,
                object.object_name
            );
        END IF;
    END LOOP;

    -- Views can otherwise execute with their owner's rights and bypass the
    -- underlying table boundary. Remove every browser grant explicitly.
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
        EXECUTE format(
            'REVOKE ALL PRIVILEGES ON TABLE %I.%I FROM PUBLIC',
            object.schema_name,
            object.object_name
        );
        FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated']
        LOOP
            IF EXISTS (
                SELECT 1 FROM pg_roles WHERE rolname = browser_role
            ) THEN
                EXECUTE format(
                    'REVOKE ALL PRIVILEGES ON TABLE %I.%I FROM %I',
                    object.schema_name,
                    object.object_name,
                    browser_role
                );
            END IF;
        END LOOP;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE format(
                'GRANT SELECT ON TABLE %I.%I TO service_role',
                object.schema_name,
                object.object_name
            );
        END IF;
    END LOOP;

    -- Serial/identity sequences are a separate privilege surface.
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
        EXECUTE format(
            'REVOKE ALL PRIVILEGES ON SEQUENCE %I.%I FROM PUBLIC',
            object.schema_name,
            object.object_name
        );
        FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated']
        LOOP
            IF EXISTS (
                SELECT 1 FROM pg_roles WHERE rolname = browser_role
            ) THEN
                EXECUTE format(
                    'REVOKE ALL PRIVILEGES ON SEQUENCE %I.%I FROM %I',
                    object.schema_name,
                    object.object_name,
                    browser_role
                );
            END IF;
        END LOOP;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE format(
                'GRANT ALL PRIVILEGES ON SEQUENCE %I.%I TO service_role',
                object.schema_name,
                object.object_name
            );
        END IF;
    END LOOP;

    -- RPC/functions are closed too, including SECURITY DEFINER functions.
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
        EXECUTE format(
            'REVOKE ALL PRIVILEGES ON %s %I.%I(%s) FROM PUBLIC',
            routine_kind,
            object.schema_name,
            object.object_name,
            object.arguments
        );
        FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated']
        LOOP
            IF EXISTS (
                SELECT 1 FROM pg_roles WHERE rolname = browser_role
            ) THEN
                EXECUTE format(
                    'REVOKE ALL PRIVILEGES ON %s %I.%I(%s) FROM %I',
                    routine_kind,
                    object.schema_name,
                    object.object_name,
                    object.arguments,
                    browser_role
                );
            END IF;
        END LOOP;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE format(
                'GRANT EXECUTE ON %s %I.%I(%s) TO service_role',
                routine_kind,
                object.schema_name,
                object.object_name,
                object.arguments
            );
        END IF;
    END LOOP;

    -- Future objects created by this migration owner inherit the same boundary.
    EXECUTE
        'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
        'REVOKE ALL PRIVILEGES ON TABLES FROM PUBLIC';
    EXECUTE
        'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
        'REVOKE ALL PRIVILEGES ON SEQUENCES FROM PUBLIC';
    EXECUTE
        'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
        'REVOKE ALL PRIVILEGES ON FUNCTIONS FROM PUBLIC';

    FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated']
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = browser_role) THEN
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                'REVOKE ALL PRIVILEGES ON TABLES FROM %I',
                browser_role
            );
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                'REVOKE ALL PRIVILEGES ON SEQUENCES FROM %I',
                browser_role
            );
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                'REVOKE ALL PRIVILEGES ON FUNCTIONS FROM %I',
                browser_role
            );
        END IF;
    END LOOP;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        EXECUTE
            'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
            'GRANT ALL PRIVILEGES ON TABLES TO service_role';
        EXECUTE
            'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
            'GRANT ALL PRIVILEGES ON SEQUENCES TO service_role';
        EXECUTE
            'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
            'GRANT EXECUTE ON FUNCTIONS TO service_role';
    END IF;
END
$migration$;

COMMIT;
