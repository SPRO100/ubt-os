-- Phase 2 additive domain foundation.
-- Canonical tenant-aware entities are created beside legacy vertical_configs.
-- Run only after an encrypted backup and with ON_ERROR_STOP=1.

BEGIN;

CREATE TABLE IF NOT EXISTS roles (
    role_key VARCHAR(40) PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    description VARCHAR(500) NOT NULL,
    permissions JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT roles_key_check
        CHECK (role_key ~ '^[a-z][a-z0-9_-]{1,39}$'),
    CONSTRAINT roles_permissions_array_check
        CHECK (jsonb_typeof(permissions) = 'array')
);

INSERT INTO roles (role_key, name, description, permissions)
VALUES
    (
        'owner',
        'Owner',
        'Workspace owner with membership and domain administration rights',
        '["workspace:admin","domain:write","domain:read"]'::jsonb
    ),
    (
        'admin',
        'Admin',
        'Workspace administrator without ownership transfer rights',
        '["domain:write","domain:read"]'::jsonb
    ),
    (
        'editor',
        'Editor',
        'Workspace member allowed to edit domain resources',
        '["domain:write","domain:read"]'::jsonb
    ),
    (
        'viewer',
        'Viewer',
        'Read-only workspace member',
        '["domain:read"]'::jsonb
    )
ON CONFLICT (role_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS monetization_models (
    model_key VARCHAR(40) PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    description VARCHAR(500) NOT NULL,
    configuration JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT monetization_models_key_check
        CHECK (model_key ~ '^[A-Z][A-Z0-9_]{1,39}$'),
    CONSTRAINT monetization_models_configuration_check
        CHECK (jsonb_typeof(configuration) = 'object')
);

INSERT INTO monetization_models (
    model_key,
    name,
    description
)
VALUES
    ('CPL', 'Cost per lead', 'Payout for a qualified lead'),
    ('CPA', 'Cost per action', 'Payout for a qualified action'),
    ('CPS', 'Cost per sale', 'Payout for a completed sale'),
    ('REV_SHARE', 'Revenue share', 'Share of attributed revenue'),
    ('CPC', 'Cost per click', 'Payout for a qualified click'),
    ('CPM', 'Cost per mille', 'Payout per one thousand impressions'),
    ('FIXED_REWARD', 'Fixed reward', 'Fixed payout for a defined outcome'),
    ('DIRECT_LEAD', 'Direct lead', 'Lead captured for an owned business'),
    ('MARGIN', 'Margin', 'Revenue minus attributable cost'),
    ('SUBSCRIPTION', 'Subscription', 'Recurring subscription revenue'),
    ('CUSTOM', 'Custom', 'Workspace-defined calculation through configuration')
ON CONFLICT (model_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS workspaces (
    id UUID PRIMARY KEY,
    slug VARCHAR(80) NOT NULL UNIQUE,
    name VARCHAR(160) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT workspaces_slug_check
        CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$'),
    CONSTRAINT workspaces_name_check
        CHECK (char_length(btrim(name)) BETWEEN 1 AND 160),
    CONSTRAINT workspaces_status_check
        CHECK (status IN ('active', 'suspended', 'archived'))
);

CREATE TABLE IF NOT EXISTS workspace_members (
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    auth_user_id UUID NOT NULL,
    role_key VARCHAR(40) NOT NULL
        REFERENCES roles(role_key) ON DELETE RESTRICT,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    invited_by_auth_user_id UUID,
    joined_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (workspace_id, auth_user_id),
    CONSTRAINT workspace_members_status_check
        CHECK (status IN ('invited', 'active', 'suspended', 'revoked')),
    CONSTRAINT workspace_members_joined_check
        CHECK (
            (status = 'invited' AND joined_at IS NULL)
            OR (status <> 'invited' AND joined_at IS NOT NULL)
        )
);

CREATE INDEX IF NOT EXISTS idx_workspace_members_auth_user
    ON workspace_members (auth_user_id, status, workspace_id);

CREATE TABLE IF NOT EXISTS workspace_settings (
    workspace_id UUID PRIMARY KEY
        REFERENCES workspaces(id) ON DELETE CASCADE,
    timezone VARCHAR(100) NOT NULL DEFAULT 'UTC',
    settings JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT workspace_settings_timezone_check
        CHECK (char_length(btrim(timezone)) BETWEEN 1 AND 100),
    CONSTRAINT workspace_settings_object_check
        CHECK (jsonb_typeof(settings) = 'object')
);

CREATE TABLE IF NOT EXISTS usage_quotas (
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    quota_key VARCHAR(80) NOT NULL,
    limit_value BIGINT NOT NULL,
    period VARCHAR(20) NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (workspace_id, quota_key),
    CONSTRAINT usage_quotas_key_check
        CHECK (quota_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CONSTRAINT usage_quotas_limit_check CHECK (limit_value >= 0),
    CONSTRAINT usage_quotas_period_check
        CHECK (period IN ('daily', 'weekly', 'monthly', 'lifetime'))
);

CREATE TABLE IF NOT EXISTS feature_flags (
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    flag_key VARCHAR(80) NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    configuration JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (workspace_id, flag_key),
    CONSTRAINT feature_flags_key_check
        CHECK (flag_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CONSTRAINT feature_flags_configuration_check
        CHECK (jsonb_typeof(configuration) = 'object')
);

CREATE TABLE IF NOT EXISTS projects (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    slug VARCHAR(80) NOT NULL,
    name VARCHAR(160) NOT NULL,
    description VARCHAR(2000),
    status VARCHAR(20) NOT NULL DEFAULT 'draft',
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (workspace_id, slug),
    UNIQUE (id, workspace_id),
    CONSTRAINT projects_slug_check
        CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$'),
    CONSTRAINT projects_name_check
        CHECK (char_length(btrim(name)) BETWEEN 1 AND 160),
    CONSTRAINT projects_status_check
        CHECK (status IN ('draft', 'active', 'paused', 'archived'))
);

CREATE INDEX IF NOT EXISTS idx_projects_workspace_status
    ON projects (workspace_id, status, created_at DESC);

CREATE TABLE IF NOT EXISTS markets (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    name VARCHAR(160) NOT NULL,
    geo_country_codes TEXT[] NOT NULL,
    languages TEXT[] NOT NULL,
    timezone VARCHAR(100) NOT NULL,
    local_policy JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (project_id, name),
    UNIQUE (id, workspace_id),
    CONSTRAINT markets_project_workspace_fk
        FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE CASCADE,
    CONSTRAINT markets_name_check
        CHECK (char_length(btrim(name)) BETWEEN 1 AND 160),
    CONSTRAINT markets_geo_check
        CHECK (
            cardinality(geo_country_codes) BETWEEN 1 AND 20
            AND array_position(geo_country_codes, NULL) IS NULL
        ),
    CONSTRAINT markets_languages_check
        CHECK (
            cardinality(languages) BETWEEN 1 AND 20
            AND array_position(languages, NULL) IS NULL
        ),
    CONSTRAINT markets_timezone_check
        CHECK (char_length(btrim(timezone)) BETWEEN 1 AND 100),
    CONSTRAINT markets_local_policy_check
        CHECK (jsonb_typeof(local_policy) = 'object'),
    CONSTRAINT markets_status_check
        CHECK (status IN ('active', 'paused', 'archived'))
);

CREATE INDEX IF NOT EXISTS idx_markets_workspace_project
    ON markets (workspace_id, project_id, status);

CREATE TABLE IF NOT EXISTS sources (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    source_type VARCHAR(40) NOT NULL,
    name VARCHAR(160) NOT NULL,
    external_ref VARCHAR(300),
    configuration JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (workspace_id, name),
    UNIQUE (id, workspace_id),
    CONSTRAINT sources_project_workspace_fk
        FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE CASCADE,
    CONSTRAINT sources_type_check
        CHECK (source_type IN (
            'partner_network',
            'advertiser',
            'marketplace',
            'owned_business',
            'content_rewards',
            'other'
        )),
    CONSTRAINT sources_name_check
        CHECK (char_length(btrim(name)) BETWEEN 1 AND 160),
    CONSTRAINT sources_configuration_check
        CHECK (jsonb_typeof(configuration) = 'object'),
    CONSTRAINT sources_status_check
        CHECK (status IN ('active', 'paused', 'archived'))
);

CREATE INDEX IF NOT EXISTS idx_sources_workspace_project
    ON sources (workspace_id, project_id, status);

CREATE TABLE IF NOT EXISTS source_connections (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    source_id UUID NOT NULL,
    adapter_type VARCHAR(80) NOT NULL,
    credential_reference VARCHAR(200),
    configuration JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'inactive',
    last_verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source_id, adapter_type),
    CONSTRAINT source_connections_source_workspace_fk
        FOREIGN KEY (source_id, workspace_id)
        REFERENCES sources(id, workspace_id) ON DELETE CASCADE,
    CONSTRAINT source_connections_adapter_check
        CHECK (adapter_type ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CONSTRAINT source_connections_configuration_check
        CHECK (jsonb_typeof(configuration) = 'object'),
    CONSTRAINT source_connections_status_check
        CHECK (status IN ('inactive', 'active', 'degraded', 'revoked'))
);

CREATE TABLE IF NOT EXISTS offers (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    source_id UUID,
    name VARCHAR(200) NOT NULL,
    external_ref VARCHAR(300),
    destination_url TEXT,
    terms JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'draft',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    CONSTRAINT offers_project_workspace_fk
        FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE CASCADE,
    CONSTRAINT offers_source_workspace_fk
        FOREIGN KEY (source_id, workspace_id)
        REFERENCES sources(id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT offers_name_check
        CHECK (char_length(btrim(name)) BETWEEN 1 AND 200),
    CONSTRAINT offers_destination_check
        CHECK (
            destination_url IS NULL
            OR (
                char_length(destination_url) <= 2000
                AND destination_url ~ '^https://'
            )
        ),
    CONSTRAINT offers_terms_check
        CHECK (jsonb_typeof(terms) = 'object'),
    CONSTRAINT offers_status_check
        CHECK (status IN ('draft', 'active', 'paused', 'archived'))
);

CREATE INDEX IF NOT EXISTS idx_offers_workspace_project
    ON offers (workspace_id, project_id, status);

CREATE TABLE IF NOT EXISTS campaigns (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    market_id UUID,
    source_id UUID,
    offer_id UUID,
    monetization_model_key VARCHAR(40) NOT NULL
        REFERENCES monetization_models(model_key) ON DELETE RESTRICT,
    name VARCHAR(200) NOT NULL,
    objective VARCHAR(1000) NOT NULL,
    primary_conversion_key VARCHAR(100) NOT NULL,
    conversion_schema JSONB NOT NULL,
    budget_minor BIGINT,
    budget_currency CHAR(3),
    starts_at TIMESTAMPTZ,
    ends_at TIMESTAMPTZ,
    status VARCHAR(20) NOT NULL DEFAULT 'draft',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT campaigns_project_workspace_fk
        FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE CASCADE,
    CONSTRAINT campaigns_market_workspace_fk
        FOREIGN KEY (market_id, workspace_id)
        REFERENCES markets(id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT campaigns_source_workspace_fk
        FOREIGN KEY (source_id, workspace_id)
        REFERENCES sources(id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT campaigns_offer_workspace_fk
        FOREIGN KEY (offer_id, workspace_id)
        REFERENCES offers(id, workspace_id) ON DELETE RESTRICT,
    CONSTRAINT campaigns_name_check
        CHECK (char_length(btrim(name)) BETWEEN 1 AND 200),
    CONSTRAINT campaigns_conversion_key_check
        CHECK (primary_conversion_key ~ '^[A-Z][A-Z0-9_]{1,99}$'),
    CONSTRAINT campaigns_conversion_schema_check
        CHECK (jsonb_typeof(conversion_schema) = 'object'),
    CONSTRAINT campaigns_budget_check
        CHECK (
            (budget_minor IS NULL AND budget_currency IS NULL)
            OR (
                budget_minor >= 0
                AND budget_currency ~ '^[A-Z]{3}$'
            )
        ),
    CONSTRAINT campaigns_period_check
        CHECK (ends_at IS NULL OR starts_at IS NULL OR ends_at > starts_at),
    CONSTRAINT campaigns_status_check
        CHECK (status IN ('draft', 'active', 'paused', 'completed', 'archived'))
);

CREATE INDEX IF NOT EXISTS idx_campaigns_workspace_project
    ON campaigns (workspace_id, project_id, status, created_at DESC);

CREATE TABLE IF NOT EXISTS project_policies (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL UNIQUE,
    active_version_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    CONSTRAINT project_policies_project_workspace_fk
        FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS policy_versions (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL
        REFERENCES workspaces(id) ON DELETE CASCADE,
    project_policy_id UUID NOT NULL,
    version INTEGER NOT NULL,
    content JSONB NOT NULL,
    authored_by_auth_user_id UUID NOT NULL,
    reason VARCHAR(1000) NOT NULL,
    applies_to_existing_actions BOOLEAN NOT NULL DEFAULT FALSE,
    effective_from TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (project_policy_id, version),
    UNIQUE (id, project_policy_id),
    CONSTRAINT policy_versions_policy_workspace_fk
        FOREIGN KEY (project_policy_id, workspace_id)
        REFERENCES project_policies(id, workspace_id) ON DELETE CASCADE,
    CONSTRAINT policy_versions_version_check CHECK (version > 0),
    CONSTRAINT policy_versions_content_check
        CHECK (jsonb_typeof(content) = 'object'),
    CONSTRAINT policy_versions_reason_check
        CHECK (char_length(btrim(reason)) BETWEEN 1 AND 1000)
);

DO $active_policy_fk$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'project_policies_active_version_fk'
          AND conrelid = 'project_policies'::regclass
    ) THEN
        ALTER TABLE project_policies
            ADD CONSTRAINT project_policies_active_version_fk
            FOREIGN KEY (active_version_id, id)
            REFERENCES policy_versions(id, project_policy_id)
            ON DELETE RESTRICT;
    END IF;
END
$active_policy_fk$;

CREATE INDEX IF NOT EXISTS idx_policy_versions_workspace_policy
    ON policy_versions (workspace_id, project_policy_id, version DESC);

CREATE OR REPLACE FUNCTION prevent_policy_version_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $function$
BEGIN
    RAISE EXCEPTION 'policy_versions is immutable';
END
$function$;

DROP TRIGGER IF EXISTS policy_versions_immutable ON policy_versions;
CREATE TRIGGER policy_versions_immutable
    BEFORE UPDATE OR DELETE ON policy_versions
    FOR EACH ROW
    EXECUTE FUNCTION prevent_policy_version_mutation();

CREATE OR REPLACE FUNCTION current_auth_user_id()
RETURNS UUID
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    claim TEXT;
BEGIN
    claim := NULLIF(current_setting('request.jwt.claim.sub', TRUE), '');
    IF claim IS NULL THEN
        RETURN NULL;
    END IF;
    RETURN claim::UUID;
EXCEPTION
    WHEN invalid_text_representation THEN
        RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION is_active_workspace_member(target_workspace_id UUID)
RETURNS BOOLEAN
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
    SELECT EXISTS (
        SELECT 1
        FROM workspace_members member
        WHERE member.workspace_id = target_workspace_id
          AND member.auth_user_id = current_auth_user_id()
          AND member.status = 'active'
    )
$function$;

CREATE OR REPLACE FUNCTION create_workspace_v2(
    p_workspace_id UUID,
    p_owner_auth_user_id UUID,
    p_slug TEXT,
    p_name TEXT
)
RETURNS SETOF workspaces
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    existing workspaces%ROWTYPE;
BEGIN
    SELECT *
    INTO existing
    FROM workspaces
    WHERE id = p_workspace_id;

    IF FOUND THEN
        IF existing.created_by_auth_user_id <> p_owner_auth_user_id
           OR existing.slug <> p_slug
           OR existing.name <> p_name THEN
            RAISE EXCEPTION 'workspace idempotency conflict';
        END IF;
    ELSE
        INSERT INTO workspaces (
            id,
            slug,
            name,
            created_by_auth_user_id
        )
        VALUES (
            p_workspace_id,
            p_slug,
            p_name,
            p_owner_auth_user_id
        );
    END IF;

    INSERT INTO workspace_members (
        workspace_id,
        auth_user_id,
        role_key,
        status,
        joined_at
    )
    VALUES (
        p_workspace_id,
        p_owner_auth_user_id,
        'owner',
        'active',
        NOW()
    )
    ON CONFLICT (workspace_id, auth_user_id) DO NOTHING;

    INSERT INTO workspace_settings (workspace_id)
    VALUES (p_workspace_id)
    ON CONFLICT (workspace_id) DO NOTHING;

    RETURN QUERY
    SELECT workspace.*
    FROM workspaces workspace
    WHERE workspace.id = p_workspace_id;
END
$function$;

CREATE OR REPLACE FUNCTION create_project_v2(
    p_project_id UUID,
    p_workspace_id UUID,
    p_policy_id UUID,
    p_policy_version_id UUID,
    p_created_by_auth_user_id UUID,
    p_slug TEXT,
    p_name TEXT,
    p_description TEXT,
    p_policy_content JSONB,
    p_policy_reason TEXT
)
RETURNS SETOF projects
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    existing projects%ROWTYPE;
BEGIN
    SELECT *
    INTO existing
    FROM projects
    WHERE id = p_project_id;

    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.slug <> p_slug
           OR existing.name <> p_name
           OR existing.description IS DISTINCT FROM p_description THEN
            RAISE EXCEPTION 'project idempotency conflict';
        END IF;
    ELSE
        INSERT INTO projects (
            id,
            workspace_id,
            slug,
            name,
            description,
            created_by_auth_user_id
        )
        VALUES (
            p_project_id,
            p_workspace_id,
            p_slug,
            p_name,
            p_description,
            p_created_by_auth_user_id
        );

        INSERT INTO project_policies (
            id,
            workspace_id,
            project_id
        )
        VALUES (
            p_policy_id,
            p_workspace_id,
            p_project_id
        );

        INSERT INTO policy_versions (
            id,
            workspace_id,
            project_policy_id,
            version,
            content,
            authored_by_auth_user_id,
            reason
        )
        VALUES (
            p_policy_version_id,
            p_workspace_id,
            p_policy_id,
            1,
            p_policy_content,
            p_created_by_auth_user_id,
            p_policy_reason
        );

        UPDATE project_policies
        SET active_version_id = p_policy_version_id,
            updated_at = NOW()
        WHERE id = p_policy_id;
    END IF;

    RETURN QUERY
    SELECT project.*
    FROM projects project
    WHERE project.id = p_project_id;
END
$function$;

CREATE OR REPLACE FUNCTION append_project_policy_v2(
    p_policy_version_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_authored_by_auth_user_id UUID,
    p_content JSONB,
    p_reason TEXT,
    p_applies_to_existing_actions BOOLEAN DEFAULT FALSE
)
RETURNS SETOF policy_versions
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    selected_policy project_policies%ROWTYPE;
    existing policy_versions%ROWTYPE;
    next_version INTEGER;
BEGIN
    SELECT *
    INTO selected_policy
    FROM project_policies
    WHERE workspace_id = p_workspace_id
      AND project_id = p_project_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'project policy not found';
    END IF;

    SELECT *
    INTO existing
    FROM policy_versions
    WHERE id = p_policy_version_id;

    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.project_policy_id <> selected_policy.id
           OR existing.authored_by_auth_user_id
                <> p_authored_by_auth_user_id
           OR existing.content <> p_content
           OR existing.reason <> p_reason
           OR existing.applies_to_existing_actions
                <> p_applies_to_existing_actions THEN
            RAISE EXCEPTION 'policy version idempotency conflict';
        END IF;
    ELSE
        SELECT COALESCE(MAX(policy_version.version), 0) + 1
        INTO next_version
        FROM policy_versions policy_version
        WHERE policy_version.project_policy_id = selected_policy.id;

        INSERT INTO policy_versions (
            id,
            workspace_id,
            project_policy_id,
            version,
            content,
            authored_by_auth_user_id,
            reason,
            applies_to_existing_actions
        )
        VALUES (
            p_policy_version_id,
            p_workspace_id,
            selected_policy.id,
            next_version,
            p_content,
            p_authored_by_auth_user_id,
            p_reason,
            p_applies_to_existing_actions
        );

        UPDATE project_policies
        SET active_version_id = p_policy_version_id,
            updated_at = NOW()
        WHERE id = selected_policy.id;
    END IF;

    RETURN QUERY
    SELECT policy_version.*
    FROM policy_versions policy_version
    WHERE policy_version.id = p_policy_version_id;
END
$function$;

DO $function_owners$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        ALTER FUNCTION current_auth_user_id() OWNER TO service_role;
        ALTER FUNCTION is_active_workspace_member(UUID)
            OWNER TO service_role;
        ALTER FUNCTION create_workspace_v2(UUID, UUID, TEXT, TEXT)
            OWNER TO service_role;
        ALTER FUNCTION create_project_v2(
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
        )
        OWNER TO service_role;
        ALTER FUNCTION append_project_policy_v2(
            UUID,
            UUID,
            UUID,
            UUID,
            JSONB,
            TEXT,
            BOOLEAN
        )
        OWNER TO service_role;
    END IF;
END
$function_owners$;

ALTER TABLE roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE roles FORCE ROW LEVEL SECURITY;
ALTER TABLE monetization_models ENABLE ROW LEVEL SECURITY;
ALTER TABLE monetization_models FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS authenticated_role_catalog ON roles;
CREATE POLICY authenticated_role_catalog
    ON roles FOR SELECT TO authenticated
    USING (TRUE);
DROP POLICY IF EXISTS authenticated_monetization_catalog
    ON monetization_models;
CREATE POLICY authenticated_monetization_catalog
    ON monetization_models FOR SELECT TO authenticated
    USING (TRUE);

ALTER TABLE workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspaces FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workspace_member_select ON workspaces;
CREATE POLICY workspace_member_select
    ON workspaces FOR SELECT TO authenticated
    USING (is_active_workspace_member(id));

DO $tenant_rls$
DECLARE
    table_name TEXT;
    policy_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'workspace_members',
        'workspace_settings',
        'usage_quotas',
        'feature_flags',
        'projects',
        'markets',
        'sources',
        'source_connections',
        'offers',
        'campaigns',
        'project_policies',
        'policy_versions'
    ]
    LOOP
        EXECUTE format(
            'ALTER TABLE %I ENABLE ROW LEVEL SECURITY',
            table_name
        );
        EXECUTE format(
            'ALTER TABLE %I FORCE ROW LEVEL SECURITY',
            table_name
        );
        policy_name := table_name || '_member_select';
        IF EXISTS (
            SELECT 1
            FROM pg_policies
            WHERE schemaname = 'public'
              AND tablename = table_name
              AND policyname = policy_name
        ) THEN
            EXECUTE format(
                'DROP POLICY %I ON %I',
                policy_name,
                table_name
            );
        END IF;
        EXECUTE format(
            'CREATE POLICY %I ON %I FOR SELECT TO authenticated '
            'USING (is_active_workspace_member(workspace_id))',
            policy_name,
            table_name
        );
    END LOOP;
END
$tenant_rls$;

REVOKE ALL PRIVILEGES ON TABLE
    roles,
    monetization_models,
    workspaces,
    workspace_members,
    workspace_settings,
    usage_quotas,
    feature_flags,
    projects,
    markets,
    sources,
    source_connections,
    offers,
    campaigns,
    project_policies,
    policy_versions
FROM PUBLIC;

REVOKE ALL PRIVILEGES ON FUNCTION current_auth_user_id() FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    is_active_workspace_member(UUID) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    create_workspace_v2(UUID, UUID, TEXT, TEXT) FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    create_project_v2(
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
    )
FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    append_project_policy_v2(
        UUID,
        UUID,
        UUID,
        UUID,
        JSONB,
        TEXT,
        BOOLEAN
    )
FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    prevent_policy_version_mutation() FROM PUBLIC;

DO $permissions$
DECLARE
    browser_role TEXT;
BEGIN
    FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated']
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = browser_role) THEN
            EXECUTE format(
                'REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM %I',
                browser_role
            );
        END IF;
    END LOOP;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT SELECT ON TABLE
            roles,
            monetization_models,
            workspaces,
            workspace_members,
            workspace_settings,
            usage_quotas,
            feature_flags,
            projects,
            markets,
            sources,
            source_connections,
            offers,
            campaigns,
            project_policies,
            policy_versions
        TO authenticated;
        GRANT EXECUTE ON FUNCTION
            is_active_workspace_member(UUID) TO authenticated;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT SELECT ON TABLE roles, monetization_models TO service_role;
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
            workspaces,
            workspace_members,
            workspace_settings,
            usage_quotas,
            feature_flags,
            projects,
            markets,
            sources,
            source_connections,
            offers,
            campaigns,
            project_policies
        TO service_role;
        GRANT SELECT, INSERT ON TABLE policy_versions TO service_role;
        GRANT EXECUTE ON FUNCTION
            create_workspace_v2(UUID, UUID, TEXT, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION
            create_project_v2(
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
            )
        TO service_role;
        GRANT EXECUTE ON FUNCTION
            append_project_policy_v2(
                UUID,
                UUID,
                UUID,
                UUID,
                JSONB,
                TEXT,
                BOOLEAN
            )
        TO service_role;
    END IF;
END
$permissions$;

COMMIT;
