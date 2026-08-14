-- Additive Content 3.0 Phase 5. Legacy content_plans/creative_assets не меняются.
-- Требует миграции 16–19 и применяется при CONTENT_V3=false.
BEGIN;

CREATE TABLE IF NOT EXISTS brand_profiles (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    profile_key VARCHAR(80) NOT NULL,
    version INTEGER NOT NULL,
    name VARCHAR(200) NOT NULL,
    brand_rules JSONB NOT NULL,
    tone_of_voice JSONB NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    supersedes_id UUID,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (project_id, profile_key, version),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (supersedes_id, workspace_id)
        REFERENCES brand_profiles(id, workspace_id) ON DELETE RESTRICT,
    CHECK (profile_key ~ '^[a-z][a-z0-9_-]{1,79}$'),
    CHECK (version > 0),
    CHECK (char_length(btrim(name)) BETWEEN 1 AND 200),
    CHECK (jsonb_typeof(brand_rules) = 'object'),
    CHECK (jsonb_typeof(tone_of_voice) = 'object'),
    CHECK (status IN ('active', 'retired')),
    CHECK (supersedes_id IS NULL OR supersedes_id <> id)
);

CREATE TABLE IF NOT EXISTS persona_profiles (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    profile_key VARCHAR(80) NOT NULL,
    version INTEGER NOT NULL,
    name VARCHAR(200) NOT NULL,
    persona_rules JSONB NOT NULL,
    tone_of_voice JSONB NOT NULL,
    is_virtual BOOLEAN NOT NULL DEFAULT FALSE,
    fictional_experience_allowed BOOLEAN NOT NULL DEFAULT FALSE,
    required_disclosures TEXT[] NOT NULL DEFAULT '{}'::TEXT[],
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    supersedes_id UUID,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (project_id, profile_key, version),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (supersedes_id, workspace_id)
        REFERENCES persona_profiles(id, workspace_id) ON DELETE RESTRICT,
    CHECK (profile_key ~ '^[a-z][a-z0-9_-]{1,79}$'),
    CHECK (version > 0),
    CHECK (char_length(btrim(name)) BETWEEN 1 AND 200),
    CHECK (jsonb_typeof(persona_rules) = 'object'),
    CHECK (jsonb_typeof(tone_of_voice) = 'object'),
    CHECK (
        array_position(required_disclosures, NULL) IS NULL
        AND cardinality(required_disclosures) <= 20
    ),
    CHECK (NOT fictional_experience_allowed OR is_virtual),
    CHECK (status IN ('active', 'retired')),
    CHECK (supersedes_id IS NULL OR supersedes_id <> id)
);

CREATE TABLE IF NOT EXISTS claims (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    claim_type VARCHAR(40) NOT NULL,
    claim_text TEXT NOT NULL,
    risk_level VARCHAR(20) NOT NULL,
    required_disclosure TEXT,
    replacement_wording TEXT,
    allowed_scopes TEXT[] NOT NULL,
    valid_from TIMESTAMPTZ,
    valid_until TIMESTAMPTZ,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (claim_type IN (
        'PRICE', 'TERM', 'DISTANCE', 'FEATURE', 'RESULT', 'INCOME',
        'TESTIMONIAL', 'CUSTOMER_COUNT', 'GUARANTEE', 'MEDICAL',
        'FINANCIAL', 'OTHER'
    )),
    CHECK (char_length(btrim(claim_text)) BETWEEN 1 AND 10000),
    CHECK (risk_level IN ('low', 'medium', 'high', 'critical')),
    CHECK (
        required_disclosure IS NULL
        OR char_length(btrim(required_disclosure)) BETWEEN 1 AND 2000
    ),
    CHECK (
        replacement_wording IS NULL
        OR char_length(btrim(replacement_wording)) BETWEEN 1 AND 5000
    ),
    CHECK (
        cardinality(allowed_scopes) BETWEEN 1 AND 20
        AND array_position(allowed_scopes, NULL) IS NULL
        AND allowed_scopes <@ ARRAY[
            'PROJECT', 'MARKET', 'CAMPAIGN', 'PLATFORM', 'GEO',
            'SOURCE', 'ACCOUNT'
        ]::TEXT[]
    ),
    CHECK (valid_until IS NULL OR valid_from IS NULL OR valid_until > valid_from),
    CHECK (status IN ('active', 'retired', 'rejected'))
);

CREATE TABLE IF NOT EXISTS claim_evidence (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    claim_id UUID NOT NULL,
    source_type VARCHAR(40) NOT NULL,
    source_reference VARCHAR(2000) NOT NULL,
    title VARCHAR(300) NOT NULL,
    evidence_summary TEXT NOT NULL,
    content_hash VARCHAR(64) NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    valid_from TIMESTAMPTZ,
    expires_at TIMESTAMPTZ,
    status VARCHAR(20) NOT NULL DEFAULT 'accepted',
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (claim_id, workspace_id)
        REFERENCES claims(id, workspace_id) ON DELETE RESTRICT,
    CHECK (source_type IN (
        'official_api', 'official_page', 'contract', 'user_document',
        'experiment', 'internal_metric', 'other'
    )),
    CHECK (char_length(btrim(source_reference)) BETWEEN 1 AND 2000),
    CHECK (char_length(btrim(title)) BETWEEN 1 AND 300),
    CHECK (char_length(btrim(evidence_summary)) BETWEEN 1 AND 20000),
    CHECK (content_hash ~ '^[0-9a-f]{32}([0-9a-f]{32})?$'),
    CHECK (jsonb_typeof(metadata) = 'object'),
    CHECK (expires_at IS NULL OR valid_from IS NULL OR expires_at > valid_from),
    CHECK (status IN ('accepted', 'rejected', 'expired'))
);

CREATE TABLE IF NOT EXISTS content_blueprints (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    campaign_id UUID,
    offer_id UUID,
    brand_profile_id UUID,
    persona_profile_id UUID,
    business_objective VARCHAR(2000) NOT NULL,
    audience JSONB NOT NULL,
    angle VARCHAR(1000) NOT NULL,
    hook_hypothesis VARCHAR(2000) NOT NULL,
    cta VARCHAR(2000) NOT NULL,
    target_platforms TEXT[] NOT NULL,
    language VARCHAR(20) NOT NULL,
    geo VARCHAR(20) NOT NULL,
    format VARCHAR(100) NOT NULL,
    experiment_definition JSONB NOT NULL DEFAULT '{}'::jsonb,
    expected_cost_minor BIGINT NOT NULL DEFAULT 0,
    cost_currency CHAR(3) NOT NULL DEFAULT 'USD',
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (campaign_id)
        REFERENCES campaigns(id) ON DELETE RESTRICT,
    FOREIGN KEY (offer_id, workspace_id)
        REFERENCES offers(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (brand_profile_id, workspace_id)
        REFERENCES brand_profiles(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (persona_profile_id, workspace_id)
        REFERENCES persona_profiles(id, workspace_id) ON DELETE RESTRICT,
    CHECK (char_length(btrim(business_objective)) BETWEEN 1 AND 2000),
    CHECK (jsonb_typeof(audience) = 'object'),
    CHECK (char_length(btrim(angle)) BETWEEN 1 AND 1000),
    CHECK (char_length(btrim(hook_hypothesis)) BETWEEN 1 AND 2000),
    CHECK (char_length(btrim(cta)) BETWEEN 1 AND 2000),
    CHECK (
        cardinality(target_platforms) BETWEEN 1 AND 20
        AND array_position(target_platforms, NULL) IS NULL
    ),
    CHECK (language ~ '^[A-Za-z]{2,3}([_-][A-Za-z0-9]{2,8})?$|^und$'),
    CHECK (geo ~ '^[A-Za-z0-9_-]{2,20}$'),
    CHECK (format ~ '^[a-z][a-z0-9_.-]{1,99}$'),
    CHECK (jsonb_typeof(experiment_definition) = 'object'),
    CHECK (expected_cost_minor >= 0),
    CHECK (cost_currency ~ '^[A-Z]{3}$')
);

CREATE TABLE IF NOT EXISTS content_blueprint_claims (
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    blueprint_id UUID NOT NULL,
    claim_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (blueprint_id, claim_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (blueprint_id, workspace_id)
        REFERENCES content_blueprints(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (claim_id, workspace_id)
        REFERENCES claims(id, workspace_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS master_creatives (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    blueprint_id UUID NOT NULL,
    title VARCHAR(300) NOT NULL,
    content_kind VARCHAR(40) NOT NULL,
    reuse_policy VARCHAR(40) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (blueprint_id, workspace_id)
        REFERENCES content_blueprints(id, workspace_id) ON DELETE RESTRICT,
    CHECK (char_length(btrim(title)) BETWEEN 1 AND 300),
    CHECK (content_kind IN ('text', 'image', 'video', 'carousel', 'audio', 'mixed')),
    CHECK (reuse_policy IN (
        'EXACT_REUSE_ALLOWED', 'PLATFORM_ADAPTATION_REQUIRED',
        'ACCOUNT_EDITION_REQUIRED', 'FULL_UNIQUE_REQUIRED'
    )),
    CHECK (status IN ('active', 'archived'))
);

CREATE TABLE IF NOT EXISTS creative_revisions (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    master_creative_id UUID NOT NULL,
    revision_number INTEGER NOT NULL,
    script TEXT,
    copy_text TEXT,
    media_references JSONB NOT NULL DEFAULT '[]'::jsonb,
    destination_link VARCHAR(2000),
    brand_profile_id UUID,
    persona_profile_id UUID,
    policy_version_id UUID,
    compliance_status VARCHAR(30) NOT NULL,
    compliance_result JSONB NOT NULL,
    generation_lineage JSONB NOT NULL,
    generation_cost_minor BIGINT NOT NULL DEFAULT 0,
    cost_currency CHAR(3) NOT NULL DEFAULT 'USD',
    content_hash VARCHAR(64) NOT NULL,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (master_creative_id, revision_number),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (master_creative_id, workspace_id)
        REFERENCES master_creatives(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (brand_profile_id, workspace_id)
        REFERENCES brand_profiles(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (persona_profile_id, workspace_id)
        REFERENCES persona_profiles(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (policy_version_id)
        REFERENCES policy_versions(id) ON DELETE RESTRICT,
    CHECK (
        COALESCE(char_length(btrim(script)), 0) > 0
        OR COALESCE(char_length(btrim(copy_text)), 0) > 0
        OR jsonb_array_length(media_references) > 0
    ),
    CHECK (revision_number > 0),
    CHECK (jsonb_typeof(media_references) = 'array'),
    CHECK (
        destination_link IS NULL
        OR (
            char_length(destination_link) <= 2000
            AND destination_link ~ '^https://'
        )
    ),
    CHECK (compliance_status IN ('passed', 'rewrite_required', 'blocked')),
    CHECK (jsonb_typeof(compliance_result) = 'object'),
    CHECK (jsonb_typeof(generation_lineage) = 'object'),
    CHECK (generation_cost_minor >= 0),
    CHECK (cost_currency ~ '^[A-Z]{3}$'),
    CHECK (content_hash ~ '^[0-9a-f]{32}([0-9a-f]{32})?$')
);

CREATE TABLE IF NOT EXISTS creative_revision_claims (
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    claim_id UUID NOT NULL,
    evidence_status VARCHAR(20) NOT NULL,
    evidence_ids UUID[] NOT NULL DEFAULT '{}'::UUID[],
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (revision_id, claim_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (revision_id, workspace_id)
        REFERENCES creative_revisions(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (claim_id, workspace_id)
        REFERENCES claims(id, workspace_id) ON DELETE RESTRICT,
    CHECK (evidence_status IN ('supported', 'unsupported', 'expired')),
    CHECK (array_position(evidence_ids, NULL) IS NULL)
);

CREATE TABLE IF NOT EXISTS platform_variants (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    master_creative_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    platform VARCHAR(40) NOT NULL,
    duration_seconds INTEGER,
    aspect_ratio VARCHAR(20),
    safe_zones JSONB NOT NULL DEFAULT '{}'::jsonb,
    caption TEXT,
    thumbnail_reference VARCHAR(2000),
    cta TEXT,
    disclosure TEXT,
    platform_constraints JSONB NOT NULL DEFAULT '{}'::jsonb,
    content_hash VARCHAR(64) NOT NULL,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (revision_id, platform),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (master_creative_id, workspace_id)
        REFERENCES master_creatives(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (revision_id, workspace_id)
        REFERENCES creative_revisions(id, workspace_id) ON DELETE RESTRICT,
    CHECK (platform ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (duration_seconds IS NULL OR duration_seconds BETWEEN 1 AND 7200),
    CHECK (
        aspect_ratio IS NULL
        OR aspect_ratio ~ '^[1-9][0-9]{0,3}:[1-9][0-9]{0,3}$'
    ),
    CHECK (jsonb_typeof(safe_zones) = 'object'),
    CHECK (
        thumbnail_reference IS NULL
        OR char_length(thumbnail_reference) BETWEEN 1 AND 2000
    ),
    CHECK (jsonb_typeof(platform_constraints) = 'object'),
    CHECK (content_hash ~ '^[0-9a-f]{32}([0-9a-f]{32})?$')
);

CREATE TABLE IF NOT EXISTS account_editions (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    master_creative_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    platform_variant_id UUID NOT NULL,
    account_reference VARCHAR(300) NOT NULL,
    reuse_policy VARCHAR(40) NOT NULL,
    changed_elements TEXT[] NOT NULL DEFAULT '{}'::TEXT[],
    edition_payload JSONB NOT NULL,
    similarity_score NUMERIC(5,4) NOT NULL,
    technical_only BOOLEAN NOT NULL DEFAULT FALSE,
    target_segment VARCHAR(500),
    content_hash VARCHAR(64) NOT NULL,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (platform_variant_id, account_reference, content_hash),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (master_creative_id, workspace_id)
        REFERENCES master_creatives(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (revision_id, workspace_id)
        REFERENCES creative_revisions(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (platform_variant_id, workspace_id)
        REFERENCES platform_variants(id, workspace_id) ON DELETE RESTRICT,
    CHECK (char_length(btrim(account_reference)) BETWEEN 1 AND 300),
    CHECK (reuse_policy IN (
        'EXACT_REUSE_ALLOWED', 'PLATFORM_ADAPTATION_REQUIRED',
        'ACCOUNT_EDITION_REQUIRED', 'FULL_UNIQUE_REQUIRED'
    )),
    CHECK (
        array_position(changed_elements, NULL) IS NULL
        AND changed_elements <@ ARRAY[
            'hook', 'opening_frames', 'scene_order', 'b_roll', 'voiceover',
            'persona', 'caption', 'cta', 'thumbnail', 'pacing', 'audio',
            'target_segment'
        ]::TEXT[]
    ),
    CHECK (jsonb_typeof(edition_payload) = 'object'),
    CHECK (similarity_score BETWEEN 0 AND 1),
    CHECK (
        target_segment IS NULL
        OR char_length(btrim(target_segment)) BETWEEN 1 AND 500
    ),
    CHECK (content_hash ~ '^[0-9a-f]{32}([0-9a-f]{32})?$')
);

CREATE TABLE IF NOT EXISTS experiments (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    blueprint_id UUID,
    master_creative_id UUID NOT NULL,
    name VARCHAR(300) NOT NULL,
    hypothesis TEXT NOT NULL,
    control_payload JSONB NOT NULL,
    primary_variable VARCHAR(100) NOT NULL,
    kpi VARCHAR(100) NOT NULL,
    minimum_sample INTEGER NOT NULL,
    decision_window_hours INTEGER NOT NULL,
    stop_conditions JSONB NOT NULL,
    budget_minor BIGINT NOT NULL,
    currency CHAR(3) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'draft',
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (blueprint_id, workspace_id)
        REFERENCES content_blueprints(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (master_creative_id, workspace_id)
        REFERENCES master_creatives(id, workspace_id) ON DELETE RESTRICT,
    CHECK (char_length(btrim(name)) BETWEEN 1 AND 300),
    CHECK (char_length(btrim(hypothesis)) BETWEEN 1 AND 10000),
    CHECK (jsonb_typeof(control_payload) = 'object'),
    CHECK (primary_variable ~ '^[a-z][a-z0-9_.-]{1,99}$'),
    CHECK (kpi ~ '^[A-Z][A-Z0-9_]{1,99}$'),
    CHECK (minimum_sample > 0),
    CHECK (decision_window_hours BETWEEN 1 AND 8760),
    CHECK (jsonb_typeof(stop_conditions) = 'object'),
    CHECK (budget_minor >= 0),
    CHECK (currency ~ '^[A-Z]{3}$'),
    CHECK (status IN ('draft', 'active', 'stopped', 'completed'))
);

CREATE TABLE IF NOT EXISTS experiment_variants (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    experiment_id UUID NOT NULL,
    label VARCHAR(100) NOT NULL,
    variant_payload JSONB NOT NULL,
    changed_variable VARCHAR(100) NOT NULL,
    changed_keys TEXT[] NOT NULL,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (experiment_id, label),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (experiment_id, workspace_id)
        REFERENCES experiments(id, workspace_id) ON DELETE RESTRICT,
    CHECK (char_length(btrim(label)) BETWEEN 1 AND 100),
    CHECK (jsonb_typeof(variant_payload) = 'object'),
    CHECK (changed_variable ~ '^[a-z][a-z0-9_.-]{1,99}$'),
    CHECK (
        cardinality(changed_keys) = 1
        AND array_position(changed_keys, NULL) IS NULL
    )
);

CREATE TABLE IF NOT EXISTS experiment_results (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    experiment_id UUID NOT NULL,
    sample_size INTEGER NOT NULL,
    social_metrics JSONB NOT NULL,
    conversion_metrics JSONB NOT NULL,
    cost_minor BIGINT NOT NULL,
    critical_anomaly BOOLEAN NOT NULL DEFAULT FALSE,
    explicit_human_decision BOOLEAN NOT NULL DEFAULT FALSE,
    conclusion TEXT NOT NULL,
    decision VARCHAR(2000) NOT NULL,
    result JSONB NOT NULL,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (experiment_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (experiment_id, workspace_id)
        REFERENCES experiments(id, workspace_id) ON DELETE RESTRICT,
    CHECK (sample_size >= 0),
    CHECK (jsonb_typeof(social_metrics) = 'object'),
    CHECK (jsonb_typeof(conversion_metrics) = 'object'),
    CHECK (cost_minor >= 0),
    CHECK (char_length(btrim(conclusion)) BETWEEN 1 AND 20000),
    CHECK (char_length(btrim(decision)) BETWEEN 1 AND 2000),
    CHECK (jsonb_typeof(result) = 'object')
);

CREATE TABLE IF NOT EXISTS content_cost_events (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    entity_type VARCHAR(30) NOT NULL,
    entity_id UUID NOT NULL,
    event_kind VARCHAR(20) NOT NULL,
    component VARCHAR(50) NOT NULL,
    provider VARCHAR(100),
    model VARCHAR(100),
    quantity NUMERIC(18,6) NOT NULL DEFAULT 1,
    unit VARCHAR(40) NOT NULL DEFAULT 'operation',
    amount_minor BIGINT NOT NULL,
    currency CHAR(3) NOT NULL,
    source_event_id UUID,
    idempotency_key VARCHAR(200) NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by_type VARCHAR(20) NOT NULL,
    created_by_id VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, idempotency_key),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (source_event_id, workspace_id)
        REFERENCES content_cost_events(id, workspace_id) ON DELETE RESTRICT,
    CHECK (entity_type IN (
        'blueprint', 'master', 'revision', 'platform_variant',
        'account_edition', 'experiment'
    )),
    CHECK (event_kind IN ('incurred', 'allocated', 'adjustment')),
    CHECK (component IN (
        'research', 'copy_generation', 'image_generation', 'video_generation',
        'tts', 'rendering', 'adaptation', 'human_review', 'other'
    )),
    CHECK (
        provider IS NULL
        OR char_length(btrim(provider)) BETWEEN 1 AND 100
    ),
    CHECK (model IS NULL OR char_length(btrim(model)) BETWEEN 1 AND 100),
    CHECK (quantity > 0),
    CHECK (unit ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (amount_minor >= 0),
    CHECK (currency ~ '^[A-Z]{3}$'),
    CHECK (
        (event_kind = 'allocated' AND source_event_id IS NOT NULL)
        OR (event_kind <> 'allocated' AND source_event_id IS NULL)
    ),
    CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    ),
    CHECK (jsonb_typeof(metadata) = 'object'),
    CHECK (created_by_type IN ('user', 'system', 'provider')),
    CHECK (char_length(btrim(created_by_id)) BETWEEN 1 AND 200)
);

CREATE INDEX IF NOT EXISTS idx_brand_profiles_project
    ON brand_profiles (workspace_id, project_id, profile_key, version DESC);
CREATE INDEX IF NOT EXISTS idx_persona_profiles_project
    ON persona_profiles (workspace_id, project_id, profile_key, version DESC);
CREATE INDEX IF NOT EXISTS idx_claims_project
    ON claims (workspace_id, project_id, status, risk_level);
CREATE INDEX IF NOT EXISTS idx_claim_evidence_claim
    ON claim_evidence (workspace_id, claim_id, status, expires_at);
CREATE INDEX IF NOT EXISTS idx_blueprints_project
    ON content_blueprints (workspace_id, project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_masters_project
    ON master_creatives (workspace_id, project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_revisions_master
    ON creative_revisions (
        workspace_id, master_creative_id, revision_number DESC
    );
CREATE INDEX IF NOT EXISTS idx_platform_variants_revision
    ON platform_variants (workspace_id, revision_id, platform);
CREATE INDEX IF NOT EXISTS idx_account_editions_variant
    ON account_editions (
        workspace_id, platform_variant_id, account_reference
    );
CREATE INDEX IF NOT EXISTS idx_experiments_master
    ON experiments (workspace_id, master_creative_id, status);
CREATE INDEX IF NOT EXISTS idx_content_cost_entity
    ON content_cost_events (
        workspace_id, entity_type, entity_id, created_at
    );

CREATE OR REPLACE FUNCTION prevent_content_history_mutation_v5()
RETURNS TRIGGER LANGUAGE plpgsql AS $function$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END
$function$;

DO $append_only$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'brand_profiles', 'persona_profiles', 'claims', 'claim_evidence',
        'content_blueprints', 'content_blueprint_claims', 'master_creatives',
        'creative_revisions', 'creative_revision_claims', 'platform_variants',
        'account_editions', 'experiments', 'experiment_variants',
        'experiment_results', 'content_cost_events'
    ] LOOP
        EXECUTE format(
            'DROP TRIGGER IF EXISTS %I ON %I',
            table_name || '_append_only_v5',
            table_name
        );
        EXECUTE format(
            'CREATE TRIGGER %I BEFORE UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION prevent_content_history_mutation_v5()',
            table_name || '_append_only_v5',
            table_name
        );
    END LOOP;
END
$append_only$;

CREATE OR REPLACE FUNCTION content_json_changed_keys_v5(
    p_control JSONB,
    p_variant JSONB
) RETURNS TEXT[]
LANGUAGE sql IMMUTABLE
AS $function$
    SELECT COALESCE(array_agg(changed.key ORDER BY changed.key), '{}'::TEXT[])
    FROM (
        SELECT keys.key
        FROM (
            SELECT jsonb_object_keys(p_control) AS key
            UNION
            SELECT jsonb_object_keys(p_variant) AS key
        ) keys
        WHERE p_control->keys.key IS DISTINCT FROM p_variant->keys.key
    ) changed
$function$;

CREATE OR REPLACE FUNCTION assert_content_entity_v5(
    p_workspace_id UUID,
    p_project_id UUID,
    p_entity_type TEXT,
    p_entity_id UUID
) RETURNS VOID
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE entity_exists BOOLEAN := FALSE;
BEGIN
    CASE p_entity_type
        WHEN 'blueprint' THEN
            SELECT EXISTS (
                SELECT 1 FROM content_blueprints
                WHERE id = p_entity_id
                  AND workspace_id = p_workspace_id
                  AND project_id = p_project_id
            ) INTO entity_exists;
        WHEN 'master' THEN
            SELECT EXISTS (
                SELECT 1 FROM master_creatives
                WHERE id = p_entity_id
                  AND workspace_id = p_workspace_id
                  AND project_id = p_project_id
            ) INTO entity_exists;
        WHEN 'revision' THEN
            SELECT EXISTS (
                SELECT 1 FROM creative_revisions
                WHERE id = p_entity_id
                  AND workspace_id = p_workspace_id
                  AND project_id = p_project_id
            ) INTO entity_exists;
        WHEN 'platform_variant' THEN
            SELECT EXISTS (
                SELECT 1 FROM platform_variants
                WHERE id = p_entity_id
                  AND workspace_id = p_workspace_id
                  AND project_id = p_project_id
            ) INTO entity_exists;
        WHEN 'account_edition' THEN
            SELECT EXISTS (
                SELECT 1 FROM account_editions
                WHERE id = p_entity_id
                  AND workspace_id = p_workspace_id
                  AND project_id = p_project_id
            ) INTO entity_exists;
        WHEN 'experiment' THEN
            SELECT EXISTS (
                SELECT 1 FROM experiments
                WHERE id = p_entity_id
                  AND workspace_id = p_workspace_id
                  AND project_id = p_project_id
            ) INTO entity_exists;
        ELSE
            RAISE EXCEPTION 'content cost entity type is invalid';
    END CASE;
    IF NOT entity_exists THEN
        RAISE EXCEPTION 'content cost entity not found';
    END IF;
END
$function$;

CREATE OR REPLACE FUNCTION create_brand_profile_v5(
    p_profile_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF brand_profiles
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing brand_profiles%ROWTYPE;
    inserted brand_profiles%ROWTYPE;
    key_value TEXT;
    next_version INTEGER;
    supersedes_value UUID;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'brand_rules', 'null')) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'tone_of_voice', 'null')) <> 'object' THEN
        RAISE EXCEPTION 'brand profile payload is invalid';
    END IF;
    PERFORM 1 FROM projects
    WHERE id = p_project_id AND workspace_id = p_workspace_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'project not found'; END IF;
    SELECT * INTO existing FROM brand_profiles WHERE id = p_profile_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.project_id <> p_project_id THEN
            RAISE EXCEPTION 'brand profile idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    key_value := lower(btrim(COALESCE(p_payload->>'profile_key', '')));
    supersedes_value := NULLIF(p_payload->>'supersedes_id', '')::UUID;
    SELECT COALESCE(MAX(version), 0) + 1 INTO next_version
    FROM brand_profiles
    WHERE project_id = p_project_id AND profile_key = key_value;
    IF supersedes_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM brand_profiles
        WHERE id = supersedes_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND profile_key = key_value
          AND version = next_version - 1
    ) THEN
        RAISE EXCEPTION 'brand profile predecessor is invalid';
    END IF;
    IF next_version > 1 AND supersedes_value IS NULL THEN
        RAISE EXCEPTION 'brand profile update requires predecessor';
    END IF;
    INSERT INTO brand_profiles (
        id, workspace_id, project_id, profile_key, version, name,
        brand_rules, tone_of_voice, status, supersedes_id,
        created_by_auth_user_id
    ) VALUES (
        p_profile_id, p_workspace_id, p_project_id, key_value, next_version,
        btrim(p_payload->>'name'), p_payload->'brand_rules',
        p_payload->'tone_of_voice',
        COALESCE(NULLIF(p_payload->>'status', ''), 'active'),
        supersedes_value, p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION create_persona_profile_v5(
    p_profile_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF persona_profiles
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing persona_profiles%ROWTYPE;
    inserted persona_profiles%ROWTYPE;
    key_value TEXT;
    next_version INTEGER;
    supersedes_value UUID;
    disclosures_value TEXT[];
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'persona_rules', 'null')) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'tone_of_voice', 'null')) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'required_disclosures', 'null')
       ) <> 'array' THEN
        RAISE EXCEPTION 'persona profile payload is invalid';
    END IF;
    PERFORM 1 FROM projects
    WHERE id = p_project_id AND workspace_id = p_workspace_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'project not found'; END IF;
    SELECT * INTO existing FROM persona_profiles WHERE id = p_profile_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.project_id <> p_project_id THEN
            RAISE EXCEPTION 'persona profile idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    key_value := lower(btrim(COALESCE(p_payload->>'profile_key', '')));
    supersedes_value := NULLIF(p_payload->>'supersedes_id', '')::UUID;
    disclosures_value := ARRAY(
        SELECT selected.value
        FROM jsonb_array_elements_text(p_payload->'required_disclosures')
            AS selected(value)
    );
    SELECT COALESCE(MAX(version), 0) + 1 INTO next_version
    FROM persona_profiles
    WHERE project_id = p_project_id AND profile_key = key_value;
    IF supersedes_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM persona_profiles
        WHERE id = supersedes_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND profile_key = key_value
          AND version = next_version - 1
    ) THEN
        RAISE EXCEPTION 'persona profile predecessor is invalid';
    END IF;
    IF next_version > 1 AND supersedes_value IS NULL THEN
        RAISE EXCEPTION 'persona profile update requires predecessor';
    END IF;
    INSERT INTO persona_profiles (
        id, workspace_id, project_id, profile_key, version, name,
        persona_rules, tone_of_voice, is_virtual,
        fictional_experience_allowed, required_disclosures, status,
        supersedes_id, created_by_auth_user_id
    ) VALUES (
        p_profile_id, p_workspace_id, p_project_id, key_value, next_version,
        btrim(p_payload->>'name'), p_payload->'persona_rules',
        p_payload->'tone_of_voice',
        COALESCE((p_payload->>'is_virtual')::BOOLEAN, FALSE),
        COALESCE(
            (p_payload->>'fictional_experience_allowed')::BOOLEAN,
            FALSE
        ),
        disclosures_value,
        COALESCE(NULLIF(p_payload->>'status', ''), 'active'),
        supersedes_value, p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION create_claim_v5(
    p_claim_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF claims
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing claims%ROWTYPE;
    inserted claims%ROWTYPE;
    scopes_value TEXT[];
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'allowed_scopes', 'null')) <> 'array' THEN
        RAISE EXCEPTION 'claim payload is invalid';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id AND workspace_id = p_workspace_id
    ) THEN RAISE EXCEPTION 'project not found'; END IF;
    SELECT * INTO existing FROM claims WHERE id = p_claim_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.project_id <> p_project_id THEN
            RAISE EXCEPTION 'claim idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    scopes_value := ARRAY(
        SELECT upper(selected.value)
        FROM jsonb_array_elements_text(p_payload->'allowed_scopes')
            AS selected(value)
    );
    INSERT INTO claims (
        id, workspace_id, project_id, claim_type, claim_text, risk_level,
        required_disclosure, replacement_wording, allowed_scopes, valid_from,
        valid_until, status, created_by_auth_user_id
    ) VALUES (
        p_claim_id, p_workspace_id, p_project_id,
        upper(COALESCE(p_payload->>'claim_type', '')),
        btrim(p_payload->>'claim_text'),
        lower(COALESCE(p_payload->>'risk_level', '')),
        NULLIF(btrim(COALESCE(p_payload->>'required_disclosure', '')), ''),
        NULLIF(btrim(COALESCE(p_payload->>'replacement_wording', '')), ''),
        scopes_value, NULLIF(p_payload->>'valid_from', '')::TIMESTAMPTZ,
        NULLIF(p_payload->>'valid_until', '')::TIMESTAMPTZ,
        COALESCE(NULLIF(p_payload->>'status', ''), 'active'),
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION add_claim_evidence_v5(
    p_evidence_id UUID,
    p_claim_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF claim_evidence
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing claim_evidence%ROWTYPE;
    inserted claim_evidence%ROWTYPE;
    hash_value TEXT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'metadata', '{}'::jsonb)) <> 'object' THEN
        RAISE EXCEPTION 'claim evidence payload is invalid';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM claims
        WHERE id = p_claim_id
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND status = 'active'
    ) THEN RAISE EXCEPTION 'active claim not found'; END IF;
    SELECT * INTO existing FROM claim_evidence WHERE id = p_evidence_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.claim_id <> p_claim_id THEN
            RAISE EXCEPTION 'claim evidence idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    hash_value := lower(COALESCE(
        NULLIF(p_payload->>'content_hash', ''),
        md5(
            COALESCE(p_payload->>'source_reference', '')
            || COALESCE(p_payload->>'evidence_summary', '')
        )
    ));
    INSERT INTO claim_evidence (
        id, workspace_id, project_id, claim_id, source_type,
        source_reference, title, evidence_summary, content_hash, metadata,
        valid_from, expires_at, status, created_by_auth_user_id
    ) VALUES (
        p_evidence_id, p_workspace_id, p_project_id, p_claim_id,
        lower(COALESCE(p_payload->>'source_type', '')),
        btrim(p_payload->>'source_reference'), btrim(p_payload->>'title'),
        btrim(p_payload->>'evidence_summary'), hash_value,
        COALESCE(p_payload->'metadata', '{}'::jsonb),
        NULLIF(p_payload->>'valid_from', '')::TIMESTAMPTZ,
        NULLIF(p_payload->>'expires_at', '')::TIMESTAMPTZ,
        COALESCE(NULLIF(p_payload->>'status', ''), 'accepted'),
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION create_content_blueprint_v5(
    p_blueprint_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF content_blueprints
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing content_blueprints%ROWTYPE;
    inserted content_blueprints%ROWTYPE;
    claim_ids_value UUID[];
    platforms_value TEXT[];
    campaign_value UUID;
    offer_value UUID;
    brand_value UUID;
    persona_value UUID;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'audience', 'null')) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'claim_ids', 'null')) <> 'array'
       OR jsonb_typeof(
            COALESCE(p_payload->'target_platforms', 'null')
       ) <> 'array'
       OR jsonb_typeof(
            COALESCE(p_payload->'experiment_definition', '{}'::jsonb)
       ) <> 'object' THEN
        RAISE EXCEPTION 'content blueprint payload is invalid';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id AND workspace_id = p_workspace_id
    ) THEN RAISE EXCEPTION 'project not found'; END IF;
    SELECT * INTO existing FROM content_blueprints WHERE id = p_blueprint_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.project_id <> p_project_id THEN
            RAISE EXCEPTION 'content blueprint idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    claim_ids_value := ARRAY(
        SELECT selected.value::UUID
        FROM jsonb_array_elements_text(p_payload->'claim_ids')
            AS selected(value)
    );
    platforms_value := ARRAY(
        SELECT lower(selected.value)
        FROM jsonb_array_elements_text(p_payload->'target_platforms')
            AS selected(value)
    );
    campaign_value := NULLIF(p_payload->>'campaign_id', '')::UUID;
    offer_value := NULLIF(p_payload->>'offer_id', '')::UUID;
    brand_value := NULLIF(p_payload->>'brand_profile_id', '')::UUID;
    persona_value := NULLIF(p_payload->>'persona_profile_id', '')::UUID;
    IF cardinality(claim_ids_value) <> (
        SELECT count(DISTINCT selected.claim_id)
        FROM unnest(claim_ids_value) AS selected(claim_id)
    ) THEN RAISE EXCEPTION 'content blueprint claims contain duplicates'; END IF;
    IF cardinality(platforms_value) <> (
        SELECT count(DISTINCT selected.platform)
        FROM unnest(platforms_value) AS selected(platform)
    ) OR EXISTS (
        SELECT 1 FROM unnest(platforms_value) AS selected(platform)
        WHERE selected.platform !~ '^[a-z][a-z0-9_.-]{1,39}$'
    ) THEN
        RAISE EXCEPTION 'content blueprint platforms are invalid';
    END IF;
    IF EXISTS (
        SELECT 1 FROM unnest(claim_ids_value) AS selected(id)
        WHERE NOT EXISTS (
            SELECT 1 FROM claims claim
            WHERE claim.id = selected.id
              AND claim.workspace_id = p_workspace_id
              AND claim.project_id = p_project_id
            AND claim.status = 'active'
        )
    ) THEN RAISE EXCEPTION 'content blueprint claim is invalid'; END IF;
    IF campaign_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM campaigns
        WHERE id = campaign_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'content blueprint campaign is invalid'; END IF;
    IF offer_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM offers
        WHERE id = offer_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'content blueprint offer is invalid'; END IF;
    IF brand_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM brand_profiles
        WHERE id = brand_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND status = 'active'
    ) THEN RAISE EXCEPTION 'content blueprint brand profile is invalid'; END IF;
    IF persona_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM persona_profiles
        WHERE id = persona_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND status = 'active'
    ) THEN RAISE EXCEPTION 'content blueprint persona profile is invalid'; END IF;
    INSERT INTO content_blueprints (
        id, workspace_id, project_id, campaign_id, offer_id, brand_profile_id,
        persona_profile_id, business_objective, audience, angle,
        hook_hypothesis, cta, target_platforms, language, geo, format,
        experiment_definition, expected_cost_minor, cost_currency,
        created_by_auth_user_id
    ) VALUES (
        p_blueprint_id, p_workspace_id, p_project_id, campaign_value,
        offer_value, brand_value, persona_value,
        btrim(p_payload->>'business_objective'), p_payload->'audience',
        btrim(p_payload->>'angle'), btrim(p_payload->>'hook_hypothesis'),
        btrim(p_payload->>'cta'), platforms_value,
        COALESCE(NULLIF(p_payload->>'language', ''), 'und'),
        p_payload->>'geo', lower(p_payload->>'format'),
        COALESCE(p_payload->'experiment_definition', '{}'::jsonb),
        COALESCE((p_payload->>'expected_cost_minor')::BIGINT, 0),
        COALESCE(NULLIF(p_payload->>'cost_currency', ''), 'USD'),
        p_auth_user_id
    ) RETURNING * INTO inserted;
    INSERT INTO content_blueprint_claims (
        workspace_id, project_id, blueprint_id, claim_id
    )
    SELECT p_workspace_id, p_project_id, p_blueprint_id, selected.claim_id
    FROM unnest(claim_ids_value) AS selected(claim_id);
    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        p_workspace_id, p_project_id, 'content.blueprint_created', 'user',
        p_auth_user_id::TEXT, 'Content blueprint created',
        jsonb_build_object(
            'blueprint_id', p_blueprint_id,
            'claim_count', cardinality(claim_ids_value),
            'target_platforms', platforms_value
        )
    );
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION create_master_creative_v5(
    p_master_id UUID,
    p_blueprint_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF master_creatives
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing master_creatives%ROWTYPE;
    inserted master_creatives%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'master creative payload is invalid';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM content_blueprints
        WHERE id = p_blueprint_id
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'content blueprint not found'; END IF;
    SELECT * INTO existing FROM master_creatives WHERE id = p_master_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.blueprint_id <> p_blueprint_id THEN
            RAISE EXCEPTION 'master creative idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    INSERT INTO master_creatives (
        id, workspace_id, project_id, blueprint_id, title, content_kind,
        reuse_policy, status, created_by_auth_user_id
    ) VALUES (
        p_master_id, p_workspace_id, p_project_id, p_blueprint_id,
        btrim(p_payload->>'title'),
        lower(COALESCE(p_payload->>'content_kind', '')),
        upper(COALESCE(p_payload->>'reuse_policy', '')),
        COALESCE(NULLIF(p_payload->>'status', ''), 'active'),
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION append_creative_revision_v5(
    p_revision_id UUID,
    p_master_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF creative_revisions
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_master master_creatives%ROWTYPE;
    selected_blueprint content_blueprints%ROWTYPE;
    selected_persona persona_profiles%ROWTYPE;
    existing creative_revisions%ROWTYPE;
    inserted creative_revisions%ROWTYPE;
    selected_claim claims%ROWTYPE;
    claim_id_value UUID;
    claim_ids_value UUID[];
    evidence_ids_value UUID[];
    brand_value UUID;
    persona_value UUID;
    policy_value UUID;
    next_revision INTEGER;
    unsupported_count INTEGER := 0;
    blocking_count INTEGER := 0;
    replacements JSONB := '{}'::jsonb;
    deterministic_block BOOLEAN := FALSE;
    persona_block BOOLEAN := FALSE;
    full_text TEXT;
    compliance_value TEXT;
    compliance_payload JSONB;
    hash_value TEXT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'media_references', 'null')
       ) <> 'array'
       OR jsonb_typeof(
            COALESCE(p_payload->'claim_ids', 'null')
       ) <> 'array'
       OR jsonb_typeof(
            COALESCE(p_payload->'generation_lineage', 'null')
       ) <> 'object' THEN
        RAISE EXCEPTION 'creative revision payload is invalid';
    END IF;
    SELECT * INTO selected_master FROM master_creatives
    WHERE id = p_master_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id
      AND status = 'active'
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'active master creative not found'; END IF;
    SELECT * INTO selected_blueprint FROM content_blueprints
    WHERE id = selected_master.blueprint_id
      AND workspace_id = p_workspace_id;
    SELECT * INTO existing FROM creative_revisions WHERE id = p_revision_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.master_creative_id <> p_master_id THEN
            RAISE EXCEPTION 'creative revision idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    claim_ids_value := ARRAY(
        SELECT selected.value::UUID
        FROM jsonb_array_elements_text(p_payload->'claim_ids')
            AS selected(value)
    );
    IF cardinality(claim_ids_value) <> (
        SELECT count(DISTINCT selected.claim_id)
        FROM unnest(claim_ids_value) AS selected(claim_id)
    ) THEN RAISE EXCEPTION 'creative revision claims contain duplicates'; END IF;
    IF EXISTS (
        SELECT 1 FROM unnest(claim_ids_value) AS selected(id)
        WHERE NOT EXISTS (
            SELECT 1 FROM claims claim
            WHERE claim.id = selected.id
              AND claim.workspace_id = p_workspace_id
              AND claim.project_id = p_project_id
              AND claim.status = 'active'
              AND (claim.valid_from IS NULL OR claim.valid_from <= NOW())
              AND (claim.valid_until IS NULL OR claim.valid_until > NOW())
        )
    ) THEN RAISE EXCEPTION 'creative revision claim is invalid'; END IF;
    IF EXISTS (
        SELECT 1 FROM unnest(claim_ids_value) AS selected(id)
        WHERE NOT EXISTS (
            SELECT 1 FROM content_blueprint_claims blueprint_claim
            WHERE blueprint_claim.blueprint_id = selected_master.blueprint_id
              AND blueprint_claim.claim_id = selected.id
        )
    ) THEN RAISE EXCEPTION 'creative revision claim is outside blueprint'; END IF;

    brand_value := COALESCE(
        NULLIF(p_payload->>'brand_profile_id', '')::UUID,
        selected_blueprint.brand_profile_id
    );
    persona_value := COALESCE(
        NULLIF(p_payload->>'persona_profile_id', '')::UUID,
        selected_blueprint.persona_profile_id
    );
    IF brand_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM brand_profiles
        WHERE id = brand_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND status = 'active'
    ) THEN RAISE EXCEPTION 'active brand profile not found'; END IF;
    IF persona_value IS NOT NULL THEN
        SELECT * INTO selected_persona FROM persona_profiles
        WHERE id = persona_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND status = 'active';
        IF NOT FOUND THEN RAISE EXCEPTION 'active persona profile not found'; END IF;
    END IF;
    SELECT policy.active_version_id INTO policy_value
    FROM project_policies policy
    WHERE policy.workspace_id = p_workspace_id
      AND policy.project_id = p_project_id;

    full_text := concat_ws(
        E'\n',
        NULLIF(btrim(COALESCE(p_payload->>'script', '')), ''),
        NULLIF(btrim(COALESCE(p_payload->>'copy_text', '')), '')
    );
    deterministic_block := full_text ~* (
        '(guaranteed[[:space:]]+(result|profit|win)|100%[[:space:]]*'
        '(result|win|works?)|гарантир[^[:space:]]*[[:space:]]+'
        '(результат|доход|выигрыш)|лечит|вылечит|cures?[[:space:]])'
    );
    IF persona_value IS NOT NULL
       AND selected_persona.is_virtual
       AND NOT selected_persona.fictional_experience_allowed
       AND full_text ~* (
            '(I[[:space:]]+(tried|used)|my[[:space:]]+experience|'
            'я[[:space:]]+(попробовал|использовал)|мой[[:space:]]+опыт)'
       ) THEN
        persona_block := TRUE;
    END IF;

    FOREACH claim_id_value IN ARRAY claim_ids_value LOOP
        SELECT * INTO selected_claim FROM claims
        WHERE id = claim_id_value AND workspace_id = p_workspace_id;
        evidence_ids_value := ARRAY(
            SELECT evidence.id
            FROM claim_evidence evidence
            WHERE evidence.workspace_id = p_workspace_id
              AND evidence.project_id = p_project_id
              AND evidence.claim_id = selected_claim.id
              AND evidence.status = 'accepted'
              AND (evidence.valid_from IS NULL OR evidence.valid_from <= NOW())
              AND (evidence.expires_at IS NULL OR evidence.expires_at > NOW())
            ORDER BY evidence.created_at, evidence.id
        );
        IF cardinality(evidence_ids_value) = 0 THEN
            unsupported_count := unsupported_count + 1;
            IF selected_claim.replacement_wording IS NULL THEN
                blocking_count := blocking_count + 1;
            ELSE
                replacements := replacements || jsonb_build_object(
                    selected_claim.id::TEXT,
                    selected_claim.replacement_wording
                );
            END IF;
        END IF;
    END LOOP;
    compliance_value := CASE
        WHEN deterministic_block OR persona_block OR blocking_count > 0
            THEN 'blocked'
        WHEN unsupported_count > 0 THEN 'rewrite_required'
        ELSE 'passed'
    END;
    compliance_payload := jsonb_build_object(
        'schema_version', 1,
        'deterministic_rules_passed', NOT deterministic_block,
        'persona_rules_passed', NOT persona_block,
        'claims_checked', cardinality(claim_ids_value),
        'unsupported_claims', unsupported_count,
        'replacement_wording', replacements,
        'policy_version_id', policy_value,
        'evaluated_at', NOW()
    );
    hash_value := md5(
        COALESCE(p_payload->>'script', '')
        || COALESCE(p_payload->>'copy_text', '')
        || (p_payload->'media_references')::TEXT
        || COALESCE(p_payload->>'destination_link', '')
        || claim_ids_value::TEXT
        || (p_payload->'generation_lineage')::TEXT
    );
    SELECT COALESCE(MAX(revision_number), 0) + 1 INTO next_revision
    FROM creative_revisions WHERE master_creative_id = p_master_id;
    INSERT INTO creative_revisions (
        id, workspace_id, project_id, master_creative_id, revision_number,
        script, copy_text, media_references, destination_link,
        brand_profile_id, persona_profile_id, policy_version_id,
        compliance_status, compliance_result, generation_lineage,
        generation_cost_minor, cost_currency, content_hash,
        created_by_auth_user_id
    ) VALUES (
        p_revision_id, p_workspace_id, p_project_id, p_master_id,
        next_revision,
        NULLIF(btrim(COALESCE(p_payload->>'script', '')), ''),
        NULLIF(btrim(COALESCE(p_payload->>'copy_text', '')), ''),
        p_payload->'media_references',
        NULLIF(btrim(COALESCE(p_payload->>'destination_link', '')), ''),
        brand_value, persona_value, policy_value, compliance_value,
        compliance_payload, p_payload->'generation_lineage',
        COALESCE((p_payload->>'generation_cost_minor')::BIGINT, 0),
        COALESCE(NULLIF(p_payload->>'cost_currency', ''), 'USD'),
        hash_value, p_auth_user_id
    ) RETURNING * INTO inserted;
    FOREACH claim_id_value IN ARRAY claim_ids_value LOOP
        SELECT * INTO selected_claim FROM claims
        WHERE id = claim_id_value AND workspace_id = p_workspace_id;
        evidence_ids_value := ARRAY(
            SELECT evidence.id
            FROM claim_evidence evidence
            WHERE evidence.workspace_id = p_workspace_id
              AND evidence.project_id = p_project_id
              AND evidence.claim_id = selected_claim.id
              AND evidence.status = 'accepted'
              AND (evidence.valid_from IS NULL OR evidence.valid_from <= NOW())
              AND (evidence.expires_at IS NULL OR evidence.expires_at > NOW())
            ORDER BY evidence.created_at, evidence.id
        );
        INSERT INTO creative_revision_claims (
            workspace_id, project_id, revision_id, claim_id,
            evidence_status, evidence_ids
        ) VALUES (
            p_workspace_id, p_project_id, p_revision_id, selected_claim.id,
            CASE
                WHEN cardinality(evidence_ids_value) > 0 THEN 'supported'
                WHEN EXISTS (
                    SELECT 1 FROM claim_evidence evidence
                    WHERE evidence.workspace_id = p_workspace_id
                      AND evidence.claim_id = selected_claim.id
                ) THEN 'expired'
                ELSE 'unsupported'
            END,
            evidence_ids_value
        );
    END LOOP;
    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        p_workspace_id, p_project_id, 'content.revision_created', 'user',
        p_auth_user_id::TEXT, 'Immutable creative revision created',
        jsonb_build_object(
            'master_creative_id', p_master_id,
            'revision_id', p_revision_id,
            'revision_number', next_revision,
            'compliance_status', compliance_value,
            'content_hash', hash_value
        )
    );
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION create_platform_variant_v5(
    p_variant_id UUID,
    p_revision_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF platform_variants
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_revision creative_revisions%ROWTYPE;
    selected_master master_creatives%ROWTYPE;
    selected_blueprint content_blueprints%ROWTYPE;
    existing platform_variants%ROWTYPE;
    inserted platform_variants%ROWTYPE;
    platform_value TEXT;
    disclosure_value TEXT;
    required_value TEXT;
    hash_value TEXT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'safe_zones', '{}'::jsonb)) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'platform_constraints', '{}'::jsonb)
       ) <> 'object' THEN
        RAISE EXCEPTION 'platform variant payload is invalid';
    END IF;
    SELECT * INTO selected_revision FROM creative_revisions
    WHERE id = p_revision_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id;
    IF NOT FOUND THEN RAISE EXCEPTION 'creative revision not found'; END IF;
    IF selected_revision.compliance_status <> 'passed' THEN
        RAISE EXCEPTION 'only compliant revisions can create platform variants';
    END IF;
    SELECT * INTO selected_master FROM master_creatives
    WHERE id = selected_revision.master_creative_id
      AND workspace_id = p_workspace_id;
    SELECT * INTO selected_blueprint FROM content_blueprints
    WHERE id = selected_master.blueprint_id
      AND workspace_id = p_workspace_id;
    platform_value := lower(btrim(COALESCE(p_payload->>'platform', '')));
    IF NOT (platform_value = ANY(selected_blueprint.target_platforms)) THEN
        RAISE EXCEPTION 'platform is outside content blueprint';
    END IF;
    disclosure_value := COALESCE(p_payload->>'disclosure', '');
    FOR required_value IN
        SELECT claim.required_disclosure
        FROM creative_revision_claims revision_claim
        JOIN claims claim
          ON claim.id = revision_claim.claim_id
         AND claim.workspace_id = revision_claim.workspace_id
        WHERE revision_claim.revision_id = p_revision_id
          AND claim.required_disclosure IS NOT NULL
        UNION
        SELECT unnest(persona.required_disclosures)
        FROM persona_profiles persona
        WHERE persona.id = selected_revision.persona_profile_id
          AND persona.workspace_id = p_workspace_id
    LOOP
        IF position(lower(required_value) IN lower(disclosure_value)) = 0 THEN
            RAISE EXCEPTION 'required disclosure is missing';
        END IF;
    END LOOP;
    SELECT * INTO existing FROM platform_variants WHERE id = p_variant_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.revision_id <> p_revision_id THEN
            RAISE EXCEPTION 'platform variant idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    hash_value := md5(
        selected_revision.content_hash
        || platform_value
        || COALESCE(p_payload::TEXT, '')
    );
    INSERT INTO platform_variants (
        id, workspace_id, project_id, master_creative_id, revision_id,
        platform, duration_seconds, aspect_ratio, safe_zones, caption,
        thumbnail_reference, cta, disclosure, platform_constraints,
        content_hash, created_by_auth_user_id
    ) VALUES (
        p_variant_id, p_workspace_id, p_project_id,
        selected_revision.master_creative_id, p_revision_id, platform_value,
        NULLIF(p_payload->>'duration_seconds', '')::INTEGER,
        NULLIF(p_payload->>'aspect_ratio', ''),
        COALESCE(p_payload->'safe_zones', '{}'::jsonb),
        NULLIF(btrim(COALESCE(p_payload->>'caption', '')), ''),
        NULLIF(btrim(COALESCE(p_payload->>'thumbnail_reference', '')), ''),
        NULLIF(btrim(COALESCE(p_payload->>'cta', '')), ''),
        NULLIF(btrim(disclosure_value), ''),
        COALESCE(p_payload->'platform_constraints', '{}'::jsonb),
        hash_value, p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION create_account_edition_v5(
    p_edition_id UUID,
    p_variant_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF account_editions
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_variant platform_variants%ROWTYPE;
    selected_master master_creatives%ROWTYPE;
    existing account_editions%ROWTYPE;
    inserted account_editions%ROWTYPE;
    changed_value TEXT[];
    payload_keys TEXT[];
    similarity_value NUMERIC;
    technical_value BOOLEAN;
    hash_value TEXT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'changed_elements', 'null')
       ) <> 'array'
       OR jsonb_typeof(
            COALESCE(p_payload->'edition_payload', 'null')
       ) <> 'object' THEN
        RAISE EXCEPTION 'account edition payload is invalid';
    END IF;
    SELECT * INTO selected_variant FROM platform_variants
    WHERE id = p_variant_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id;
    IF NOT FOUND THEN RAISE EXCEPTION 'platform variant not found'; END IF;
    SELECT * INTO selected_master FROM master_creatives
    WHERE id = selected_variant.master_creative_id
      AND workspace_id = p_workspace_id;
    SELECT * INTO existing FROM account_editions WHERE id = p_edition_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.platform_variant_id <> p_variant_id THEN
            RAISE EXCEPTION 'account edition idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    changed_value := ARRAY(
        SELECT lower(selected.value)
        FROM jsonb_array_elements_text(p_payload->'changed_elements')
            AS selected(value)
    );
    payload_keys := ARRAY(
        SELECT lower(selected.key)
        FROM jsonb_object_keys(p_payload->'edition_payload') AS selected(key)
    );
    similarity_value := (p_payload->>'similarity_score')::NUMERIC;
    technical_value := COALESCE(
        (p_payload->>'technical_only')::BOOLEAN,
        FALSE
    );
    IF technical_value THEN
        RAISE EXCEPTION 'technical-only uniqueness is prohibited';
    END IF;
    IF cardinality(changed_value) <> (
        SELECT count(DISTINCT selected.element)
        FROM unnest(changed_value) AS selected(element)
    ) THEN
        RAISE EXCEPTION 'account edition changes contain duplicates';
    END IF;
    IF NOT changed_value <@ payload_keys THEN
        RAISE EXCEPTION 'declared edition changes are missing from payload';
    END IF;
    CASE selected_master.reuse_policy
        WHEN 'EXACT_REUSE_ALLOWED' THEN
            IF cardinality(changed_value) <> 0 OR similarity_value <> 1 THEN
                RAISE EXCEPTION 'exact reuse edition must remain identical';
            END IF;
        WHEN 'PLATFORM_ADAPTATION_REQUIRED' THEN
            NULL;
        WHEN 'ACCOUNT_EDITION_REQUIRED' THEN
            IF cardinality(changed_value) = 0 OR similarity_value >= 0.999 THEN
                RAISE EXCEPTION 'account-specific edition is required';
            END IF;
        WHEN 'FULL_UNIQUE_REQUIRED' THEN
            IF cardinality(changed_value) < 2 OR similarity_value > 0.7000 THEN
                RAISE EXCEPTION 'full unique edition threshold is not met';
            END IF;
        ELSE
            RAISE EXCEPTION 'master reuse policy is invalid';
    END CASE;
    hash_value := md5(
        selected_variant.content_hash
        || COALESCE(p_payload->>'account_reference', '')
        || (p_payload->'edition_payload')::TEXT
    );
    INSERT INTO account_editions (
        id, workspace_id, project_id, master_creative_id, revision_id,
        platform_variant_id, account_reference, reuse_policy,
        changed_elements, edition_payload, similarity_score, technical_only,
        target_segment, content_hash, created_by_auth_user_id
    ) VALUES (
        p_edition_id, p_workspace_id, p_project_id,
        selected_variant.master_creative_id, selected_variant.revision_id,
        p_variant_id, btrim(p_payload->>'account_reference'),
        selected_master.reuse_policy, changed_value,
        p_payload->'edition_payload', similarity_value, technical_value,
        NULLIF(btrim(COALESCE(p_payload->>'target_segment', '')), ''),
        hash_value, p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION create_experiment_v5(
    p_experiment_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF experiments
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing experiments%ROWTYPE;
    inserted experiments%ROWTYPE;
    master_value UUID;
    blueprint_value UUID;
    primary_value TEXT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'control_payload', 'null')
       ) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'stop_conditions', 'null')
       ) <> 'object' THEN
        RAISE EXCEPTION 'experiment payload is invalid';
    END IF;
    master_value := NULLIF(p_payload->>'master_creative_id', '')::UUID;
    blueprint_value := NULLIF(p_payload->>'blueprint_id', '')::UUID;
    primary_value := lower(btrim(COALESCE(
        p_payload->>'primary_variable',
        ''
    )));
    IF NOT EXISTS (
        SELECT 1 FROM master_creatives
        WHERE id = master_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'master creative not found'; END IF;
    IF blueprint_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM content_blueprints
        WHERE id = blueprint_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'content blueprint not found'; END IF;
    IF NOT p_payload->'control_payload' ? primary_value THEN
        RAISE EXCEPTION 'experiment control lacks primary variable';
    END IF;
    SELECT * INTO existing FROM experiments WHERE id = p_experiment_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.project_id <> p_project_id THEN
            RAISE EXCEPTION 'experiment idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    INSERT INTO experiments (
        id, workspace_id, project_id, blueprint_id, master_creative_id,
        name, hypothesis, control_payload, primary_variable, kpi,
        minimum_sample, decision_window_hours, stop_conditions, budget_minor,
        currency, status, created_by_auth_user_id
    ) VALUES (
        p_experiment_id, p_workspace_id, p_project_id, blueprint_value,
        master_value, btrim(p_payload->>'name'),
        btrim(p_payload->>'hypothesis'), p_payload->'control_payload',
        primary_value, upper(p_payload->>'kpi'),
        (p_payload->>'minimum_sample')::INTEGER,
        (p_payload->>'decision_window_hours')::INTEGER,
        p_payload->'stop_conditions',
        (p_payload->>'budget_minor')::BIGINT,
        p_payload->>'currency',
        COALESCE(NULLIF(p_payload->>'status', ''), 'draft'),
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION add_experiment_variant_v5(
    p_variant_id UUID,
    p_experiment_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF experiment_variants
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_experiment experiments%ROWTYPE;
    existing experiment_variants%ROWTYPE;
    inserted experiment_variants%ROWTYPE;
    changed_value TEXT[];
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'variant_payload', 'null')
       ) <> 'object' THEN
        RAISE EXCEPTION 'experiment variant payload is invalid';
    END IF;
    SELECT * INTO selected_experiment FROM experiments
    WHERE id = p_experiment_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id;
    IF NOT FOUND THEN RAISE EXCEPTION 'experiment not found'; END IF;
    SELECT * INTO existing FROM experiment_variants WHERE id = p_variant_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.experiment_id <> p_experiment_id THEN
            RAISE EXCEPTION 'experiment variant idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    changed_value := content_json_changed_keys_v5(
        selected_experiment.control_payload,
        p_payload->'variant_payload'
    );
    IF cardinality(changed_value) <> 1
       OR changed_value[1] <> selected_experiment.primary_variable
       OR lower(COALESCE(p_payload->>'changed_variable', ''))
            <> selected_experiment.primary_variable THEN
        RAISE EXCEPTION 'experiment variant must change only its declared variable';
    END IF;
    INSERT INTO experiment_variants (
        id, workspace_id, project_id, experiment_id, label,
        variant_payload, changed_variable, changed_keys,
        created_by_auth_user_id
    ) VALUES (
        p_variant_id, p_workspace_id, p_project_id, p_experiment_id,
        btrim(p_payload->>'label'), p_payload->'variant_payload',
        selected_experiment.primary_variable, changed_value,
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION record_experiment_result_v5(
    p_result_id UUID,
    p_experiment_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF experiment_results
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_experiment experiments%ROWTYPE;
    existing experiment_results%ROWTYPE;
    inserted experiment_results%ROWTYPE;
    sample_value INTEGER;
    cost_value BIGINT;
    anomaly_value BOOLEAN;
    explicit_value BOOLEAN;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'social_metrics', 'null')
       ) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'conversion_metrics', 'null')
       ) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'result', 'null')) <> 'object' THEN
        RAISE EXCEPTION 'experiment result payload is invalid';
    END IF;
    SELECT * INTO selected_experiment FROM experiments
    WHERE id = p_experiment_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id;
    IF NOT FOUND THEN RAISE EXCEPTION 'experiment not found'; END IF;
    IF (
        SELECT count(*) FROM experiment_variants
        WHERE experiment_id = p_experiment_id
    ) < 1 THEN
        RAISE EXCEPTION 'experiment requires at least one variant';
    END IF;
    SELECT * INTO existing FROM experiment_results WHERE id = p_result_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.experiment_id <> p_experiment_id THEN
            RAISE EXCEPTION 'experiment result idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    sample_value := (p_payload->>'sample_size')::INTEGER;
    cost_value := (p_payload->>'cost_minor')::BIGINT;
    anomaly_value := COALESCE(
        (p_payload->>'critical_anomaly')::BOOLEAN,
        FALSE
    );
    explicit_value := COALESCE(
        (p_payload->>'explicit_human_decision')::BOOLEAN,
        FALSE
    );
    IF sample_value < selected_experiment.minimum_sample
       AND cost_value < selected_experiment.budget_minor
       AND NOT anomaly_value
       AND NOT explicit_value THEN
        RAISE EXCEPTION 'experiment decision threshold is not reached';
    END IF;
    INSERT INTO experiment_results (
        id, workspace_id, project_id, experiment_id, sample_size,
        social_metrics, conversion_metrics, cost_minor, critical_anomaly,
        explicit_human_decision, conclusion, decision, result,
        created_by_auth_user_id
    ) VALUES (
        p_result_id, p_workspace_id, p_project_id, p_experiment_id,
        sample_value, p_payload->'social_metrics',
        p_payload->'conversion_metrics', cost_value, anomaly_value,
        explicit_value, btrim(p_payload->>'conclusion'),
        btrim(p_payload->>'decision'), p_payload->'result',
        p_auth_user_id
    ) RETURNING * INTO inserted;
    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        p_workspace_id, p_project_id, 'content.experiment_result_recorded',
        'user', p_auth_user_id::TEXT, 'Experiment result recorded',
        jsonb_build_object(
            'experiment_id', p_experiment_id,
            'result_id', p_result_id,
            'sample_size', sample_value,
            'cost_minor', cost_value,
            'threshold_reason', CASE
                WHEN sample_value >= selected_experiment.minimum_sample
                    THEN 'minimum_sample'
                WHEN cost_value >= selected_experiment.budget_minor
                    THEN 'financial_threshold'
                WHEN anomaly_value THEN 'critical_anomaly'
                ELSE 'explicit_human_decision'
            END
        )
    );
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION record_content_cost_v5(
    p_event_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF content_cost_events
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing content_cost_events%ROWTYPE;
    source_event content_cost_events%ROWTYPE;
    inserted content_cost_events%ROWTYPE;
    entity_type_value TEXT;
    entity_id_value UUID;
    event_kind_value TEXT;
    amount_value BIGINT;
    source_value UUID;
    allocated_value BIGINT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'metadata', '{}'::jsonb)) <> 'object' THEN
        RAISE EXCEPTION 'content cost payload is invalid';
    END IF;
    entity_type_value := lower(COALESCE(p_payload->>'entity_type', ''));
    entity_id_value := NULLIF(p_payload->>'entity_id', '')::UUID;
    event_kind_value := lower(COALESCE(p_payload->>'event_kind', ''));
    amount_value := (p_payload->>'amount_minor')::BIGINT;
    source_value := NULLIF(p_payload->>'source_event_id', '')::UUID;
    PERFORM assert_content_entity_v5(
        p_workspace_id,
        p_project_id,
        entity_type_value,
        entity_id_value
    );
    SELECT * INTO existing FROM content_cost_events WHERE id = p_event_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.entity_id <> entity_id_value THEN
            RAISE EXCEPTION 'content cost idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    IF event_kind_value = 'allocated' THEN
        SELECT * INTO source_event FROM content_cost_events
        WHERE id = source_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND event_kind IN ('incurred', 'adjustment')
        FOR UPDATE;
        IF NOT FOUND THEN RAISE EXCEPTION 'content cost source event not found'; END IF;
        IF source_event.currency <> p_payload->>'currency' THEN
            RAISE EXCEPTION 'content cost allocation currency mismatch';
        END IF;
        SELECT COALESCE(SUM(amount_minor), 0) INTO allocated_value
        FROM content_cost_events
        WHERE source_event_id = source_value
          AND workspace_id = p_workspace_id;
        IF allocated_value + amount_value > source_event.amount_minor THEN
            RAISE EXCEPTION 'content cost allocation exceeds source event';
        END IF;
    ELSIF source_value IS NOT NULL THEN
        RAISE EXCEPTION 'only allocated costs can reference source event';
    END IF;
    INSERT INTO content_cost_events (
        id, workspace_id, project_id, entity_type, entity_id, event_kind,
        component, provider, model, quantity, unit, amount_minor, currency,
        source_event_id, idempotency_key, metadata, created_by_type,
        created_by_id
    ) VALUES (
        p_event_id, p_workspace_id, p_project_id, entity_type_value,
        entity_id_value, event_kind_value,
        lower(COALESCE(p_payload->>'component', '')),
        NULLIF(btrim(COALESCE(p_payload->>'provider', '')), ''),
        NULLIF(btrim(COALESCE(p_payload->>'model', '')), ''),
        COALESCE((p_payload->>'quantity')::NUMERIC, 1),
        COALESCE(NULLIF(p_payload->>'unit', ''), 'operation'),
        amount_value, p_payload->>'currency', source_value,
        p_payload->>'idempotency_key',
        COALESCE(p_payload->'metadata', '{}'::jsonb), 'user',
        p_auth_user_id::TEXT
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION get_content_lineage_v5(
    p_workspace_id UUID,
    p_project_id UUID,
    p_master_id UUID,
    p_auth_user_id UUID
) RETURNS TABLE (lineage JSONB)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE selected_master master_creatives%ROWTYPE;
BEGIN
    PERFORM assert_workspace_read_access_v4(p_workspace_id, p_auth_user_id);
    SELECT * INTO selected_master FROM master_creatives
    WHERE id = p_master_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id;
    IF NOT FOUND THEN RAISE EXCEPTION 'master creative not found'; END IF;
    RETURN QUERY
    SELECT jsonb_build_object(
        'master', to_jsonb(selected_master),
        'blueprint', (
            SELECT to_jsonb(blueprint)
            FROM content_blueprints blueprint
            WHERE blueprint.id = selected_master.blueprint_id
              AND blueprint.workspace_id = p_workspace_id
        ),
        'revisions', COALESCE((
            SELECT jsonb_agg(to_jsonb(revision) ORDER BY revision.revision_number)
            FROM creative_revisions revision
            WHERE revision.master_creative_id = p_master_id
              AND revision.workspace_id = p_workspace_id
        ), '[]'::jsonb),
        'platform_variants', COALESCE((
            SELECT jsonb_agg(to_jsonb(variant) ORDER BY variant.created_at, variant.id)
            FROM platform_variants variant
            WHERE variant.master_creative_id = p_master_id
              AND variant.workspace_id = p_workspace_id
        ), '[]'::jsonb),
        'account_editions', COALESCE((
            SELECT jsonb_agg(to_jsonb(edition) ORDER BY edition.created_at, edition.id)
            FROM account_editions edition
            WHERE edition.master_creative_id = p_master_id
              AND edition.workspace_id = p_workspace_id
        ), '[]'::jsonb),
        'cost_events', COALESCE((
            SELECT jsonb_agg(to_jsonb(cost) ORDER BY cost.created_at, cost.id)
            FROM content_cost_events cost
            WHERE cost.workspace_id = p_workspace_id
              AND (
                  (cost.entity_type = 'master' AND cost.entity_id = p_master_id)
                  OR (
                      cost.entity_type = 'revision'
                      AND EXISTS (
                          SELECT 1 FROM creative_revisions revision
                          WHERE revision.id = cost.entity_id
                            AND revision.master_creative_id = p_master_id
                      )
                  )
                  OR (
                      cost.entity_type = 'platform_variant'
                      AND EXISTS (
                          SELECT 1 FROM platform_variants variant
                          WHERE variant.id = cost.entity_id
                            AND variant.master_creative_id = p_master_id
                      )
                  )
                  OR (
                      cost.entity_type = 'account_edition'
                      AND EXISTS (
                          SELECT 1 FROM account_editions edition
                          WHERE edition.id = cost.entity_id
                            AND edition.master_creative_id = p_master_id
                      )
                  )
              )
        ), '[]'::jsonb)
    );
END
$function$;

DO $rls$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'brand_profiles', 'persona_profiles', 'claims', 'claim_evidence',
        'content_blueprints', 'content_blueprint_claims', 'master_creatives',
        'creative_revisions', 'creative_revision_claims', 'platform_variants',
        'account_editions', 'experiments', 'experiment_variants',
        'experiment_results', 'content_cost_events'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
        EXECUTE format(
            'DROP POLICY IF EXISTS %I ON %I',
            table_name || '_member_read_v5',
            table_name
        );
        EXECUTE format(
            'CREATE POLICY %I ON %I FOR SELECT TO authenticated '
            'USING (is_active_workspace_member(workspace_id))',
            table_name || '_member_read_v5',
            table_name
        );
    END LOOP;
END
$rls$;

REVOKE ALL ON TABLE brand_profiles, persona_profiles, claims, claim_evidence,
    content_blueprints, content_blueprint_claims, master_creatives,
    creative_revisions, creative_revision_claims, platform_variants,
    account_editions, experiments, experiment_variants, experiment_results,
    content_cost_events FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION prevent_content_history_mutation_v5() FROM PUBLIC;
REVOKE ALL ON FUNCTION content_json_changed_keys_v5(JSONB, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION assert_content_entity_v5(UUID, UUID, TEXT, UUID) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_brand_profile_v5(UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_persona_profile_v5(UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_claim_v5(UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION add_claim_evidence_v5(UUID, UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_content_blueprint_v5(UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_master_creative_v5(UUID, UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION append_creative_revision_v5(UUID, UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_platform_variant_v5(UUID, UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_account_edition_v5(UUID, UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_experiment_v5(UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION add_experiment_variant_v5(UUID, UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_experiment_result_v5(UUID, UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_content_cost_v5(UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION get_content_lineage_v5(UUID, UUID, UUID, UUID) FROM PUBLIC;

DO $grants$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT SELECT ON brand_profiles, persona_profiles, claims,
            claim_evidence, content_blueprints, content_blueprint_claims,
            master_creatives, creative_revisions, creative_revision_claims,
            platform_variants, account_editions, experiments,
            experiment_variants, experiment_results, content_cost_events
            TO authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION content_json_changed_keys_v5(JSONB, JSONB)
            TO service_role;
        GRANT EXECUTE ON FUNCTION assert_content_entity_v5(UUID, UUID, TEXT, UUID)
            TO service_role;
        GRANT EXECUTE ON FUNCTION create_brand_profile_v5(UUID, UUID, UUID, UUID, JSONB)
            TO service_role;
        GRANT EXECUTE ON FUNCTION create_persona_profile_v5(UUID, UUID, UUID, UUID, JSONB)
            TO service_role;
        GRANT EXECUTE ON FUNCTION create_claim_v5(UUID, UUID, UUID, UUID, JSONB)
            TO service_role;
        GRANT EXECUTE ON FUNCTION add_claim_evidence_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_content_blueprint_v5(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_master_creative_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION append_creative_revision_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_platform_variant_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_account_edition_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_experiment_v5(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION add_experiment_variant_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_experiment_result_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_content_cost_v5(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION get_content_lineage_v5(UUID, UUID, UUID, UUID)
            TO service_role;
        GRANT ALL ON brand_profiles, persona_profiles, claims, claim_evidence,
            content_blueprints, content_blueprint_claims, master_creatives,
            creative_revisions, creative_revision_claims, platform_variants,
            account_editions, experiments, experiment_variants,
            experiment_results, content_cost_events TO service_role;
        GRANT EXECUTE ON FUNCTION create_brand_profile_v5(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_persona_profile_v5(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_claim_v5(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION add_claim_evidence_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_content_blueprint_v5(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_master_creative_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION append_creative_revision_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_platform_variant_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_account_edition_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_experiment_v5(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION add_experiment_variant_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_experiment_result_v5(
            UUID, UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_content_cost_v5(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION get_content_lineage_v5(
            UUID, UUID, UUID, UUID
        ) TO service_role;
    END IF;
END
$grants$;

COMMIT;
