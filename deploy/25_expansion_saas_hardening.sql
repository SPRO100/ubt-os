-- Additive Phase 10: controlled expansion and SaaS hardening.
-- Public registration and billing remain deliberately unavailable.
-- Apply only after Phase 9 and while EXPANSION_V10=false.
BEGIN;

CREATE TABLE IF NOT EXISTS platform_capability_catalog (
    platform_key VARCHAR(40) PRIMARY KEY,
    display_name VARCHAR(100) NOT NULL,
    adapter_key VARCHAR(80) NOT NULL,
    capabilities JSONB NOT NULL DEFAULT '{}'::jsonb,
    supported_risk_classes TEXT[] NOT NULL,
    maturity VARCHAR(20) NOT NULL DEFAULT 'EXPERIMENTAL',
    live_write_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    configuration_source VARCHAR(30) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (platform_key ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (adapter_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (char_length(btrim(display_name)) BETWEEN 1 AND 100),
    CHECK (jsonb_typeof(capabilities) = 'object'),
    CHECK (
        cardinality(supported_risk_classes) BETWEEN 1 AND 4
        AND array_position(supported_risk_classes, NULL) IS NULL
        AND supported_risk_classes <@ ARRAY[
            'white_general', 'experimental', 'high_risk', 'custom_tenant'
        ]::TEXT[]
    ),
    CHECK (maturity IN (
        'EXPERIMENTAL', 'CANARY', 'STABLE', 'DEGRADED', 'DISABLED'
    )),
    CHECK (configuration_source IN (
        'canonical_adapter', 'legacy_client', 'planned'
    )),
    CHECK (
        NOT live_write_enabled
        OR maturity IN ('CANARY', 'STABLE', 'DEGRADED')
    )
);

INSERT INTO platform_capability_catalog (
    platform_key, display_name, adapter_key, capabilities,
    supported_risk_classes, maturity, live_write_enabled,
    configuration_source
) VALUES
    (
        'tiktok', 'TikTok', 'native.tiktok',
        '{"validate_connection":true,"publish":true,"fetch_post_id":true,"fetch_metrics":true,"refresh_credentials":true}'::jsonb,
        ARRAY['white_general','experimental','high_risk']::TEXT[],
        'CANARY', TRUE, 'legacy_client'
    ),
    (
        'youtube', 'YouTube', 'native.youtube',
        '{"validate_connection":true,"publish":true,"fetch_post_id":true,"fetch_metrics":true,"refresh_credentials":true}'::jsonb,
        ARRAY['white_general','experimental']::TEXT[],
        'CANARY', TRUE, 'legacy_client'
    ),
    (
        'instagram', 'Instagram', 'native.instagram',
        '{"validate_connection":true,"publish":true,"fetch_post_id":true,"fetch_metrics":true,"refresh_credentials":true}'::jsonb,
        ARRAY['white_general','experimental','high_risk']::TEXT[],
        'CANARY', TRUE, 'legacy_client'
    ),
    (
        'facebook', 'Facebook', 'native.facebook',
        '{"validate_connection":true,"publish":true,"fetch_post_id":true,"fetch_metrics":true,"refresh_credentials":true}'::jsonb,
        ARRAY['white_general','experimental']::TEXT[],
        'CANARY', TRUE, 'legacy_client'
    ),
    (
        'pinterest', 'Pinterest', 'native.pinterest',
        '{"validate_connection":true,"publish":true,"fetch_post_id":true,"fetch_metrics":false,"refresh_credentials":true}'::jsonb,
        ARRAY['white_general','experimental']::TEXT[],
        'CANARY', TRUE, 'legacy_client'
    ),
    (
        'telegram', 'Telegram', 'telegram.channel',
        '{"validate_connection":true,"publish":true,"fetch_post_id":true,"fetch_metrics":false,"refresh_credentials":false}'::jsonb,
        ARRAY['white_general','experimental']::TEXT[],
        'EXPERIMENTAL', FALSE, 'planned'
    ),
    (
        'threads', 'Threads', 'native.threads',
        '{"validate_connection":true,"publish":true,"fetch_post_id":true,"fetch_metrics":false,"refresh_credentials":true}'::jsonb,
        ARRAY['white_general','experimental']::TEXT[],
        'EXPERIMENTAL', FALSE, 'legacy_client'
    ),
    (
        'twitter', 'X', 'native.twitter',
        '{"validate_connection":true,"publish":true,"fetch_post_id":true,"fetch_metrics":false,"refresh_credentials":true}'::jsonb,
        ARRAY['white_general','experimental']::TEXT[],
        'EXPERIMENTAL', FALSE, 'legacy_client'
    ),
    (
        'linkedin', 'LinkedIn', 'native.linkedin',
        '{"validate_connection":true,"publish":true,"fetch_post_id":true,"fetch_metrics":false,"refresh_credentials":true}'::jsonb,
        ARRAY['white_general']::TEXT[],
        'EXPERIMENTAL', FALSE, 'legacy_client'
    ),
    (
        'vk', 'VK', 'planned.vk',
        '{"validate_connection":false,"publish":false,"fetch_post_id":false,"fetch_metrics":false,"refresh_credentials":false}'::jsonb,
        ARRAY['white_general','experimental']::TEXT[],
        'EXPERIMENTAL', FALSE, 'planned'
    ),
    (
        'dzen', 'Дзен', 'planned.dzen',
        '{"validate_connection":false,"publish":false,"fetch_post_id":false,"fetch_metrics":false,"refresh_credentials":false}'::jsonb,
        ARRAY['white_general','experimental']::TEXT[],
        'EXPERIMENTAL', FALSE, 'planned'
    ),
    (
        'rutube', 'Rutube', 'planned.rutube',
        '{"validate_connection":false,"publish":false,"fetch_post_id":false,"fetch_metrics":false,"refresh_credentials":false}'::jsonb,
        ARRAY['white_general','experimental']::TEXT[],
        'EXPERIMENTAL', FALSE, 'planned'
    )
ON CONFLICT (platform_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS workspace_platform_profiles (
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    platform_key VARCHAR(40) NOT NULL
        REFERENCES platform_capability_catalog(platform_key)
        ON DELETE RESTRICT,
    rollout_mode VARCHAR(20) NOT NULL DEFAULT 'off',
    allowed_risk_classes TEXT[] NOT NULL,
    daily_publication_cap INTEGER NOT NULL DEFAULT 1,
    configuration JSONB NOT NULL DEFAULT '{}'::jsonb,
    version INTEGER NOT NULL DEFAULT 1,
    configured_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (workspace_id, platform_key),
    CHECK (rollout_mode IN ('off', 'shadow', 'canary', 'enabled')),
    CHECK (
        cardinality(allowed_risk_classes) BETWEEN 1 AND 4
        AND array_position(allowed_risk_classes, NULL) IS NULL
        AND allowed_risk_classes <@ ARRAY[
            'white_general', 'experimental', 'high_risk', 'custom_tenant'
        ]::TEXT[]
    ),
    CHECK (daily_publication_cap BETWEEN 1 AND 1000),
    CHECK (jsonb_typeof(configuration) = 'object'),
    CHECK (version > 0)
);

CREATE TABLE IF NOT EXISTS domain_groups (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    group_key VARCHAR(80) NOT NULL,
    risk_class VARCHAR(30) NOT NULL,
    ownership_mode VARCHAR(30) NOT NULL DEFAULT 'workspace',
    status VARCHAR(20) NOT NULL DEFAULT 'planned',
    custom_hostname_required BOOLEAN NOT NULL DEFAULT FALSE,
    derived_from_existing BOOLEAN NOT NULL DEFAULT FALSE,
    version INTEGER NOT NULL DEFAULT 1,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, group_key),
    CHECK (group_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (risk_class IN (
        'white_general', 'experimental', 'high_risk', 'custom_tenant'
    )),
    CHECK (ownership_mode IN ('workspace', 'custom_tenant')),
    CHECK (status IN ('planned', 'active', 'paused', 'retired')),
    CHECK (
        (risk_class = 'custom_tenant'
            AND ownership_mode = 'custom_tenant'
            AND custom_hostname_required)
        OR (
            risk_class <> 'custom_tenant'
            AND ownership_mode = 'workspace'
        )
    ),
    CHECK (version > 0)
);

DO $domain_group_preflight$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM tracking_domains
        GROUP BY workspace_id, group_key
        HAVING count(DISTINCT risk_class) > 1
    ) THEN
        RAISE EXCEPTION
            'Phase 10 preflight failed: a domain group mixes risk classes';
    END IF;
END
$domain_group_preflight$;

INSERT INTO domain_groups (
    id, workspace_id, group_key, risk_class, ownership_mode, status,
    custom_hostname_required, derived_from_existing,
    created_by_auth_user_id, created_at, updated_at
)
SELECT
    gen_random_uuid(),
    domain.workspace_id,
    domain.group_key,
    min(domain.risk_class),
    CASE
        WHEN min(domain.risk_class) = 'custom_tenant'
            THEN 'custom_tenant'
        ELSE 'workspace'
    END,
    CASE
        WHEN bool_or(domain.status = 'active') THEN 'active'
        ELSE 'paused'
    END,
    min(domain.risk_class) = 'custom_tenant',
    TRUE,
    (
        array_agg(
            domain.created_by_auth_user_id
            ORDER BY domain.created_at, domain.id
        )
    )[1],
    min(domain.created_at),
    max(domain.updated_at)
FROM tracking_domains domain
GROUP BY domain.workspace_id, domain.group_key
ON CONFLICT (workspace_id, group_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS workspace_risk_profiles (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    profile_key VARCHAR(80) NOT NULL,
    title VARCHAR(160) NOT NULL,
    risk_class VARCHAR(30) NOT NULL,
    domain_group_id UUID NOT NULL,
    allowed_platforms TEXT[] NOT NULL,
    autonomy_ceiling VARCHAR(30) NOT NULL,
    manual_approval_required BOOLEAN NOT NULL DEFAULT TRUE,
    max_daily_publications INTEGER NOT NULL,
    max_budget_minor BIGINT,
    budget_currency VARCHAR(12),
    prohibited_actions TEXT[] NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'draft',
    version INTEGER NOT NULL DEFAULT 1,
    configured_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, profile_key),
    FOREIGN KEY (domain_group_id, workspace_id)
        REFERENCES domain_groups(id, workspace_id) ON DELETE RESTRICT,
    CHECK (profile_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (char_length(btrim(title)) BETWEEN 1 AND 160),
    CHECK (risk_class IN (
        'white_general', 'experimental', 'high_risk', 'custom_tenant'
    )),
    CHECK (
        cardinality(allowed_platforms) BETWEEN 1 AND 20
        AND array_position(allowed_platforms, NULL) IS NULL
    ),
    CHECK (autonomy_ceiling IN (
        'L0_ADVISORY', 'L1_APPROVED_RUNBOOK',
        'L2_BOUNDED_AUTONOMY', 'L3_EMERGENCY_CONTROL'
    )),
    CHECK (max_daily_publications BETWEEN 1 AND 1000),
    CHECK (
        (max_budget_minor IS NULL AND budget_currency IS NULL)
        OR (
            max_budget_minor >= 0
            AND budget_currency ~ '^[A-Z0-9]{3,12}$'
        )
    ),
    CHECK (
        cardinality(prohibited_actions) BETWEEN 1 AND 50
        AND array_position(prohibited_actions, NULL) IS NULL
    ),
    CHECK (
        risk_class <> 'high_risk'
        OR (
            manual_approval_required
            AND autonomy_ceiling IN (
                'L0_ADVISORY', 'L1_APPROVED_RUNBOOK'
            )
            AND max_daily_publications <= 5
            AND ARRAY[
                'account_farming', 'ban_circumvention', 'cloaking'
            ]::TEXT[] <@ prohibited_actions
        )
    ),
    CHECK (status IN ('draft', 'canary', 'active', 'paused', 'retired')),
    CHECK (version > 0)
);

CREATE TABLE IF NOT EXISTS usage_meter_events (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    metric_key VARCHAR(80) NOT NULL,
    quantity NUMERIC(20,6) NOT NULL,
    unit VARCHAR(40) NOT NULL,
    source_type VARCHAR(30) NOT NULL,
    source_reference_hash CHAR(64) NOT NULL,
    idempotency_key VARCHAR(200) NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    recorded_by_type VARCHAR(20) NOT NULL,
    recorded_by_id VARCHAR(200) NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, metric_key, idempotency_key),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (metric_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (quantity > 0),
    CHECK (unit ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (source_type IN (
        'api', 'job', 'publication', 'report', 'storage',
        'llm', 'media', 'manual'
    )),
    CHECK (source_reference_hash ~ '^[0-9a-f]{64}$'),
    CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    ),
    CHECK (jsonb_typeof(metadata) = 'object'),
    CHECK (recorded_by_type IN ('user', 'service', 'worker')),
    CHECK (char_length(btrim(recorded_by_id)) BETWEEN 1 AND 200),
    CHECK (occurred_at <= recorded_at + INTERVAL '5 minutes')
);

CREATE TABLE IF NOT EXISTS tariff_catalog (
    tariff_key VARCHAR(40) PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    description VARCHAR(500) NOT NULL,
    availability VARCHAR(30) NOT NULL DEFAULT 'future_preview',
    quota_defaults JSONB NOT NULL,
    entitlements JSONB NOT NULL,
    billing_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (tariff_key ~ '^[A-Z][A-Z0-9_]{1,39}$'),
    CHECK (char_length(btrim(name)) BETWEEN 1 AND 100),
    CHECK (char_length(btrim(description)) BETWEEN 1 AND 500),
    CHECK (availability IN ('future_preview', 'retired')),
    CHECK (jsonb_typeof(quota_defaults) = 'object'),
    CHECK (jsonb_typeof(entitlements) = 'object'),
    CHECK (NOT billing_enabled)
);

INSERT INTO tariff_catalog (
    tariff_key, name, description, quota_defaults, entitlements
) VALUES
    (
        'PRIVATE',
        'Private',
        'Private-first owner workspace; no public billing',
        '{"projects.monthly":10,"publications.monthly":1000,"staff.active":3}'::jsonb,
        '{"staff_ui":true,"custom_domain":false,"high_risk_profiles":false}'::jsonb
    ),
    (
        'TEAM',
        'Team',
        'Future team preview; not purchasable',
        '{"projects.monthly":50,"publications.monthly":10000,"staff.active":20}'::jsonb,
        '{"staff_ui":true,"custom_domain":true,"high_risk_profiles":true}'::jsonb
    ),
    (
        'SCALE',
        'Scale',
        'Future scale preview; commercial terms are intentionally absent',
        '{"projects.monthly":250,"publications.monthly":100000,"staff.active":100}'::jsonb,
        '{"staff_ui":true,"custom_domain":true,"high_risk_profiles":true}'::jsonb
    )
ON CONFLICT (tariff_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS saas_hardening_assessments (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    status VARCHAR(20) NOT NULL,
    checks JSONB NOT NULL,
    blockers TEXT[] NOT NULL,
    public_launch_allowed BOOLEAN NOT NULL DEFAULT FALSE,
    idempotency_key VARCHAR(200) NOT NULL,
    assessed_by_auth_user_id UUID NOT NULL,
    assessed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, idempotency_key),
    CHECK (status IN ('hardened', 'blocked')),
    CHECK (jsonb_typeof(checks) = 'object'),
    CHECK (array_position(blockers, NULL) IS NULL),
    CHECK (NOT public_launch_allowed),
    CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    )
);

INSERT INTO monetization_models (
    model_key, name, description, configuration
) VALUES
    (
        'HYBRID',
        'Hybrid',
        'Composable fixed and performance-based outcome',
        '{"components_required":true,"calculation":"configured"}'::jsonb
    ),
    (
        'USAGE_BASED',
        'Usage based',
        'Revenue based on measured product usage',
        '{"meter_required":true,"calculation":"configured"}'::jsonb
    ),
    (
        'LICENSE',
        'License',
        'Fixed or recurring license revenue',
        '{"term_required":true,"calculation":"configured"}'::jsonb
    ),
    (
        'RENTAL',
        'Rental',
        'Time-bound rental revenue',
        '{"term_required":true,"calculation":"configured"}'::jsonb
    ),
    (
        'DONATION',
        'Donation',
        'Voluntary attributed contribution',
        '{"calculation":"event_amount"}'::jsonb
    )
ON CONFLICT (model_key) DO NOTHING;

CREATE INDEX IF NOT EXISTS idx_workspace_platform_profiles_rollout_v10
    ON workspace_platform_profiles (
        workspace_id, rollout_mode, platform_key
    );
CREATE INDEX IF NOT EXISTS idx_domain_groups_risk_v10
    ON domain_groups (workspace_id, risk_class, status);
CREATE INDEX IF NOT EXISTS idx_workspace_risk_profiles_status_v10
    ON workspace_risk_profiles (workspace_id, risk_class, status);
CREATE INDEX IF NOT EXISTS idx_usage_meter_events_period_v10
    ON usage_meter_events (
        workspace_id, metric_key, recorded_at DESC
    );
CREATE INDEX IF NOT EXISTS idx_saas_hardening_latest_v10
    ON saas_hardening_assessments (workspace_id, assessed_at DESC);

CREATE OR REPLACE FUNCTION prevent_expansion_evidence_mutation_v10()
RETURNS TRIGGER LANGUAGE plpgsql AS $function$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END
$function$;

DROP TRIGGER IF EXISTS usage_meter_events_append_only_v10
    ON usage_meter_events;
CREATE TRIGGER usage_meter_events_append_only_v10
BEFORE UPDATE OR DELETE ON usage_meter_events
FOR EACH ROW EXECUTE FUNCTION prevent_expansion_evidence_mutation_v10();

DROP TRIGGER IF EXISTS saas_hardening_assessments_append_only_v10
    ON saas_hardening_assessments;
CREATE TRIGGER saas_hardening_assessments_append_only_v10
BEFORE UPDATE OR DELETE ON saas_hardening_assessments
FOR EACH ROW EXECUTE FUNCTION prevent_expansion_evidence_mutation_v10();

CREATE OR REPLACE FUNCTION enforce_tracking_domain_group_v10()
RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_group domain_groups%ROWTYPE;
BEGIN
    SELECT * INTO selected_group
    FROM domain_groups domain_group
    WHERE domain_group.workspace_id = NEW.workspace_id
      AND domain_group.group_key = NEW.group_key;

    IF FOUND THEN
        IF selected_group.risk_class <> NEW.risk_class THEN
            RAISE EXCEPTION
                'tracking domain group cannot mix risk classes';
        END IF;
        IF NEW.status = 'active' AND selected_group.status <> 'active' THEN
            RAISE EXCEPTION
                'active tracking domain requires an active domain group';
        END IF;
    ELSE
        INSERT INTO domain_groups (
            id, workspace_id, group_key, risk_class, ownership_mode,
            status, custom_hostname_required, derived_from_existing,
            created_by_auth_user_id
        ) VALUES (
            gen_random_uuid(),
            NEW.workspace_id,
            NEW.group_key,
            NEW.risk_class,
            CASE
                WHEN NEW.risk_class = 'custom_tenant'
                    THEN 'custom_tenant'
                ELSE 'workspace'
            END,
            CASE WHEN NEW.status = 'active' THEN 'active' ELSE 'paused' END,
            NEW.risk_class = 'custom_tenant',
            TRUE,
            NEW.created_by_auth_user_id
        );
    END IF;
    RETURN NEW;
END
$function$;

DROP TRIGGER IF EXISTS tracking_domains_group_guard_v10
    ON tracking_domains;
CREATE TRIGGER tracking_domains_group_guard_v10
BEFORE INSERT OR UPDATE OF workspace_id, group_key, risk_class
ON tracking_domains
FOR EACH ROW EXECUTE FUNCTION enforce_tracking_domain_group_v10();

CREATE OR REPLACE FUNCTION assert_expansion_manager_v10(
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_owner_only BOOLEAN DEFAULT FALSE
) RETURNS TEXT
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_role TEXT;
BEGIN
    SELECT member.role_key INTO selected_role
    FROM workspace_members member
    WHERE member.workspace_id = p_workspace_id
      AND member.auth_user_id = p_auth_user_id
      AND member.status = 'active';
    IF selected_role IS NULL
       OR (
            p_owner_only
            AND selected_role <> 'owner'
       )
       OR (
            NOT p_owner_only
            AND selected_role NOT IN ('owner', 'admin')
       ) THEN
        RAISE EXCEPTION 'expansion manager access denied';
    END IF;
    RETURN selected_role;
END
$function$;

CREATE OR REPLACE FUNCTION manage_workspace_member_v10(
    p_workspace_id UUID,
    p_actor_auth_user_id UUID,
    p_target_auth_user_id UUID,
    p_role_key TEXT,
    p_status TEXT,
    p_expected_updated_at TIMESTAMPTZ
) RETURNS SETOF workspace_members
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    actor_role TEXT;
    existing workspace_members%ROWTYPE;
    changed workspace_members%ROWTYPE;
BEGIN
    actor_role := assert_expansion_manager_v10(
        p_workspace_id, p_actor_auth_user_id, FALSE
    );
    IF p_target_auth_user_id = p_actor_auth_user_id THEN
        RAISE EXCEPTION 'staff member cannot mutate their own access';
    END IF;
    IF p_role_key NOT IN ('admin', 'editor', 'viewer')
       OR p_status NOT IN ('invited', 'active', 'suspended', 'revoked') THEN
        RAISE EXCEPTION 'staff member role or status is invalid';
    END IF;
    SELECT * INTO existing
    FROM workspace_members member
    WHERE member.workspace_id = p_workspace_id
      AND member.auth_user_id = p_target_auth_user_id
    FOR UPDATE;
    IF FOUND THEN
        IF p_expected_updated_at IS NULL
           OR existing.updated_at <> p_expected_updated_at THEN
            RAISE EXCEPTION 'staff member version conflict';
        END IF;
        IF existing.role_key = 'owner' THEN
            RAISE EXCEPTION 'workspace owner cannot be managed here';
        END IF;
        IF actor_role = 'admin'
           AND (
                existing.role_key = 'admin'
                OR p_role_key = 'admin'
           ) THEN
            RAISE EXCEPTION 'admin cannot manage another admin';
        END IF;
        UPDATE workspace_members SET
            role_key = p_role_key,
            status = p_status,
            joined_at = CASE
                WHEN p_status = 'invited' THEN NULL
                ELSE COALESCE(existing.joined_at, NOW())
            END,
            updated_at = clock_timestamp()
        WHERE workspace_id = p_workspace_id
          AND auth_user_id = p_target_auth_user_id
        RETURNING * INTO changed;
    ELSE
        IF p_expected_updated_at IS NOT NULL THEN
            RAISE EXCEPTION 'staff member version conflict';
        END IF;
        IF p_status NOT IN ('invited', 'active') THEN
            RAISE EXCEPTION
                'new staff member must be invited or active';
        END IF;
        IF actor_role = 'admin' AND p_role_key = 'admin' THEN
            RAISE EXCEPTION 'admin cannot create another admin';
        END IF;
        INSERT INTO workspace_members (
            workspace_id, auth_user_id, role_key, status,
            invited_by_auth_user_id, joined_at
        ) VALUES (
            p_workspace_id, p_target_auth_user_id, p_role_key, p_status,
            p_actor_auth_user_id,
            CASE WHEN p_status = 'active' THEN NOW() ELSE NULL END
        ) RETURNING * INTO changed;
    END IF;
    RETURN NEXT changed;
END
$function$;

CREATE OR REPLACE FUNCTION configure_workspace_platform_v10(
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_platform_key TEXT,
    p_expected_version INTEGER,
    p_payload JSONB
) RETURNS SETOF workspace_platform_profiles
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    catalog platform_capability_catalog%ROWTYPE;
    existing workspace_platform_profiles%ROWTYPE;
    changed workspace_platform_profiles%ROWTYPE;
    rollout_value TEXT;
    risk_values TEXT[];
BEGIN
    PERFORM assert_expansion_manager_v10(
        p_workspace_id, p_auth_user_id, FALSE
    );
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'allowed_risk_classes', '[]'::jsonb)
       ) <> 'array'
       OR jsonb_typeof(
            COALESCE(p_payload->'configuration', '{}'::jsonb)
       ) <> 'object' THEN
        RAISE EXCEPTION 'workspace platform payload is invalid';
    END IF;
    SELECT * INTO catalog
    FROM platform_capability_catalog item
    WHERE item.platform_key = p_platform_key;
    IF NOT FOUND OR catalog.maturity IN ('DISABLED', 'DEGRADED') THEN
        RAISE EXCEPTION 'platform is not available for expansion';
    END IF;
    rollout_value := COALESCE(
        NULLIF(p_payload->>'rollout_mode', ''), 'off'
    );
    risk_values := ARRAY(
        SELECT DISTINCT jsonb_array_elements_text(
            COALESCE(
                p_payload->'allowed_risk_classes',
                '["white_general"]'::jsonb
            )
        )
        ORDER BY 1
    );
    IF NOT risk_values <@ catalog.supported_risk_classes THEN
        RAISE EXCEPTION 'platform risk class is unsupported';
    END IF;
    IF rollout_value = 'canary'
       AND (
            NOT catalog.live_write_enabled
            OR catalog.maturity NOT IN ('CANARY', 'STABLE')
       ) THEN
        RAISE EXCEPTION 'platform is not ready for canary writes';
    END IF;
    IF rollout_value = 'enabled'
       AND (
            NOT catalog.live_write_enabled
            OR catalog.maturity <> 'STABLE'
       ) THEN
        RAISE EXCEPTION 'platform is not stable for full enablement';
    END IF;
    SELECT * INTO existing
    FROM workspace_platform_profiles profile
    WHERE profile.workspace_id = p_workspace_id
      AND profile.platform_key = p_platform_key
    FOR UPDATE;
    IF FOUND THEN
        IF p_expected_version IS NULL
           OR existing.version <> p_expected_version THEN
            RAISE EXCEPTION 'workspace platform version conflict';
        END IF;
        UPDATE workspace_platform_profiles SET
            rollout_mode = rollout_value,
            allowed_risk_classes = risk_values,
            daily_publication_cap = (
                p_payload->>'daily_publication_cap'
            )::INTEGER,
            configuration = COALESCE(
                p_payload->'configuration', '{}'::jsonb
            ),
            version = version + 1,
            configured_by_auth_user_id = p_auth_user_id,
            updated_at = NOW()
        WHERE workspace_id = p_workspace_id
          AND platform_key = p_platform_key
        RETURNING * INTO changed;
    ELSE
        IF p_expected_version IS NOT NULL THEN
            RAISE EXCEPTION 'workspace platform version conflict';
        END IF;
        INSERT INTO workspace_platform_profiles (
            workspace_id, platform_key, rollout_mode,
            allowed_risk_classes, daily_publication_cap, configuration,
            configured_by_auth_user_id
        ) VALUES (
            p_workspace_id, p_platform_key, rollout_value, risk_values,
            (p_payload->>'daily_publication_cap')::INTEGER,
            COALESCE(p_payload->'configuration', '{}'::jsonb),
            p_auth_user_id
        ) RETURNING * INTO changed;
    END IF;
    RETURN NEXT changed;
END
$function$;

CREATE OR REPLACE FUNCTION configure_domain_group_v10(
    p_group_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER,
    p_payload JSONB
) RETURNS SETOF domain_groups
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing domain_groups%ROWTYPE;
    changed domain_groups%ROWTYPE;
    group_key_value TEXT;
    risk_value TEXT;
    ownership_value TEXT;
    status_value TEXT;
    custom_required_value BOOLEAN;
BEGIN
    PERFORM assert_expansion_manager_v10(
        p_workspace_id, p_auth_user_id, FALSE
    );
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'domain group payload is invalid';
    END IF;
    group_key_value := lower(btrim(p_payload->>'group_key'));
    risk_value := p_payload->>'risk_class';
    ownership_value := COALESCE(
        NULLIF(p_payload->>'ownership_mode', ''), 'workspace'
    );
    status_value := COALESCE(
        NULLIF(p_payload->>'status', ''), 'planned'
    );
    custom_required_value := COALESCE(
        (p_payload->>'custom_hostname_required')::BOOLEAN, FALSE
    );
    IF (
        risk_value = 'custom_tenant'
        AND (
            ownership_value <> 'custom_tenant'
            OR NOT custom_required_value
        )
    ) OR (
        risk_value <> 'custom_tenant'
        AND ownership_value <> 'workspace'
    ) THEN
        RAISE EXCEPTION 'domain group ownership is invalid';
    END IF;
    SELECT * INTO existing
    FROM domain_groups domain_group
    WHERE domain_group.workspace_id = p_workspace_id
      AND (
            domain_group.id = p_group_id
            OR domain_group.group_key = group_key_value
      )
    FOR UPDATE;
    IF FOUND THEN
        IF existing.group_key <> group_key_value
           OR existing.risk_class <> risk_value THEN
            RAISE EXCEPTION 'domain group idempotency conflict';
        END IF;
        IF p_expected_version IS NULL
           OR existing.version <> p_expected_version THEN
            RAISE EXCEPTION 'domain group version conflict';
        END IF;
        IF status_value <> 'active'
           AND EXISTS (
                SELECT 1 FROM tracking_domains domain
                WHERE domain.workspace_id = p_workspace_id
                  AND domain.group_key = group_key_value
                  AND domain.status = 'active'
           ) THEN
            RAISE EXCEPTION
                'active tracking domains block domain group retirement';
        END IF;
        UPDATE domain_groups SET
            ownership_mode = ownership_value,
            status = status_value,
            custom_hostname_required = custom_required_value,
            derived_from_existing = FALSE,
            version = version + 1,
            updated_at = NOW()
        WHERE id = existing.id
        RETURNING * INTO changed;
    ELSE
        IF p_expected_version IS NOT NULL THEN
            RAISE EXCEPTION 'domain group version conflict';
        END IF;
        INSERT INTO domain_groups (
            id, workspace_id, group_key, risk_class, ownership_mode,
            status, custom_hostname_required, derived_from_existing,
            created_by_auth_user_id
        ) VALUES (
            p_group_id, p_workspace_id, group_key_value, risk_value,
            ownership_value, status_value, custom_required_value, FALSE,
            p_auth_user_id
        ) RETURNING * INTO changed;
    END IF;
    RETURN NEXT changed;
END
$function$;

CREATE OR REPLACE FUNCTION configure_risk_profile_v10(
    p_profile_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER,
    p_confirmation TEXT,
    p_payload JSONB
) RETURNS SETOF workspace_risk_profiles
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing workspace_risk_profiles%ROWTYPE;
    selected_group domain_groups%ROWTYPE;
    changed workspace_risk_profiles%ROWTYPE;
    profile_key_value TEXT;
    risk_value TEXT;
    status_value TEXT;
    platforms_value TEXT[];
    prohibited_value TEXT[];
    owner_only BOOLEAN;
BEGIN
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(p_payload->'allowed_platforms') <> 'array'
       OR jsonb_typeof(p_payload->'prohibited_actions') <> 'array' THEN
        RAISE EXCEPTION 'risk profile payload is invalid';
    END IF;
    risk_value := p_payload->>'risk_class';
    owner_only := risk_value IN ('high_risk', 'custom_tenant');
    PERFORM assert_expansion_manager_v10(
        p_workspace_id, p_auth_user_id, owner_only
    );
    profile_key_value := lower(btrim(p_payload->>'profile_key'));
    status_value := COALESCE(NULLIF(p_payload->>'status', ''), 'draft');
    platforms_value := ARRAY(
        SELECT DISTINCT jsonb_array_elements_text(
            p_payload->'allowed_platforms'
        )
        ORDER BY 1
    );
    prohibited_value := ARRAY(
        SELECT DISTINCT jsonb_array_elements_text(
            p_payload->'prohibited_actions'
        )
        ORDER BY 1
    );
    SELECT * INTO selected_group
    FROM domain_groups domain_group
    WHERE domain_group.id = (p_payload->>'domain_group_id')::UUID
      AND domain_group.workspace_id = p_workspace_id;
    IF NOT FOUND OR selected_group.risk_class <> risk_value THEN
        RAISE EXCEPTION 'risk profile domain group mismatch';
    END IF;
    IF status_value IN ('canary', 'active')
       AND selected_group.status <> 'active' THEN
        RAISE EXCEPTION 'risk profile requires an active domain group';
    END IF;
    IF status_value IN ('canary', 'active')
       AND NOT EXISTS (
            SELECT 1
            FROM tracking_domains domain
            WHERE domain.workspace_id = p_workspace_id
              AND domain.group_key = selected_group.group_key
              AND domain.risk_class = risk_value
              AND domain.status = 'active'
       ) THEN
        RAISE EXCEPTION
            'risk profile requires an active tracking domain';
    END IF;
    IF status_value IN ('canary', 'active')
       AND EXISTS (
            SELECT 1
            FROM unnest(platforms_value) platform(platform_key)
            LEFT JOIN workspace_platform_profiles profile
              ON profile.workspace_id = p_workspace_id
             AND profile.platform_key = platform.platform_key
            WHERE profile.platform_key IS NULL
               OR profile.rollout_mode NOT IN ('canary', 'enabled')
               OR NOT risk_value = ANY(profile.allowed_risk_classes)
       ) THEN
        RAISE EXCEPTION
            'risk profile platform is not canary-enabled';
    END IF;
    IF risk_value = 'high_risk' THEN
        IF p_confirmation <> 'HIGH_RISK_PROFILE_APPROVED'
           OR NOT COALESCE(
                (p_payload->>'manual_approval_required')::BOOLEAN,
                FALSE
           )
           OR p_payload->>'autonomy_ceiling' NOT IN (
                'L0_ADVISORY', 'L1_APPROVED_RUNBOOK'
           )
           OR (p_payload->>'max_daily_publications')::INTEGER > 5
           OR NOT ARRAY[
                'account_farming', 'ban_circumvention', 'cloaking'
           ]::TEXT[] <@ prohibited_value THEN
            RAISE EXCEPTION
                'high-risk profile requires bounded explicit approval';
        END IF;
    END IF;
    SELECT * INTO existing
    FROM workspace_risk_profiles profile
    WHERE profile.workspace_id = p_workspace_id
      AND (
            profile.id = p_profile_id
            OR profile.profile_key = profile_key_value
      )
    FOR UPDATE;
    IF FOUND THEN
        IF existing.id <> p_profile_id
           OR existing.profile_key <> profile_key_value
           OR existing.risk_class <> risk_value THEN
            RAISE EXCEPTION 'risk profile idempotency conflict';
        END IF;
        IF p_expected_version IS NULL
           OR existing.version <> p_expected_version THEN
            RAISE EXCEPTION 'risk profile version conflict';
        END IF;
        UPDATE workspace_risk_profiles SET
            title = btrim(p_payload->>'title'),
            domain_group_id = selected_group.id,
            allowed_platforms = platforms_value,
            autonomy_ceiling = p_payload->>'autonomy_ceiling',
            manual_approval_required = COALESCE(
                (p_payload->>'manual_approval_required')::BOOLEAN, TRUE
            ),
            max_daily_publications = (
                p_payload->>'max_daily_publications'
            )::INTEGER,
            max_budget_minor = NULLIF(
                p_payload->>'max_budget_minor', ''
            )::BIGINT,
            budget_currency = NULLIF(
                upper(p_payload->>'budget_currency'), ''
            ),
            prohibited_actions = prohibited_value,
            status = status_value,
            version = version + 1,
            configured_by_auth_user_id = p_auth_user_id,
            updated_at = NOW()
        WHERE id = existing.id
        RETURNING * INTO changed;
    ELSE
        IF p_expected_version IS NOT NULL THEN
            RAISE EXCEPTION 'risk profile version conflict';
        END IF;
        INSERT INTO workspace_risk_profiles (
            id, workspace_id, profile_key, title, risk_class,
            domain_group_id, allowed_platforms, autonomy_ceiling,
            manual_approval_required, max_daily_publications,
            max_budget_minor, budget_currency, prohibited_actions,
            status, configured_by_auth_user_id
        ) VALUES (
            p_profile_id, p_workspace_id, profile_key_value,
            btrim(p_payload->>'title'), risk_value, selected_group.id,
            platforms_value, p_payload->>'autonomy_ceiling',
            COALESCE(
                (p_payload->>'manual_approval_required')::BOOLEAN, TRUE
            ),
            (p_payload->>'max_daily_publications')::INTEGER,
            NULLIF(p_payload->>'max_budget_minor', '')::BIGINT,
            NULLIF(upper(p_payload->>'budget_currency'), ''),
            prohibited_value, status_value, p_auth_user_id
        ) RETURNING * INTO changed;
    END IF;
    RETURN NEXT changed;
END
$function$;

CREATE OR REPLACE FUNCTION record_usage_event_v10(
    p_event_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_actor_type TEXT,
    p_actor_id TEXT,
    p_idempotency_key TEXT,
    p_payload JSONB
) RETURNS SETOF usage_meter_events
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing usage_meter_events%ROWTYPE;
    inserted usage_meter_events%ROWTYPE;
BEGIN
    IF p_actor_type = 'user' THEN
        PERFORM assert_expansion_manager_v10(
            p_workspace_id, p_actor_id::UUID, FALSE
        );
    ELSIF p_actor_type NOT IN ('service', 'worker') THEN
        RAISE EXCEPTION 'usage actor type is invalid';
    END IF;
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'metadata', '{}'::jsonb)
       ) <> 'object' THEN
        RAISE EXCEPTION 'usage meter payload is invalid';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM workspaces workspace
        WHERE workspace.id = p_workspace_id
          AND workspace.status = 'active'
    ) THEN
        RAISE EXCEPTION 'usage workspace is inactive';
    END IF;
    IF p_project_id IS NOT NULL
       AND NOT EXISTS (
            SELECT 1 FROM projects project
            WHERE project.id = p_project_id
              AND project.workspace_id = p_workspace_id
       ) THEN
        RAISE EXCEPTION 'usage project is invalid';
    END IF;
    SELECT * INTO existing
    FROM usage_meter_events event
    WHERE event.workspace_id = p_workspace_id
      AND event.metric_key = lower(btrim(p_payload->>'metric_key'))
      AND event.idempotency_key = p_idempotency_key;
    IF FOUND THEN
        IF existing.id <> p_event_id
           OR existing.project_id IS DISTINCT FROM p_project_id
           OR existing.quantity <> (p_payload->>'quantity')::NUMERIC
           OR existing.unit <> lower(btrim(p_payload->>'unit'))
           OR existing.source_type
                <> lower(btrim(p_payload->>'source_type'))
           OR existing.source_reference_hash
                <> lower(p_payload->>'source_reference_hash')
           OR existing.occurred_at
                <> (p_payload->>'occurred_at')::TIMESTAMPTZ
           OR existing.metadata
                <> COALESCE(p_payload->'metadata', '{}'::jsonb)
           OR existing.recorded_by_type <> p_actor_type
           OR existing.recorded_by_id <> p_actor_id THEN
            RAISE EXCEPTION 'usage meter idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    INSERT INTO usage_meter_events (
        id, workspace_id, project_id, metric_key, quantity, unit,
        source_type, source_reference_hash, idempotency_key, occurred_at,
        metadata, recorded_by_type, recorded_by_id
    ) VALUES (
        p_event_id, p_workspace_id, p_project_id,
        lower(btrim(p_payload->>'metric_key')),
        (p_payload->>'quantity')::NUMERIC,
        lower(btrim(p_payload->>'unit')),
        lower(btrim(p_payload->>'source_type')),
        lower(p_payload->>'source_reference_hash'),
        p_idempotency_key,
        (p_payload->>'occurred_at')::TIMESTAMPTZ,
        COALESCE(p_payload->'metadata', '{}'::jsonb),
        p_actor_type, p_actor_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION evaluate_saas_hardening_v10(
    p_assessment_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_idempotency_key TEXT
) RETURNS SETOF saas_hardening_assessments
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing saas_hardening_assessments%ROWTYPE;
    inserted saas_hardening_assessments%ROWTYPE;
    checks_value JSONB;
    technical_ready BOOLEAN;
    blockers_value TEXT[];
BEGIN
    PERFORM assert_expansion_manager_v10(
        p_workspace_id, p_auth_user_id, FALSE
    );
    SELECT * INTO existing
    FROM saas_hardening_assessments assessment
    WHERE assessment.workspace_id = p_workspace_id
      AND assessment.idempotency_key = p_idempotency_key;
    IF FOUND THEN
        IF existing.id <> p_assessment_id THEN
            RAISE EXCEPTION 'SaaS assessment idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;

    checks_value := jsonb_build_object(
        'active_owner', EXISTS (
            SELECT 1 FROM workspace_members member
            WHERE member.workspace_id = p_workspace_id
              AND member.role_key = 'owner'
              AND member.status = 'active'
        ),
        'configurable_quota', EXISTS (
            SELECT 1 FROM usage_quotas quota
            WHERE quota.workspace_id = p_workspace_id
        ),
        'usage_meter_append_only', EXISTS (
            SELECT 1
            FROM pg_trigger trigger
            JOIN pg_class relation ON relation.oid = trigger.tgrelid
            WHERE relation.relname = 'usage_meter_events'
              AND trigger.tgname = 'usage_meter_events_append_only_v10'
              AND NOT trigger.tgisinternal
        ),
        'domain_risk_separation', NOT EXISTS (
            SELECT 1
            FROM tracking_domains domain
            GROUP BY domain.workspace_id, domain.group_key
            HAVING domain.workspace_id = p_workspace_id
               AND count(DISTINCT domain.risk_class) > 1
        ),
        'platform_maturity_honest', NOT EXISTS (
            SELECT 1
            FROM workspace_platform_profiles profile
            JOIN platform_capability_catalog catalog
              ON catalog.platform_key = profile.platform_key
            WHERE profile.workspace_id = p_workspace_id
              AND (
                    (
                        profile.rollout_mode = 'enabled'
                        AND (
                            catalog.maturity <> 'STABLE'
                            OR NOT catalog.live_write_enabled
                        )
                    )
                    OR (
                        profile.rollout_mode = 'canary'
                        AND (
                            catalog.maturity NOT IN ('CANARY', 'STABLE')
                            OR NOT catalog.live_write_enabled
                        )
                    )
              )
        ),
        'high_risk_bounded', NOT EXISTS (
            SELECT 1
            FROM workspace_risk_profiles profile
            WHERE profile.workspace_id = p_workspace_id
              AND profile.risk_class = 'high_risk'
              AND profile.status IN ('canary', 'active')
              AND (
                    NOT profile.manual_approval_required
                    OR profile.autonomy_ceiling NOT IN (
                        'L0_ADVISORY', 'L1_APPROVED_RUNBOOK'
                    )
                    OR profile.max_daily_publications > 5
                    OR NOT ARRAY[
                        'account_farming',
                        'ban_circumvention',
                        'cloaking'
                    ]::TEXT[] <@ profile.prohibited_actions
              )
        ),
        'backup_restore_evidence', EXISTS (
            SELECT 1 FROM backup_restore_rehearsals rehearsal
            WHERE rehearsal.workspace_id = p_workspace_id
              AND rehearsal.status = 'passed'
        ),
        'two_white_pilot_canaries', (
            SELECT count(DISTINCT profile.pilot_type) = 2
            FROM white_pilot_profiles profile
            JOIN LATERAL (
                SELECT run.status
                FROM white_pilot_canary_runs run
                WHERE run.profile_id = profile.id
                  AND run.workspace_id = profile.workspace_id
                ORDER BY run.completed_at DESC, run.id DESC
                LIMIT 1
            ) latest ON latest.status = 'passed'
            WHERE profile.workspace_id = p_workspace_id
              AND profile.pilot_type IN ('tourism', 'korea_auto')
        ),
        'new_tables_force_rls', NOT EXISTS (
            SELECT 1
            FROM unnest(ARRAY[
                'platform_capability_catalog',
                'workspace_platform_profiles',
                'domain_groups',
                'workspace_risk_profiles',
                'usage_meter_events',
                'tariff_catalog',
                'saas_hardening_assessments'
            ]) expected(table_name)
            LEFT JOIN pg_class relation
              ON relation.relname = expected.table_name
             AND relation.relkind = 'r'
            WHERE relation.oid IS NULL
               OR NOT relation.relrowsecurity
               OR NOT relation.relforcerowsecurity
        ),
        'public_registration_disabled', TRUE,
        'billing_disabled', NOT EXISTS (
            SELECT 1 FROM tariff_catalog tariff
            WHERE tariff.billing_enabled
        )
    );
    technical_ready := NOT EXISTS (
        SELECT 1
        FROM jsonb_each_text(checks_value) check_item
        WHERE check_item.value <> 'true'
    );
    blockers_value := ARRAY[
        CASE WHEN technical_ready
            THEN NULL ELSE 'technical_hardening_incomplete' END,
        'public_registration_out_of_scope',
        'billing_out_of_scope',
        'external_security_probe_required'
    ]::TEXT[];
    blockers_value := array_remove(blockers_value, NULL);
    INSERT INTO saas_hardening_assessments (
        id, workspace_id, status, checks, blockers,
        public_launch_allowed, idempotency_key, assessed_by_auth_user_id
    ) VALUES (
        p_assessment_id, p_workspace_id,
        CASE WHEN technical_ready THEN 'hardened' ELSE 'blocked' END,
        checks_value, blockers_value, FALSE, p_idempotency_key,
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION get_expansion_overview_v10(
    p_workspace_id UUID,
    p_auth_user_id UUID
) RETURNS TABLE (overview JSONB)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    members_value JSONB;
    catalog_value JSONB;
    workspace_platforms_value JSONB;
    groups_value JSONB;
    risk_profiles_value JSONB;
    quota_value JSONB;
    unbounded_usage_value JSONB;
    tariffs_value JSONB;
    assessment_value JSONB;
BEGIN
    PERFORM assert_expansion_manager_v10(
        p_workspace_id, p_auth_user_id, FALSE
    );
    SELECT COALESCE(
        jsonb_agg(
            jsonb_build_object(
                'workspace_id', member.workspace_id,
                'auth_user_id', member.auth_user_id,
                'role_key', member.role_key,
                'status', member.status,
                'invited_by_auth_user_id',
                    member.invited_by_auth_user_id,
                'joined_at', member.joined_at,
                'created_at', member.created_at,
                'updated_at', member.updated_at
            )
            ORDER BY member.role_key, member.created_at
        ),
        '[]'::jsonb
    ) INTO members_value
    FROM workspace_members member
    WHERE member.workspace_id = p_workspace_id;

    SELECT COALESCE(
        jsonb_agg(to_jsonb(catalog) ORDER BY catalog.platform_key),
        '[]'::jsonb
    ) INTO catalog_value
    FROM platform_capability_catalog catalog;

    SELECT COALESCE(
        jsonb_agg(to_jsonb(profile) ORDER BY profile.platform_key),
        '[]'::jsonb
    ) INTO workspace_platforms_value
    FROM workspace_platform_profiles profile
    WHERE profile.workspace_id = p_workspace_id;

    SELECT COALESCE(
        jsonb_agg(to_jsonb(domain_group) ORDER BY domain_group.group_key),
        '[]'::jsonb
    ) INTO groups_value
    FROM domain_groups domain_group
    WHERE domain_group.workspace_id = p_workspace_id;

    SELECT COALESCE(
        jsonb_agg(to_jsonb(profile) ORDER BY profile.profile_key),
        '[]'::jsonb
    ) INTO risk_profiles_value
    FROM workspace_risk_profiles profile
    WHERE profile.workspace_id = p_workspace_id;

    SELECT COALESCE(
        jsonb_agg(
            jsonb_build_object(
                'quota_key', quota.quota_key,
                'period', quota.period,
                'limit_value', quota.limit_value,
                'used_value', COALESCE(usage.used_value, 0),
                'remaining_value', GREATEST(
                    quota.limit_value - COALESCE(usage.used_value, 0),
                    0
                ),
                'status', CASE
                    WHEN COALESCE(usage.used_value, 0) >= quota.limit_value
                        THEN 'exhausted'
                    WHEN quota.limit_value > 0
                     AND COALESCE(usage.used_value, 0)
                         >= quota.limit_value * 0.8
                        THEN 'warning'
                    ELSE 'ok'
                END
            )
            ORDER BY quota.quota_key
        ),
        '[]'::jsonb
    ) INTO quota_value
    FROM usage_quotas quota
    LEFT JOIN LATERAL (
        SELECT sum(event.quantity) AS used_value
        FROM usage_meter_events event
        WHERE event.workspace_id = quota.workspace_id
          AND event.metric_key = quota.quota_key
          AND event.recorded_at >= CASE quota.period
              WHEN 'daily' THEN date_trunc('day', NOW())
              WHEN 'weekly' THEN date_trunc('week', NOW())
              WHEN 'monthly' THEN date_trunc('month', NOW())
              ELSE '-infinity'::TIMESTAMPTZ
          END
    ) usage ON TRUE
    WHERE quota.workspace_id = p_workspace_id;

    SELECT COALESCE(
        jsonb_agg(
            jsonb_build_object(
                'metric_key', usage.metric_key,
                'used_value', usage.used_value,
                'unit', usage.unit
            )
            ORDER BY usage.metric_key, usage.unit
        ),
        '[]'::jsonb
    ) INTO unbounded_usage_value
    FROM (
        SELECT
            event.metric_key,
            event.unit,
            sum(event.quantity) AS used_value
        FROM usage_meter_events event
        WHERE event.workspace_id = p_workspace_id
          AND event.recorded_at >= NOW() - INTERVAL '30 days'
          AND NOT EXISTS (
              SELECT 1 FROM usage_quotas quota
              WHERE quota.workspace_id = p_workspace_id
                AND quota.quota_key = event.metric_key
          )
        GROUP BY event.metric_key, event.unit
    ) usage;

    SELECT COALESCE(
        jsonb_agg(to_jsonb(tariff) ORDER BY tariff.tariff_key),
        '[]'::jsonb
    ) INTO tariffs_value
    FROM tariff_catalog tariff
    WHERE tariff.availability = 'future_preview';

    SELECT to_jsonb(assessment) INTO assessment_value
    FROM saas_hardening_assessments assessment
    WHERE assessment.workspace_id = p_workspace_id
    ORDER BY assessment.assessed_at DESC, assessment.id DESC
    LIMIT 1;

    RETURN QUERY SELECT jsonb_build_object(
        'workspace_id', p_workspace_id,
        'members', members_value,
        'platform_catalog', catalog_value,
        'workspace_platforms', workspace_platforms_value,
        'domain_groups', groups_value,
        'risk_profiles', risk_profiles_value,
        'usage', jsonb_build_object(
            'quotas', quota_value,
            'unbounded_last_30_days', unbounded_usage_value
        ),
        'tariff_previews', tariffs_value,
        'latest_saas_assessment', assessment_value,
        'public_saas_launch_allowed', FALSE,
        'out_of_scope', jsonb_build_array(
            'public_registration',
            'online_subscription_payment',
            'production_billing'
        ),
        'generated_at', NOW()
    );
END
$function$;

ALTER TABLE platform_capability_catalog ENABLE ROW LEVEL SECURITY;
ALTER TABLE platform_capability_catalog FORCE ROW LEVEL SECURITY;
ALTER TABLE workspace_platform_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_platform_profiles FORCE ROW LEVEL SECURITY;
ALTER TABLE domain_groups ENABLE ROW LEVEL SECURITY;
ALTER TABLE domain_groups FORCE ROW LEVEL SECURITY;
ALTER TABLE workspace_risk_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_risk_profiles FORCE ROW LEVEL SECURITY;
ALTER TABLE usage_meter_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_meter_events FORCE ROW LEVEL SECURITY;
ALTER TABLE tariff_catalog ENABLE ROW LEVEL SECURITY;
ALTER TABLE tariff_catalog FORCE ROW LEVEL SECURITY;
ALTER TABLE saas_hardening_assessments ENABLE ROW LEVEL SECURITY;
ALTER TABLE saas_hardening_assessments FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS platform_capability_catalog_authenticated_select
    ON platform_capability_catalog;
CREATE POLICY platform_capability_catalog_authenticated_select
ON platform_capability_catalog FOR SELECT TO authenticated
USING (TRUE);
DROP POLICY IF EXISTS tariff_catalog_authenticated_select
    ON tariff_catalog;
CREATE POLICY tariff_catalog_authenticated_select
ON tariff_catalog FOR SELECT TO authenticated
USING (TRUE);

DO $manager_policies$
DECLARE
    table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'workspace_platform_profiles',
        'domain_groups',
        'workspace_risk_profiles',
        'usage_meter_events',
        'saas_hardening_assessments'
    ] LOOP
        EXECUTE format(
            'DROP POLICY IF EXISTS %I ON %I',
            table_name || '_manager_select_v10',
            table_name
        );
        EXECUTE format(
            'CREATE POLICY %I ON %I FOR SELECT TO authenticated '
            'USING (EXISTS ('
            'SELECT 1 FROM workspace_members member '
            'WHERE member.workspace_id = %I.workspace_id '
            'AND member.auth_user_id = NULLIF('
            'current_setting(''request.jwt.claim.sub'', TRUE), '''')::UUID '
            'AND member.status = ''active'' '
            'AND member.role_key IN (''owner'', ''admin'')'
            '))',
            table_name || '_manager_select_v10',
            table_name,
            table_name
        );
    END LOOP;
END
$manager_policies$;

DO $service_policies$
DECLARE
    table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'platform_capability_catalog',
        'workspace_platform_profiles',
        'domain_groups',
        'workspace_risk_profiles',
        'usage_meter_events',
        'tariff_catalog',
        'saas_hardening_assessments'
    ] LOOP
        EXECUTE format(
            'DROP POLICY IF EXISTS %I ON %I',
            table_name || '_service_all_v10',
            table_name
        );
        EXECUTE format(
            'CREATE POLICY %I ON %I FOR ALL TO service_role '
            'USING (TRUE) WITH CHECK (TRUE)',
            table_name || '_service_all_v10',
            table_name
        );
    END LOOP;
END
$service_policies$;

REVOKE ALL ON TABLE
    platform_capability_catalog,
    workspace_platform_profiles,
    domain_groups,
    workspace_risk_profiles,
    usage_meter_events,
    tariff_catalog,
    saas_hardening_assessments
FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION prevent_expansion_evidence_mutation_v10()
    FROM PUBLIC;
REVOKE ALL ON FUNCTION enforce_tracking_domain_group_v10()
    FROM PUBLIC;
REVOKE ALL ON FUNCTION assert_expansion_manager_v10(UUID, UUID, BOOLEAN)
    FROM PUBLIC;
REVOKE ALL ON FUNCTION manage_workspace_member_v10(
    UUID, UUID, UUID, TEXT, TEXT, TIMESTAMPTZ
) FROM PUBLIC;
REVOKE ALL ON FUNCTION configure_workspace_platform_v10(
    UUID, UUID, TEXT, INTEGER, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION configure_domain_group_v10(
    UUID, UUID, UUID, INTEGER, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION configure_risk_profile_v10(
    UUID, UUID, UUID, INTEGER, TEXT, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_usage_event_v10(
    UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION evaluate_saas_hardening_v10(
    UUID, UUID, UUID, TEXT
) FROM PUBLIC;
REVOKE ALL ON FUNCTION get_expansion_overview_v10(UUID, UUID)
    FROM PUBLIC;

DO $grants$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT SELECT ON
            platform_capability_catalog,
            workspace_platform_profiles,
            domain_groups,
            workspace_risk_profiles,
            usage_meter_events,
            tariff_catalog,
            saas_hardening_assessments
        TO authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION enforce_tracking_domain_group_v10()
            TO service_role;
        GRANT EXECUTE ON FUNCTION assert_expansion_manager_v10(UUID, UUID, BOOLEAN)
            TO service_role;
        GRANT EXECUTE ON FUNCTION manage_workspace_member_v10(
            UUID, UUID, UUID, TEXT, TEXT, TIMESTAMPTZ
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION configure_workspace_platform_v10(
            UUID, UUID, TEXT, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION configure_domain_group_v10(
            UUID, UUID, UUID, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION configure_risk_profile_v10(
            UUID, UUID, UUID, INTEGER, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_usage_event_v10(
            UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION evaluate_saas_hardening_v10(
            UUID, UUID, UUID, TEXT
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION get_expansion_overview_v10(UUID, UUID)
            TO service_role;
        GRANT ALL ON
            platform_capability_catalog,
            workspace_platform_profiles,
            domain_groups,
            workspace_risk_profiles,
            usage_meter_events,
            tariff_catalog,
            saas_hardening_assessments
        TO service_role;
        GRANT EXECUTE ON FUNCTION manage_workspace_member_v10(
            UUID, UUID, UUID, TEXT, TEXT, TIMESTAMPTZ
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION configure_workspace_platform_v10(
            UUID, UUID, TEXT, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION configure_domain_group_v10(
            UUID, UUID, UUID, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION configure_risk_profile_v10(
            UUID, UUID, UUID, INTEGER, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_usage_event_v10(
            UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION evaluate_saas_hardening_v10(
            UUID, UUID, UUID, TEXT
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION get_expansion_overview_v10(UUID, UUID)
            TO service_role;
    END IF;
END
$grants$;

COMMIT;
