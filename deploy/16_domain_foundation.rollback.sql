-- Compensation for 16_domain_foundation.sql.
-- Canonical domain data is never discarded implicitly.

BEGIN;

DO $rollback_guard$
DECLARE
    has_rows BOOLEAN;
BEGIN
    IF to_regclass('public.workspaces') IS NOT NULL THEN
        EXECUTE 'SELECT EXISTS (SELECT 1 FROM workspaces LIMIT 1)'
            INTO has_rows;
        IF has_rows THEN
            RAISE EXCEPTION
                'Rollback blocked: canonical workspace data exists';
        END IF;
    END IF;
END
$rollback_guard$;

DROP FUNCTION IF EXISTS append_project_policy_v2(
    UUID,
    UUID,
    UUID,
    UUID,
    JSONB,
    TEXT,
    BOOLEAN
);
DROP FUNCTION IF EXISTS create_project_v2(
    UUID,
    UUID,
    UUID,
    UUID,
    UUID,
    TEXT,
    TEXT,
    TEXT,
    JSONB,
    TEXT
);
DROP FUNCTION IF EXISTS create_workspace_v2(UUID, UUID, TEXT, TEXT);

DO $drop_policy_trigger$
BEGIN
    IF to_regclass('public.policy_versions') IS NOT NULL THEN
        DROP TRIGGER IF EXISTS policy_versions_immutable
            ON policy_versions;
    END IF;
END
$drop_policy_trigger$;
DROP FUNCTION IF EXISTS prevent_policy_version_mutation();

DO $drop_active_policy_fk$
BEGIN
    IF to_regclass('public.project_policies') IS NOT NULL THEN
        ALTER TABLE project_policies
            DROP CONSTRAINT IF EXISTS project_policies_active_version_fk;
    END IF;
END
$drop_active_policy_fk$;

DROP TABLE IF EXISTS policy_versions;
DROP TABLE IF EXISTS project_policies;
DROP TABLE IF EXISTS campaigns;
DROP TABLE IF EXISTS offers;
DROP TABLE IF EXISTS source_connections;
DROP TABLE IF EXISTS sources;
DROP TABLE IF EXISTS markets;
DROP TABLE IF EXISTS projects;
DROP TABLE IF EXISTS feature_flags;
DROP TABLE IF EXISTS usage_quotas;
DROP TABLE IF EXISTS workspace_settings;
DROP TABLE IF EXISTS workspace_members;
DROP TABLE IF EXISTS workspaces;
DROP TABLE IF EXISTS monetization_models;
DROP TABLE IF EXISTS roles;

DROP FUNCTION IF EXISTS is_active_workspace_member(UUID);
DROP FUNCTION IF EXISTS current_auth_user_id();

COMMIT;
