-- Additive Phase 7: UBT Attribution Core, direct leads and economics.
-- Legacy revenue_events, utils/attribution.py and Keitaro remain untouched.
-- Requires migrations 16-21 and is applied while ATTRIBUTION_V7=false.
BEGIN;

CREATE TABLE IF NOT EXISTS tracking_domains (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    group_key VARCHAR(80) NOT NULL,
    hostname VARCHAR(253) NOT NULL,
    risk_class VARCHAR(30) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'paused',
    tls_verified BOOLEAN NOT NULL DEFAULT FALSE,
    version INTEGER NOT NULL DEFAULT 1,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (hostname),
    UNIQUE (workspace_id, group_key, hostname),
    CHECK (group_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (
        hostname = lower(hostname)
        AND hostname ~
            '^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
            '(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$'
    ),
    CHECK (risk_class IN (
        'white_general', 'experimental', 'high_risk', 'custom_tenant'
    )),
    CHECK (status IN ('active', 'paused', 'retired')),
    CHECK (version > 0)
);

CREATE TABLE IF NOT EXISTS tracking_links (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    domain_id UUID NOT NULL,
    market_id UUID,
    campaign_id UUID,
    source_id UUID,
    offer_id UUID,
    revision_id UUID,
    platform_variant_id UUID,
    account_edition_id UUID,
    publication_job_id UUID,
    slug VARCHAR(120) NOT NULL,
    destination_url TEXT NOT NULL,
    risk_class VARCHAR(30) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'paused',
    attribution_window_days INTEGER NOT NULL DEFAULT 30,
    allowed_subids TEXT[] NOT NULL DEFAULT '{}'::TEXT[],
    max_clicks_per_minute INTEGER NOT NULL DEFAULT 120,
    expires_at TIMESTAMPTZ,
    version INTEGER NOT NULL DEFAULT 1,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (domain_id, slug),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (domain_id, workspace_id)
        REFERENCES tracking_domains(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (market_id, workspace_id)
        REFERENCES markets(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (campaign_id)
        REFERENCES campaigns(id) ON DELETE RESTRICT,
    FOREIGN KEY (source_id, workspace_id)
        REFERENCES sources(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (offer_id, workspace_id)
        REFERENCES offers(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (revision_id, workspace_id)
        REFERENCES creative_revisions(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (platform_variant_id, workspace_id)
        REFERENCES platform_variants(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (account_edition_id, workspace_id)
        REFERENCES account_editions(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (publication_job_id, workspace_id)
        REFERENCES publication_jobs(id, workspace_id) ON DELETE RESTRICT,
    CHECK (slug ~ '^[a-z0-9][a-z0-9_-]{2,119}$'),
    CHECK (
        char_length(destination_url) BETWEEN 9 AND 2000
        AND destination_url ~ '^https://[^[:space:]]+$'
        AND destination_url !~ '^https://[^/@]+:[^/@]+@'
    ),
    CHECK (risk_class IN (
        'white_general', 'experimental', 'high_risk', 'custom_tenant'
    )),
    CHECK (status IN ('active', 'paused', 'expired', 'archived')),
    CHECK (attribution_window_days BETWEEN 1 AND 365),
    CHECK (
        cardinality(allowed_subids) <= 10
        AND array_position(allowed_subids, NULL) IS NULL
        AND allowed_subids <@ ARRAY[
            'subid', 'subid1', 'subid2', 'subid3', 'subid4', 'subid5',
            'keyword', 'promo_code'
        ]::TEXT[]
    ),
    CHECK (max_clicks_per_minute BETWEEN 1 AND 10000),
    CHECK (expires_at IS NULL OR expires_at > created_at),
    CHECK (version > 0)
);

CREATE TABLE IF NOT EXISTS tracking_rate_buckets (
    tracking_link_id UUID NOT NULL,
    workspace_id UUID NOT NULL,
    fingerprint_hash CHAR(64) NOT NULL,
    bucket_started_at TIMESTAMPTZ NOT NULL,
    request_count INTEGER NOT NULL DEFAULT 1,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tracking_link_id, fingerprint_hash, bucket_started_at),
    FOREIGN KEY (tracking_link_id, workspace_id)
        REFERENCES tracking_links(id, workspace_id) ON DELETE CASCADE,
    CHECK (fingerprint_hash ~ '^[0-9a-f]{64}$'),
    CHECK (request_count > 0)
);

CREATE TABLE IF NOT EXISTS click_events (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    campaign_id UUID,
    tracking_link_id UUID NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    qualified BOOLEAN NOT NULL,
    disqualification_reason VARCHAR(80),
    is_test BOOLEAN NOT NULL DEFAULT FALSE,
    is_bot BOOLEAN NOT NULL DEFAULT FALSE,
    is_internal BOOLEAN NOT NULL DEFAULT FALSE,
    fingerprint_hash CHAR(64) NOT NULL,
    attribution_key_hash CHAR(64),
    dedupe_key CHAR(64) NOT NULL,
    source_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    platform_context JSONB NOT NULL DEFAULT '{}'::jsonb,
    technical_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, dedupe_key),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (campaign_id)
        REFERENCES campaigns(id) ON DELETE RESTRICT,
    FOREIGN KEY (tracking_link_id, workspace_id)
        REFERENCES tracking_links(id, workspace_id) ON DELETE RESTRICT,
    CHECK (
        (qualified AND disqualification_reason IS NULL
            AND NOT is_test AND NOT is_bot AND NOT is_internal)
        OR (
            NOT qualified
            AND disqualification_reason IN (
                'test', 'bot', 'internal', 'duplicate', 'abuse'
            )
        )
    ),
    CHECK (fingerprint_hash ~ '^[0-9a-f]{64}$'),
    CHECK (
        attribution_key_hash IS NULL
        OR attribution_key_hash ~ '^[0-9a-f]{64}$'
    ),
    CHECK (dedupe_key ~ '^[0-9a-f]{64}$'),
    CHECK (jsonb_typeof(source_metadata) = 'object'),
    CHECK (jsonb_typeof(platform_context) = 'object'),
    CHECK (jsonb_typeof(technical_metadata) = 'object')
);

CREATE TABLE IF NOT EXISTS conversion_event_definitions (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    campaign_id UUID,
    event_key VARCHAR(100) NOT NULL,
    display_name VARCHAR(200) NOT NULL,
    validation_schema JSONB NOT NULL,
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    is_monetary BOOLEAN NOT NULL DEFAULT FALSE,
    default_currency VARCHAR(12),
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    version INTEGER NOT NULL DEFAULT 1,
    supersedes_id UUID,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (campaign_id)
        REFERENCES campaigns(id) ON DELETE RESTRICT,
    FOREIGN KEY (supersedes_id, workspace_id)
        REFERENCES conversion_event_definitions(id, workspace_id)
        ON DELETE RESTRICT,
    CHECK (event_key ~ '^[A-Z][A-Z0-9_]{1,99}$'),
    CHECK (char_length(btrim(display_name)) BETWEEN 1 AND 200),
    CHECK (jsonb_typeof(validation_schema) = 'object'),
    CHECK (
        (is_monetary AND default_currency ~ '^[A-Z0-9]{3,12}$')
        OR (NOT is_monetary AND default_currency IS NULL)
    ),
    CHECK (status IN ('active', 'retired')),
    CHECK (version > 0),
    CHECK (
        (version = 1 AND supersedes_id IS NULL)
        OR (version > 1 AND supersedes_id IS NOT NULL)
    ),
    CHECK (supersedes_id IS NULL OR supersedes_id <> id)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_conversion_definition_version
    ON conversion_event_definitions (
        project_id,
        COALESCE(campaign_id, '00000000-0000-0000-0000-000000000000'::UUID),
        event_key,
        version
    );
CREATE UNIQUE INDEX IF NOT EXISTS uq_conversion_definition_active
    ON conversion_event_definitions (
        project_id,
        COALESCE(campaign_id, '00000000-0000-0000-0000-000000000000'::UUID),
        event_key
    )
    WHERE status = 'active';

CREATE TABLE IF NOT EXISTS conversion_events (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    campaign_id UUID,
    definition_id UUID NOT NULL,
    root_event_id UUID,
    supersedes_id UUID,
    external_event_id VARCHAR(300) NOT NULL,
    source_key VARCHAR(80) NOT NULL,
    click_id UUID,
    attribution_key_hash CHAR(64),
    event_key VARCHAR(100) NOT NULL,
    status VARCHAR(20) NOT NULL,
    value_amount NUMERIC(20,6),
    currency VARCHAR(12),
    occurred_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ingestion_method VARCHAR(30) NOT NULL,
    idempotency_key VARCHAR(200) NOT NULL,
    raw_payload_reference VARCHAR(500),
    event_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    source_reported_attribution JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by_type VARCHAR(20) NOT NULL,
    created_by_id VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, source_key, idempotency_key),
    UNIQUE (workspace_id, source_key, external_event_id, status),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (campaign_id)
        REFERENCES campaigns(id) ON DELETE RESTRICT,
    FOREIGN KEY (definition_id, workspace_id)
        REFERENCES conversion_event_definitions(id, workspace_id)
        ON DELETE RESTRICT,
    FOREIGN KEY (root_event_id, workspace_id)
        REFERENCES conversion_events(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (supersedes_id, workspace_id)
        REFERENCES conversion_events(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (click_id, workspace_id)
        REFERENCES click_events(id, workspace_id) ON DELETE RESTRICT,
    CHECK (source_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (char_length(btrim(external_event_id)) BETWEEN 1 AND 300),
    CHECK (
        attribution_key_hash IS NULL
        OR attribution_key_hash ~ '^[0-9a-f]{64}$'
    ),
    CHECK (event_key ~ '^[A-Z][A-Z0-9_]{1,99}$'),
    CHECK (status IN (
        'pending', 'qualified', 'approved', 'paid',
        'rejected', 'cancelled', 'reversed'
    )),
    CHECK (
        (value_amount IS NULL AND currency IS NULL)
        OR (
            value_amount >= 0
            AND currency ~ '^[A-Z0-9]{3,12}$'
        )
    ),
    CHECK (occurred_at <= received_at + INTERVAL '5 minutes'),
    CHECK (ingestion_method IN (
        'signed_postback', 'webhook', 'api_poll', 'csv_import', 'manual'
    )),
    CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    ),
    CHECK (
        raw_payload_reference IS NULL
        OR (
            char_length(raw_payload_reference) BETWEEN 8 AND 500
            AND raw_payload_reference ~
                '^(vault|s3|supabase-storage|archive)://[A-Za-z0-9._:/-]+$'
        )
    ),
    CHECK (jsonb_typeof(event_data) = 'object'),
    CHECK (jsonb_typeof(source_reported_attribution) = 'object'),
    CHECK (created_by_type IN ('user', 'adapter', 'system')),
    CHECK (char_length(btrim(created_by_id)) BETWEEN 1 AND 200),
    CHECK (
        (supersedes_id IS NULL AND root_event_id IS NULL)
        OR (
            supersedes_id IS NOT NULL
            AND root_event_id IS NOT NULL
            AND supersedes_id <> id
            AND root_event_id <> id
        )
    )
);

CREATE TABLE IF NOT EXISTS attribution_results (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    campaign_id UUID,
    conversion_event_id UUID NOT NULL,
    click_id UUID,
    tracking_link_id UUID,
    model VARCHAR(40) NOT NULL,
    attribution_status VARCHAR(30) NOT NULL,
    window_days INTEGER NOT NULL,
    source_reported_attribution JSONB NOT NULL DEFAULT '{}'::jsonb,
    explanation JSONB NOT NULL,
    computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (conversion_event_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (campaign_id)
        REFERENCES campaigns(id) ON DELETE RESTRICT,
    FOREIGN KEY (conversion_event_id, workspace_id)
        REFERENCES conversion_events(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (click_id, workspace_id)
        REFERENCES click_events(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (tracking_link_id, workspace_id)
        REFERENCES tracking_links(id, workspace_id) ON DELETE RESTRICT,
    CHECK (model = 'LAST_QUALIFIED_CLICK'),
    CHECK (attribution_status IN (
        'attributed', 'attribution_unknown', 'source_conflict'
    )),
    CHECK (window_days BETWEEN 1 AND 365),
    CHECK (jsonb_typeof(source_reported_attribution) = 'object'),
    CHECK (jsonb_typeof(explanation) = 'object')
);

CREATE TABLE IF NOT EXISTS payout_events (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    campaign_id UUID,
    conversion_event_id UUID NOT NULL,
    supersedes_id UUID,
    event_kind VARCHAR(20) NOT NULL,
    direction VARCHAR(10) NOT NULL,
    amount NUMERIC(20,6) NOT NULL,
    currency VARCHAR(12) NOT NULL,
    status VARCHAR(20) NOT NULL,
    idempotency_key VARCHAR(200) NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, idempotency_key),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (campaign_id)
        REFERENCES campaigns(id) ON DELETE RESTRICT,
    FOREIGN KEY (conversion_event_id, workspace_id)
        REFERENCES conversion_events(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (supersedes_id, workspace_id)
        REFERENCES payout_events(id, workspace_id) ON DELETE RESTRICT,
    CHECK (event_kind IN ('accrual', 'payment', 'reversal', 'adjustment')),
    CHECK (direction IN ('credit', 'debit')),
    CHECK (amount >= 0),
    CHECK (currency ~ '^[A-Z0-9]{3,12}$'),
    CHECK (status IN ('pending', 'confirmed', 'reversed')),
    CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    ),
    CHECK (supersedes_id IS NULL OR supersedes_id <> id)
);

CREATE TABLE IF NOT EXISTS lead_events (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    campaign_id UUID,
    definition_id UUID,
    root_event_id UUID,
    supersedes_id UUID,
    click_id UUID,
    external_event_id VARCHAR(300) NOT NULL,
    adapter_type VARCHAR(40) NOT NULL,
    event_type VARCHAR(100) NOT NULL,
    status VARCHAR(40) NOT NULL,
    contact_reference_hash CHAR(64),
    keyword_hash CHAR(64),
    attribution_status VARCHAR(30) NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    idempotency_key VARCHAR(200) NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by_type VARCHAR(20) NOT NULL,
    created_by_id VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, adapter_type, idempotency_key),
    UNIQUE (workspace_id, adapter_type, external_event_id, status),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (campaign_id)
        REFERENCES campaigns(id) ON DELETE RESTRICT,
    FOREIGN KEY (definition_id, workspace_id)
        REFERENCES conversion_event_definitions(id, workspace_id)
        ON DELETE RESTRICT,
    FOREIGN KEY (root_event_id, workspace_id)
        REFERENCES lead_events(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (supersedes_id, workspace_id)
        REFERENCES lead_events(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (click_id, workspace_id)
        REFERENCES click_events(id, workspace_id) ON DELETE RESTRICT,
    CHECK (adapter_type IN (
        'telegram', 'form', 'webhook', 'tracked_landing', 'manual'
    )),
    CHECK (event_type ~ '^[A-Z][A-Z0-9_]{1,99}$'),
    CHECK (status ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (
        contact_reference_hash IS NULL
        OR contact_reference_hash ~ '^[0-9a-f]{64}$'
    ),
    CHECK (keyword_hash IS NULL OR keyword_hash ~ '^[0-9a-f]{64}$'),
    CHECK (attribution_status IN ('attributed', 'attribution_unknown')),
    CHECK (occurred_at <= received_at + INTERVAL '5 minutes'),
    CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    ),
    CHECK (jsonb_typeof(metadata) = 'object'),
    CHECK (created_by_type IN ('user', 'adapter', 'system')),
    CHECK (char_length(btrim(created_by_id)) BETWEEN 1 AND 200),
    CHECK (
        (supersedes_id IS NULL AND root_event_id IS NULL)
        OR (
            supersedes_id IS NOT NULL
            AND root_event_id IS NOT NULL
            AND supersedes_id <> id
            AND root_event_id <> id
        )
    )
);

CREATE TABLE IF NOT EXISTS provider_catalog (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    provider_key VARCHAR(80) NOT NULL,
    category VARCHAR(40) NOT NULL,
    display_name VARCHAR(160) NOT NULL,
    price_per_unit NUMERIC(20,8) NOT NULL,
    currency VARCHAR(12) NOT NULL,
    unit VARCHAR(40) NOT NULL,
    quality_score NUMERIC(6,3) NOT NULL,
    latency_ms INTEGER NOT NULL,
    success_rate NUMERIC(7,6) NOT NULL,
    supported_formats TEXT[] NOT NULL,
    limits JSONB NOT NULL DEFAULT '{}'::jsonb,
    health VARCHAR(20) NOT NULL,
    maturity VARCHAR(20) NOT NULL DEFAULT 'EXPERIMENTAL',
    approval_threshold_amount NUMERIC(20,6),
    last_benchmark_at TIMESTAMPTZ,
    version INTEGER NOT NULL DEFAULT 1,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, provider_key),
    CHECK (provider_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (category IN (
        'llm', 'image', 'video', 'stock_media', 'tts',
        'transcription', 'scheduler', 'tracking', 'external_tool'
    )),
    CHECK (char_length(btrim(display_name)) BETWEEN 1 AND 160),
    CHECK (price_per_unit >= 0),
    CHECK (currency ~ '^[A-Z0-9]{3,12}$'),
    CHECK (unit ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (quality_score BETWEEN 0 AND 100),
    CHECK (latency_ms >= 0),
    CHECK (success_rate BETWEEN 0 AND 1),
    CHECK (
        cardinality(supported_formats) BETWEEN 1 AND 100
        AND array_position(supported_formats, NULL) IS NULL
    ),
    CHECK (jsonb_typeof(limits) = 'object'),
    CHECK (health IN ('healthy', 'degraded', 'unavailable', 'disabled')),
    CHECK (maturity IN (
        'EXPERIMENTAL', 'CANARY', 'STABLE', 'DEGRADED', 'DISABLED'
    )),
    CHECK (
        approval_threshold_amount IS NULL
        OR approval_threshold_amount >= 0
    ),
    CHECK (version > 0)
);

CREATE TABLE IF NOT EXISTS provider_benchmarks (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    provider_id UUID NOT NULL,
    benchmark_key VARCHAR(100) NOT NULL,
    sample_size INTEGER NOT NULL,
    quality_score NUMERIC(6,3) NOT NULL,
    latency_p50_ms INTEGER NOT NULL,
    latency_p95_ms INTEGER NOT NULL,
    success_rate NUMERIC(7,6) NOT NULL,
    cost_per_success NUMERIC(20,8),
    currency VARCHAR(12),
    evidence_reference VARCHAR(500),
    measured_at TIMESTAMPTZ NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by_type VARCHAR(20) NOT NULL,
    created_by_id VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (provider_id, benchmark_key, measured_at),
    FOREIGN KEY (provider_id, workspace_id)
        REFERENCES provider_catalog(id, workspace_id) ON DELETE RESTRICT,
    CHECK (benchmark_key ~ '^[a-z][a-z0-9_.-]{1,99}$'),
    CHECK (sample_size > 0),
    CHECK (quality_score BETWEEN 0 AND 100),
    CHECK (latency_p50_ms >= 0),
    CHECK (latency_p95_ms >= latency_p50_ms),
    CHECK (success_rate BETWEEN 0 AND 1),
    CHECK (
        (cost_per_success IS NULL AND currency IS NULL)
        OR (
            cost_per_success >= 0
            AND currency ~ '^[A-Z0-9]{3,12}$'
        )
    ),
    CHECK (
        evidence_reference IS NULL
        OR (
            char_length(evidence_reference) BETWEEN 8 AND 500
            AND evidence_reference ~
                '^(vault|s3|supabase-storage|archive)://[A-Za-z0-9._:/-]+$'
        )
    ),
    CHECK (jsonb_typeof(metadata) = 'object'),
    CHECK (created_by_type IN ('user', 'worker', 'system')),
    CHECK (char_length(btrim(created_by_id)) BETWEEN 1 AND 200)
);

CREATE TABLE IF NOT EXISTS exchange_rates (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    base_currency VARCHAR(12) NOT NULL,
    quote_currency VARCHAR(12) NOT NULL,
    rate NUMERIC(28,12) NOT NULL,
    source_key VARCHAR(80) NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    idempotency_key VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, idempotency_key),
    CHECK (base_currency ~ '^[A-Z0-9]{3,12}$'),
    CHECK (quote_currency ~ '^[A-Z0-9]{3,12}$'),
    CHECK (base_currency <> quote_currency),
    CHECK (rate > 0),
    CHECK (source_key ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    )
);

CREATE TABLE IF NOT EXISTS cost_events (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    campaign_id UUID,
    action_proposal_id UUID,
    job_id UUID,
    master_creative_id UUID,
    revision_id UUID,
    provider_id UUID,
    operation VARCHAR(80) NOT NULL,
    units NUMERIC(20,8) NOT NULL,
    unit VARCHAR(40) NOT NULL,
    amount NUMERIC(20,6) NOT NULL,
    currency VARCHAR(12) NOT NULL,
    exchange_rate_snapshot JSONB NOT NULL,
    base_amount NUMERIC(20,6),
    base_currency VARCHAR(12),
    status VARCHAR(20) NOT NULL,
    event_kind VARCHAR(20) NOT NULL,
    source_event_id UUID,
    allocation_method VARCHAR(40),
    idempotency_key VARCHAR(200) NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by_type VARCHAR(20) NOT NULL,
    created_by_id VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, idempotency_key),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (campaign_id)
        REFERENCES campaigns(id) ON DELETE RESTRICT,
    FOREIGN KEY (action_proposal_id, workspace_id)
        REFERENCES action_proposals(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (job_id, workspace_id)
        REFERENCES jobs(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (master_creative_id, workspace_id)
        REFERENCES master_creatives(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (revision_id, workspace_id)
        REFERENCES creative_revisions(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (provider_id, workspace_id)
        REFERENCES provider_catalog(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (source_event_id, workspace_id)
        REFERENCES cost_events(id, workspace_id) ON DELETE RESTRICT,
    CHECK (
        (project_id IS NULL AND campaign_id IS NULL
            AND action_proposal_id IS NULL AND job_id IS NULL
            AND master_creative_id IS NULL AND revision_id IS NULL)
        OR project_id IS NOT NULL
    ),
    CHECK (operation ~ '^[a-z][a-z0-9_.-]{1,79}$'),
    CHECK (units > 0),
    CHECK (unit ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (amount >= 0),
    CHECK (currency ~ '^[A-Z0-9]{3,12}$'),
    CHECK (jsonb_typeof(exchange_rate_snapshot) = 'object'),
    CHECK (
        (base_amount IS NULL AND base_currency IS NULL)
        OR (
            base_amount >= 0
            AND base_currency ~ '^[A-Z0-9]{3,12}$'
        )
    ),
    CHECK (status IN (
        'estimated', 'committed', 'incurred', 'credited', 'voided'
    )),
    CHECK (event_kind IN ('source', 'allocation', 'adjustment')),
    CHECK (
        (event_kind = 'source' AND source_event_id IS NULL)
        OR (
            event_kind IN ('allocation', 'adjustment')
            AND source_event_id IS NOT NULL
        )
    ),
    CHECK (
        (event_kind = 'allocation'
            AND allocation_method IN (
                'equal', 'usage', 'impressions', 'conversions', 'manual'
            ))
        OR (event_kind <> 'allocation' AND allocation_method IS NULL)
    ),
    CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    ),
    CHECK (jsonb_typeof(metadata) = 'object'),
    CHECK (created_by_type IN ('user', 'provider', 'system')),
    CHECK (char_length(btrim(created_by_id)) BETWEEN 1 AND 200)
);

CREATE TABLE IF NOT EXISTS project_economics_snapshots (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    period_start TIMESTAMPTZ NOT NULL,
    period_end TIMESTAMPTZ NOT NULL,
    base_currency VARCHAR(12) NOT NULL,
    revenue_amount NUMERIC(20,6) NOT NULL,
    cost_amount NUMERIC(20,6) NOT NULL,
    net_amount NUMERIC(20,6) NOT NULL,
    clicks INTEGER NOT NULL,
    conversions INTEGER NOT NULL,
    attributed_conversions INTEGER NOT NULL,
    attribution_unknown INTEGER NOT NULL,
    pending_conversions INTEGER NOT NULL,
    reversed_conversions INTEGER NOT NULL,
    coverage NUMERIC(7,6) NOT NULL,
    missing_events JSONB NOT NULL,
    confidence VARCHAR(20) NOT NULL,
    captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by_type VARCHAR(20) NOT NULL,
    created_by_id VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (project_id, period_start, period_end, base_currency),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (period_end > period_start),
    CHECK (base_currency ~ '^[A-Z0-9]{3,12}$'),
    CHECK (
        clicks >= 0 AND conversions >= 0
        AND attributed_conversions >= 0 AND attribution_unknown >= 0
        AND pending_conversions >= 0 AND reversed_conversions >= 0
    ),
    CHECK (coverage BETWEEN 0 AND 1),
    CHECK (jsonb_typeof(missing_events) = 'object'),
    CHECK (confidence IN ('low', 'medium', 'high')),
    CHECK (created_by_type IN ('worker', 'system', 'user')),
    CHECK (char_length(btrim(created_by_id)) BETWEEN 1 AND 200)
);

CREATE INDEX IF NOT EXISTS idx_tracking_links_project
    ON tracking_links (workspace_id, project_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_click_events_attribution
    ON click_events (
        workspace_id, project_id, campaign_id,
        attribution_key_hash, occurred_at DESC
    ) WHERE qualified;
CREATE INDEX IF NOT EXISTS idx_click_events_link_time
    ON click_events (tracking_link_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_conversion_events_project_time
    ON conversion_events (
        workspace_id, project_id, campaign_id, occurred_at DESC
    );
CREATE INDEX IF NOT EXISTS idx_attribution_results_project
    ON attribution_results (
        workspace_id, project_id, attribution_status, computed_at DESC
    );
CREATE INDEX IF NOT EXISTS idx_payout_events_project
    ON payout_events (workspace_id, project_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_lead_events_project
    ON lead_events (workspace_id, project_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_provider_catalog_routing
    ON provider_catalog (
        workspace_id, category, health, currency, price_per_unit
    );
CREATE INDEX IF NOT EXISTS idx_provider_benchmarks_latest
    ON provider_benchmarks (provider_id, measured_at DESC);
CREATE INDEX IF NOT EXISTS idx_exchange_rates_latest
    ON exchange_rates (
        workspace_id, base_currency, quote_currency, observed_at DESC
    );
CREATE INDEX IF NOT EXISTS idx_cost_events_project_time
    ON cost_events (
        workspace_id, project_id, campaign_id, occurred_at DESC
    );

CREATE OR REPLACE FUNCTION prevent_attribution_history_mutation_v7()
RETURNS TRIGGER
LANGUAGE plpgsql AS $function$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END
$function$;

DO $append_only$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'click_events', 'conversion_events', 'attribution_results',
        'payout_events', 'lead_events', 'provider_benchmarks',
        'exchange_rates', 'cost_events', 'project_economics_snapshots'
    ] LOOP
        IF NOT EXISTS (
            SELECT 1 FROM pg_trigger
            WHERE tgrelid = to_regclass('public.' || table_name)
              AND tgname = table_name || '_append_only_v7'
        ) THEN
            EXECUTE format(
                'CREATE TRIGGER %I BEFORE UPDATE OR DELETE ON %I '
                'FOR EACH ROW EXECUTE FUNCTION '
                'prevent_attribution_history_mutation_v7()',
                table_name || '_append_only_v7',
                table_name
            );
        END IF;
    END LOOP;
END
$append_only$;

CREATE OR REPLACE FUNCTION assert_attribution_owner_v7(
    p_workspace_id UUID,
    p_auth_user_id UUID
) RETURNS VOID
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM workspace_members member
        WHERE member.workspace_id = p_workspace_id
          AND member.auth_user_id = p_auth_user_id
          AND member.status = 'active'
          AND member.role_key IN ('owner', 'admin')
    ) THEN
        RAISE EXCEPTION 'attribution owner access denied';
    END IF;
END
$function$;

CREATE OR REPLACE FUNCTION create_tracking_domain_v7(
    p_domain_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF tracking_domains
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing tracking_domains%ROWTYPE;
    inserted tracking_domains%ROWTYPE;
BEGIN
    PERFORM assert_attribution_owner_v7(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'tracking domain payload is invalid';
    END IF;
    SELECT * INTO existing FROM tracking_domains WHERE id = p_domain_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.hostname <> lower(btrim(p_payload->>'hostname'))
           OR existing.group_key <> lower(btrim(p_payload->>'group_key')) THEN
            RAISE EXCEPTION 'tracking domain idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    INSERT INTO tracking_domains (
        id, workspace_id, group_key, hostname, risk_class, status,
        tls_verified, created_by_auth_user_id
    ) VALUES (
        p_domain_id, p_workspace_id,
        lower(btrim(p_payload->>'group_key')),
        lower(btrim(p_payload->>'hostname')),
        COALESCE(NULLIF(p_payload->>'risk_class', ''), 'white_general'),
        COALESCE(NULLIF(p_payload->>'status', ''), 'paused'),
        COALESCE((p_payload->>'tls_verified')::BOOLEAN, FALSE),
        p_auth_user_id
    ) RETURNING * INTO inserted;
    IF inserted.status = 'active' AND NOT inserted.tls_verified THEN
        RAISE EXCEPTION 'active tracking domain requires verified TLS';
    END IF;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION update_tracking_domain_v7(
    p_domain_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER,
    p_payload JSONB
) RETURNS SETOF tracking_domains
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_domain tracking_domains%ROWTYPE;
    status_value TEXT;
    tls_value BOOLEAN;
    updated tracking_domains%ROWTYPE;
BEGIN
    PERFORM assert_attribution_owner_v7(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'tracking domain update is invalid';
    END IF;
    SELECT * INTO selected_domain FROM tracking_domains
    WHERE id = p_domain_id AND workspace_id = p_workspace_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'tracking domain not found'; END IF;
    IF selected_domain.version <> p_expected_version THEN
        RAISE EXCEPTION 'tracking domain version conflict';
    END IF;
    status_value := COALESCE(
        NULLIF(p_payload->>'status', ''),
        selected_domain.status
    );
    tls_value := COALESCE(
        (p_payload->>'tls_verified')::BOOLEAN,
        selected_domain.tls_verified
    );
    IF status_value = 'active' AND NOT tls_value THEN
        RAISE EXCEPTION 'active tracking domain requires verified TLS';
    END IF;
    UPDATE tracking_domains
    SET status = status_value,
        tls_verified = tls_value,
        version = version + 1,
        updated_at = NOW()
    WHERE id = p_domain_id
    RETURNING * INTO updated;
    IF status_value <> 'active' THEN
        UPDATE tracking_links
        SET status = CASE
                WHEN status = 'active' THEN 'paused'
                ELSE status
            END,
            version = version + CASE WHEN status = 'active' THEN 1 ELSE 0 END,
            updated_at = NOW()
        WHERE domain_id = p_domain_id
          AND workspace_id = p_workspace_id
          AND status = 'active';
    END IF;
    RETURN NEXT updated;
END
$function$;

CREATE OR REPLACE FUNCTION create_tracking_link_v7(
    p_link_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF tracking_links
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing tracking_links%ROWTYPE;
    selected_domain tracking_domains%ROWTYPE;
    selected_offer offers%ROWTYPE;
    selected_publication publication_jobs%ROWTYPE;
    selected_account fleet_accounts%ROWTYPE;
    inserted tracking_links%ROWTYPE;
    domain_value UUID;
    market_value UUID;
    campaign_value UUID;
    source_value UUID;
    offer_value UUID;
    revision_value UUID;
    variant_value UUID;
    edition_value UUID;
    publication_value UUID;
    risk_value TEXT;
    status_value TEXT;
    allowed_values TEXT[];
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'allowed_subids', '[]'::jsonb)
       ) <> 'array' THEN
        RAISE EXCEPTION 'tracking link payload is invalid';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id
          AND workspace_id = p_workspace_id
          AND status IN ('draft', 'active')
    ) THEN RAISE EXCEPTION 'tracking link project is invalid'; END IF;
    SELECT * INTO existing FROM tracking_links WHERE id = p_link_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.project_id <> p_project_id
           OR existing.slug <> lower(btrim(p_payload->>'slug')) THEN
            RAISE EXCEPTION 'tracking link idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    domain_value := (p_payload->>'domain_id')::UUID;
    market_value := NULLIF(p_payload->>'market_id', '')::UUID;
    campaign_value := NULLIF(p_payload->>'campaign_id', '')::UUID;
    source_value := NULLIF(p_payload->>'source_id', '')::UUID;
    offer_value := NULLIF(p_payload->>'offer_id', '')::UUID;
    revision_value := NULLIF(p_payload->>'revision_id', '')::UUID;
    variant_value := NULLIF(p_payload->>'platform_variant_id', '')::UUID;
    edition_value := NULLIF(p_payload->>'account_edition_id', '')::UUID;
    publication_value := NULLIF(
        p_payload->>'publication_job_id',
        ''
    )::UUID;
    risk_value := COALESCE(
        NULLIF(p_payload->>'risk_class', ''),
        'white_general'
    );
    status_value := COALESCE(NULLIF(p_payload->>'status', ''), 'paused');
    allowed_values := ARRAY(
        SELECT DISTINCT jsonb_array_elements_text(
            COALESCE(p_payload->'allowed_subids', '[]'::jsonb)
        )
        ORDER BY 1
    );
    SELECT * INTO selected_domain FROM tracking_domains
    WHERE id = domain_value AND workspace_id = p_workspace_id;
    IF NOT FOUND OR selected_domain.risk_class <> risk_value THEN
        RAISE EXCEPTION 'tracking domain risk class mismatch';
    END IF;
    IF status_value = 'active'
       AND (
            selected_domain.status <> 'active'
            OR NOT selected_domain.tls_verified
       ) THEN
        RAISE EXCEPTION 'tracking domain is not ready';
    END IF;
    IF market_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM markets
        WHERE id = market_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'tracking link market is invalid'; END IF;
    IF campaign_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM campaigns
        WHERE id = campaign_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'tracking link campaign is invalid'; END IF;
    IF source_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM sources
        WHERE id = source_value
          AND workspace_id = p_workspace_id
          AND (project_id IS NULL OR project_id = p_project_id)
    ) THEN RAISE EXCEPTION 'tracking link source is invalid'; END IF;
    IF offer_value IS NOT NULL THEN
        SELECT * INTO selected_offer FROM offers
        WHERE id = offer_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND status IN ('draft', 'active');
        IF NOT FOUND THEN RAISE EXCEPTION 'tracking link offer is invalid'; END IF;
        IF selected_offer.destination_url IS NOT NULL
           AND selected_offer.destination_url <> p_payload->>'destination_url' THEN
            RAISE EXCEPTION 'tracking destination does not match offer';
        END IF;
    END IF;
    IF revision_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM creative_revisions
        WHERE id = revision_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND compliance_status = 'passed'
    ) THEN RAISE EXCEPTION 'tracking link revision is invalid'; END IF;
    IF variant_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM platform_variants
        WHERE id = variant_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND (revision_value IS NULL OR revision_id = revision_value)
    ) THEN RAISE EXCEPTION 'tracking link platform variant is invalid'; END IF;
    IF edition_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM account_editions
        WHERE id = edition_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND (variant_value IS NULL OR platform_variant_id = variant_value)
    ) THEN RAISE EXCEPTION 'tracking link account edition is invalid'; END IF;
    IF publication_value IS NOT NULL THEN
        SELECT * INTO selected_publication FROM publication_jobs
        WHERE id = publication_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'tracking link publication is invalid';
        END IF;
        SELECT * INTO selected_account FROM fleet_accounts
        WHERE id = selected_publication.account_id;
        IF (
            CASE selected_account.risk_class
                WHEN 'white' THEN 'white_general'
                WHEN 'general' THEN 'white_general'
                WHEN 'experimental' THEN 'experimental'
                WHEN 'high_risk' THEN 'high_risk'
            END
        ) <> risk_value THEN
            RAISE EXCEPTION 'tracking risk does not match publication account';
        END IF;
        IF revision_value IS NOT NULL
           AND selected_publication.revision_id <> revision_value THEN
            RAISE EXCEPTION 'tracking publication lineage mismatch';
        END IF;
    END IF;
    INSERT INTO tracking_links (
        id, workspace_id, project_id, domain_id, market_id, campaign_id,
        source_id, offer_id, revision_id, platform_variant_id,
        account_edition_id, publication_job_id, slug, destination_url,
        risk_class, status, attribution_window_days, allowed_subids,
        max_clicks_per_minute, expires_at, created_by_auth_user_id
    ) VALUES (
        p_link_id, p_workspace_id, p_project_id, domain_value, market_value,
        campaign_value, source_value, offer_value, revision_value,
        variant_value, edition_value, publication_value,
        lower(btrim(p_payload->>'slug')),
        btrim(p_payload->>'destination_url'), risk_value, status_value,
        COALESCE((p_payload->>'attribution_window_days')::INTEGER, 30),
        allowed_values,
        COALESCE((p_payload->>'max_clicks_per_minute')::INTEGER, 120),
        NULLIF(p_payload->>'expires_at', '')::TIMESTAMPTZ,
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION update_tracking_link_v7(
    p_link_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER,
    p_payload JSONB
) RETURNS SETOF tracking_links
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_link tracking_links%ROWTYPE;
    selected_domain tracking_domains%ROWTYPE;
    status_value TEXT;
    updated tracking_links%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'tracking link update is invalid';
    END IF;
    SELECT * INTO selected_link FROM tracking_links
    WHERE id = p_link_id
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'tracking link not found'; END IF;
    IF selected_link.version <> p_expected_version THEN
        RAISE EXCEPTION 'tracking link version conflict';
    END IF;
    status_value := COALESCE(
        NULLIF(p_payload->>'status', ''),
        selected_link.status
    );
    SELECT * INTO selected_domain FROM tracking_domains
    WHERE id = selected_link.domain_id;
    IF status_value = 'active'
       AND (
            selected_domain.status <> 'active'
            OR NOT selected_domain.tls_verified
       ) THEN RAISE EXCEPTION 'tracking domain is not ready'; END IF;
    UPDATE tracking_links
    SET status = status_value,
        expires_at = CASE
            WHEN p_payload ? 'expires_at'
                THEN NULLIF(p_payload->>'expires_at', '')::TIMESTAMPTZ
            ELSE expires_at
        END,
        max_clicks_per_minute = COALESCE(
            (p_payload->>'max_clicks_per_minute')::INTEGER,
            selected_link.max_clicks_per_minute
        ),
        version = version + 1,
        updated_at = NOW()
    WHERE id = p_link_id
    RETURNING * INTO updated;
    RETURN NEXT updated;
END
$function$;

CREATE OR REPLACE FUNCTION create_conversion_definition_v7(
    p_definition_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF conversion_event_definitions
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing conversion_event_definitions%ROWTYPE;
    previous conversion_event_definitions%ROWTYPE;
    inserted conversion_event_definitions%ROWTYPE;
    campaign_value UUID;
    supersedes_value UUID;
    version_value INTEGER;
BEGIN
    PERFORM assert_attribution_owner_v7(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'validation_schema', 'null'::jsonb)
       ) <> 'object' THEN
        RAISE EXCEPTION 'conversion definition payload is invalid';
    END IF;
    SELECT * INTO existing FROM conversion_event_definitions
    WHERE id = p_definition_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.project_id <> p_project_id THEN
            RAISE EXCEPTION 'conversion definition idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id AND workspace_id = p_workspace_id
    ) THEN RAISE EXCEPTION 'conversion definition project is invalid'; END IF;
    campaign_value := NULLIF(p_payload->>'campaign_id', '')::UUID;
    supersedes_value := NULLIF(p_payload->>'supersedes_id', '')::UUID;
    version_value := COALESCE((p_payload->>'version')::INTEGER, 1);
    IF campaign_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM campaigns
        WHERE id = campaign_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'conversion definition campaign is invalid'; END IF;
    IF COALESCE((p_payload->>'is_primary')::BOOLEAN, FALSE)
       AND campaign_value IS NOT NULL
       AND NOT EXISTS (
            SELECT 1 FROM campaigns
            WHERE id = campaign_value
              AND primary_conversion_key = upper(p_payload->>'event_key')
       ) THEN
        RAISE EXCEPTION 'primary conversion does not match campaign';
    END IF;
    IF supersedes_value IS NOT NULL THEN
        SELECT * INTO previous FROM conversion_event_definitions
        WHERE id = supersedes_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
        FOR UPDATE;
        IF NOT FOUND
           OR previous.status <> 'active'
           OR previous.event_key <> p_payload->>'event_key'
           OR previous.campaign_id IS DISTINCT FROM campaign_value
           OR version_value <> previous.version + 1 THEN
            RAISE EXCEPTION 'conversion definition predecessor is invalid';
        END IF;
        UPDATE conversion_event_definitions
        SET status = 'retired'
        WHERE id = supersedes_value;
    END IF;
    INSERT INTO conversion_event_definitions (
        id, workspace_id, project_id, campaign_id, event_key,
        display_name, validation_schema, is_primary, is_monetary,
        default_currency, status, version, supersedes_id,
        created_by_auth_user_id
    ) VALUES (
        p_definition_id, p_workspace_id, p_project_id, campaign_value,
        upper(btrim(p_payload->>'event_key')),
        btrim(p_payload->>'display_name'),
        p_payload->'validation_schema',
        COALESCE((p_payload->>'is_primary')::BOOLEAN, FALSE),
        COALESCE((p_payload->>'is_monetary')::BOOLEAN, FALSE),
        NULLIF(upper(btrim(COALESCE(
            p_payload->>'default_currency',
            ''
        ))), ''),
        'active', version_value, supersedes_value, p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION record_tracking_click_v7(
    p_click_id UUID,
    p_hostname TEXT,
    p_slug TEXT,
    p_occurred_at TIMESTAMPTZ,
    p_fingerprint_hash TEXT,
    p_attribution_key_hash TEXT,
    p_dedupe_key TEXT,
    p_flags JSONB,
    p_source_metadata JSONB,
    p_platform_context JSONB,
    p_technical_metadata JSONB
) RETURNS TABLE (
    click_id UUID,
    destination_url TEXT,
    allowed_subids TEXT[],
    qualified BOOLEAN,
    rate_limited BOOLEAN,
    duplicate BOOLEAN
)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_link tracking_links%ROWTYPE;
    existing click_events%ROWTYPE;
    bucket_value TIMESTAMPTZ;
    request_count_value INTEGER;
    is_test_value BOOLEAN;
    is_bot_value BOOLEAN;
    is_internal_value BOOLEAN;
    qualified_value BOOLEAN;
    reason_value TEXT;
BEGIN
    IF p_occurred_at < NOW() - INTERVAL '10 minutes'
       OR p_occurred_at > NOW() + INTERVAL '1 minute'
       OR p_fingerprint_hash !~ '^[0-9a-f]{64}$'
       OR (
            p_attribution_key_hash IS NOT NULL
            AND p_attribution_key_hash !~ '^[0-9a-f]{64}$'
       )
       OR p_dedupe_key !~ '^[0-9a-f]{64}$'
       OR jsonb_typeof(p_flags) <> 'object'
       OR jsonb_typeof(p_source_metadata) <> 'object'
       OR jsonb_typeof(p_platform_context) <> 'object'
       OR jsonb_typeof(p_technical_metadata) <> 'object' THEN
        RAISE EXCEPTION 'tracking click payload is invalid';
    END IF;
    SELECT link.* INTO selected_link
    FROM tracking_links link
    JOIN tracking_domains domain
      ON domain.id = link.domain_id
     AND domain.workspace_id = link.workspace_id
    WHERE domain.hostname = lower(btrim(p_hostname))
      AND link.slug = lower(btrim(p_slug))
      AND domain.status = 'active'
      AND domain.tls_verified
      AND link.status = 'active'
      AND (link.expires_at IS NULL OR link.expires_at > p_occurred_at);
    IF NOT FOUND THEN RAISE EXCEPTION 'tracking link is unavailable'; END IF;

    SELECT * INTO existing FROM click_events click
    WHERE click.workspace_id = selected_link.workspace_id
      AND click.dedupe_key = p_dedupe_key;
    IF FOUND THEN
        RETURN QUERY SELECT
            existing.id,
            selected_link.destination_url,
            selected_link.allowed_subids,
            existing.qualified,
            FALSE,
            TRUE;
        RETURN;
    END IF;

    bucket_value := date_trunc('minute', p_occurred_at);
    INSERT INTO tracking_rate_buckets (
        tracking_link_id, workspace_id, fingerprint_hash,
        bucket_started_at, request_count
    ) VALUES (
        selected_link.id, selected_link.workspace_id,
        p_fingerprint_hash, bucket_value, 1
    )
    ON CONFLICT (
        tracking_link_id, fingerprint_hash, bucket_started_at
    ) DO UPDATE
    SET request_count = tracking_rate_buckets.request_count + 1,
        updated_at = NOW()
    RETURNING request_count INTO request_count_value;
    IF request_count_value > selected_link.max_clicks_per_minute THEN
        RETURN QUERY SELECT
            NULL::UUID,
            NULL::TEXT,
            selected_link.allowed_subids,
            FALSE,
            TRUE,
            FALSE;
        RETURN;
    END IF;

    is_test_value := COALESCE((p_flags->>'is_test')::BOOLEAN, FALSE);
    is_bot_value := COALESCE((p_flags->>'is_bot')::BOOLEAN, FALSE);
    is_internal_value := COALESCE(
        (p_flags->>'is_internal')::BOOLEAN,
        FALSE
    );
    qualified_value := NOT (
        is_test_value OR is_bot_value OR is_internal_value
    );
    reason_value := CASE
        WHEN is_test_value THEN 'test'
        WHEN is_bot_value THEN 'bot'
        WHEN is_internal_value THEN 'internal'
        ELSE NULL
    END;
    BEGIN
        INSERT INTO click_events (
            id, workspace_id, project_id, campaign_id, tracking_link_id,
            occurred_at, qualified, disqualification_reason, is_test,
            is_bot, is_internal, fingerprint_hash, attribution_key_hash,
            dedupe_key, source_metadata, platform_context,
            technical_metadata
        ) VALUES (
            p_click_id, selected_link.workspace_id, selected_link.project_id,
            selected_link.campaign_id, selected_link.id, p_occurred_at,
            qualified_value, reason_value, is_test_value, is_bot_value,
            is_internal_value, p_fingerprint_hash, p_attribution_key_hash,
            p_dedupe_key, p_source_metadata, p_platform_context,
            p_technical_metadata
        );
    EXCEPTION WHEN unique_violation THEN
        SELECT * INTO existing FROM click_events click
        WHERE click.workspace_id = selected_link.workspace_id
          AND click.dedupe_key = p_dedupe_key;
        IF NOT FOUND THEN RAISE; END IF;
        RETURN QUERY SELECT
            existing.id,
            selected_link.destination_url,
            selected_link.allowed_subids,
            existing.qualified,
            FALSE,
            TRUE;
        RETURN;
    END;
    RETURN QUERY SELECT
        p_click_id,
        selected_link.destination_url,
        selected_link.allowed_subids,
        qualified_value,
        FALSE,
        FALSE;
END
$function$;

CREATE OR REPLACE FUNCTION ingest_conversion_v7(
    p_conversion_id UUID,
    p_attribution_id UUID,
    p_payout_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_actor_type TEXT,
    p_actor_id TEXT,
    p_idempotency_key TEXT,
    p_payload JSONB
) RETURNS TABLE (
    conversion JSONB,
    attribution JSONB,
    payout JSONB
)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing conversion_events%ROWTYPE;
    selected_definition conversion_event_definitions%ROWTYPE;
    selected_previous conversion_events%ROWTYPE;
    selected_click click_events%ROWTYPE;
    selected_previous_attribution attribution_results%ROWTYPE;
    selected_previous_payout payout_events%ROWTYPE;
    inserted_conversion conversion_events%ROWTYPE;
    inserted_attribution attribution_results%ROWTYPE;
    inserted_payout payout_events%ROWTYPE;
    definition_value UUID;
    campaign_value UUID;
    click_value UUID;
    supersedes_value UUID;
    root_value UUID;
    attribution_hash_value TEXT;
    source_key_value TEXT;
    external_value TEXT;
    event_key_value TEXT;
    status_value TEXT;
    currency_value TEXT;
    amount_value NUMERIC(20,6);
    occurred_value TIMESTAMPTZ;
    source_click_value UUID;
    window_value INTEGER;
    attribution_status_value TEXT;
    selection_reason TEXT;
    required_field TEXT;
BEGIN
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'event_data', '{}'::jsonb)
       ) <> 'object'
       OR jsonb_typeof(
            COALESCE(
                p_payload->'source_reported_attribution',
                '{}'::jsonb
            )
       ) <> 'object'
       OR p_actor_type NOT IN ('user', 'adapter', 'system')
       OR char_length(btrim(p_actor_id)) NOT BETWEEN 1 AND 200
       OR char_length(p_idempotency_key) NOT BETWEEN 8 AND 200
       OR p_idempotency_key !~ '^[A-Za-z0-9._:-]+$' THEN
        RAISE EXCEPTION 'conversion ingestion payload is invalid';
    END IF;
    source_key_value := lower(btrim(p_payload->>'source_key'));
    external_value := btrim(p_payload->>'external_event_id');
    status_value := lower(btrim(p_payload->>'status'));
    SELECT * INTO existing FROM conversion_events event
    WHERE event.workspace_id = p_workspace_id
      AND event.source_key = source_key_value
      AND (
          event.idempotency_key = p_idempotency_key
          OR (
              event.external_event_id = external_value
              AND event.status = status_value
          )
      )
    ORDER BY (event.idempotency_key = p_idempotency_key) DESC
    LIMIT 1;
    IF FOUND THEN
        IF existing.project_id <> p_project_id THEN
            RAISE EXCEPTION 'conversion idempotency conflict';
        END IF;
        RETURN QUERY
        SELECT
            to_jsonb(existing),
            to_jsonb(result),
            to_jsonb(payout_row)
        FROM attribution_results result
        LEFT JOIN payout_events payout_row
          ON payout_row.conversion_event_id = existing.id
        WHERE result.conversion_event_id = existing.id;
        RETURN;
    END IF;
    IF EXISTS (
        SELECT 1 FROM conversion_events WHERE id = p_conversion_id
    ) THEN RAISE EXCEPTION 'conversion idempotency conflict'; END IF;
    definition_value := (p_payload->>'definition_id')::UUID;
    SELECT * INTO selected_definition FROM conversion_event_definitions
    WHERE id = definition_value
      AND workspace_id = p_workspace_id
      AND project_id = p_project_id
      AND status = 'active';
    IF NOT FOUND THEN RAISE EXCEPTION 'conversion definition is invalid'; END IF;
    event_key_value := upper(btrim(p_payload->>'event_key'));
    IF event_key_value <> selected_definition.event_key THEN
        RAISE EXCEPTION 'conversion event key does not match definition';
    END IF;
    campaign_value := COALESCE(
        NULLIF(p_payload->>'campaign_id', '')::UUID,
        selected_definition.campaign_id
    );
    IF campaign_value IS DISTINCT FROM selected_definition.campaign_id
       AND selected_definition.campaign_id IS NOT NULL THEN
        RAISE EXCEPTION 'conversion campaign does not match definition';
    END IF;
    IF campaign_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM campaigns
        WHERE id = campaign_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'conversion campaign is invalid'; END IF;
    IF jsonb_typeof(
        COALESCE(
            selected_definition.validation_schema->'required_fields',
            '[]'::jsonb
        )
    ) <> 'array' THEN
        RAISE EXCEPTION 'conversion definition schema is invalid';
    END IF;
    FOR required_field IN
        SELECT jsonb_array_elements_text(COALESCE(
            selected_definition.validation_schema->'required_fields',
            '[]'::jsonb
        ))
    LOOP
        IF NOT COALESCE(p_payload->'event_data', '{}'::jsonb)
            ? required_field THEN
            RAISE EXCEPTION
                'conversion required field is missing: %',
                required_field;
        END IF;
    END LOOP;
    supersedes_value := NULLIF(p_payload->>'supersedes_id', '')::UUID;
    root_value := NULL;
    IF supersedes_value IS NOT NULL THEN
        SELECT * INTO selected_previous FROM conversion_events
        WHERE id = supersedes_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND source_key = source_key_value
          AND external_event_id = external_value;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'conversion predecessor is invalid';
        END IF;
        IF NOT (
            (selected_previous.status = 'pending'
                AND status_value IN (
                    'qualified', 'approved', 'paid',
                    'rejected', 'cancelled'
                ))
            OR (selected_previous.status = 'qualified'
                AND status_value IN (
                    'approved', 'paid', 'rejected', 'cancelled'
                ))
            OR (selected_previous.status = 'approved'
                AND status_value IN ('paid', 'rejected', 'cancelled'))
            OR (selected_previous.status = 'paid'
                AND status_value = 'reversed')
        ) THEN
            RAISE EXCEPTION 'conversion status transition is invalid';
        END IF;
        root_value := COALESCE(
            selected_previous.root_event_id,
            selected_previous.id
        );
    ELSIF status_value = 'reversed' THEN
        RAISE EXCEPTION 'conversion reversal requires a paid predecessor';
    END IF;
    click_value := NULLIF(p_payload->>'click_id', '')::UUID;
    attribution_hash_value := NULLIF(
        p_payload->>'attribution_key_hash',
        ''
    );
    occurred_value := COALESCE(
        NULLIF(p_payload->>'occurred_at', '')::TIMESTAMPTZ,
        NOW()
    );
    window_value := COALESCE(
        (
            SELECT link.attribution_window_days
            FROM tracking_links link
            WHERE link.id = (
                SELECT click.tracking_link_id
                FROM click_events click
                WHERE click.id = click_value
            )
        ),
        COALESCE((p_payload->>'attribution_window_days')::INTEGER, 30)
    );
    IF window_value NOT BETWEEN 1 AND 365 THEN
        RAISE EXCEPTION 'conversion attribution window is invalid';
    END IF;
    IF supersedes_value IS NOT NULL THEN
        SELECT * INTO selected_previous_attribution
        FROM attribution_results
        WHERE conversion_event_id = selected_previous.id;
        IF selected_previous_attribution.click_id IS NOT NULL THEN
            SELECT * INTO selected_click FROM click_events
            WHERE id = selected_previous_attribution.click_id;
            selection_reason := 'preserved_from_predecessor';
        END IF;
    ELSIF click_value IS NOT NULL THEN
        SELECT * INTO selected_click FROM click_events click
        WHERE click.id = click_value
          AND click.workspace_id = p_workspace_id
          AND click.project_id = p_project_id
          AND (
              campaign_value IS NULL
              OR click.campaign_id = campaign_value
          )
          AND click.qualified
          AND click.occurred_at <= occurred_value
          AND click.occurred_at >= occurred_value
                - make_interval(days => window_value);
        selection_reason := CASE
            WHEN FOUND THEN 'explicit_qualified_click'
            ELSE 'explicit_click_not_qualified_or_outside_window'
        END;
    ELSIF attribution_hash_value IS NOT NULL THEN
        SELECT * INTO selected_click FROM click_events click
        WHERE click.workspace_id = p_workspace_id
          AND click.project_id = p_project_id
          AND (
              campaign_value IS NULL
              OR click.campaign_id = campaign_value
          )
          AND click.attribution_key_hash = attribution_hash_value
          AND click.qualified
          AND click.occurred_at <= occurred_value
          AND click.occurred_at >= occurred_value
                - make_interval(days => window_value)
        ORDER BY click.occurred_at DESC, click.id DESC
        LIMIT 1;
        selection_reason := CASE
            WHEN FOUND THEN 'last_qualified_click_by_attribution_key'
            ELSE 'no_qualified_click_in_window'
        END;
    ELSE
        selection_reason := 'no_click_or_attribution_key';
    END IF;
    source_click_value := NULL;
    IF (
        COALESCE(
            p_payload->'source_reported_attribution',
            '{}'::jsonb
        )->>'click_id'
    ) ~* (
        '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-'
        '[0-9a-f]{4}-[0-9a-f]{12}$'
    ) THEN
        source_click_value := (
            p_payload->'source_reported_attribution'->>'click_id'
        )::UUID;
    END IF;
    attribution_status_value := CASE
        WHEN selected_click.id IS NULL THEN 'attribution_unknown'
        WHEN source_click_value IS NOT NULL
             AND source_click_value <> selected_click.id THEN 'source_conflict'
        ELSE 'attributed'
    END;
    currency_value := NULLIF(upper(btrim(COALESCE(
        p_payload->>'currency',
        selected_definition.default_currency,
        ''
    ))), '');
    amount_value := NULLIF(p_payload->>'value_amount', '')::NUMERIC(20,6);
    IF selected_definition.is_monetary
       AND (amount_value IS NULL OR currency_value IS NULL) THEN
        RAISE EXCEPTION 'monetary conversion requires value and currency';
    END IF;
    IF status_value = 'reversed' THEN
        amount_value := selected_previous.value_amount;
        currency_value := selected_previous.currency;
    END IF;
    INSERT INTO conversion_events (
        id, workspace_id, project_id, campaign_id, definition_id,
        root_event_id, supersedes_id, external_event_id, source_key,
        click_id, attribution_key_hash, event_key, status, value_amount,
        currency, occurred_at, ingestion_method, idempotency_key,
        raw_payload_reference, event_data, source_reported_attribution,
        created_by_type, created_by_id
    ) VALUES (
        p_conversion_id, p_workspace_id, p_project_id, campaign_value,
        definition_value, root_value, supersedes_value, external_value,
        source_key_value, selected_click.id, attribution_hash_value,
        event_key_value, status_value, amount_value, currency_value,
        occurred_value,
        COALESCE(NULLIF(p_payload->>'ingestion_method', ''), 'webhook'),
        p_idempotency_key,
        NULLIF(p_payload->>'raw_payload_reference', ''),
        COALESCE(p_payload->'event_data', '{}'::jsonb),
        COALESCE(
            p_payload->'source_reported_attribution',
            '{}'::jsonb
        ),
        p_actor_type, btrim(p_actor_id)
    ) RETURNING * INTO inserted_conversion;
    INSERT INTO attribution_results (
        id, workspace_id, project_id, campaign_id, conversion_event_id,
        click_id, tracking_link_id, model, attribution_status,
        window_days, source_reported_attribution, explanation
    ) VALUES (
        p_attribution_id, p_workspace_id, p_project_id, campaign_value,
        inserted_conversion.id, selected_click.id,
        selected_click.tracking_link_id, 'LAST_QUALIFIED_CLICK',
        attribution_status_value, window_value,
        inserted_conversion.source_reported_attribution,
        jsonb_build_object(
            'schema_version', 1,
            'selection_reason', selection_reason,
            'excluded_test_bot_internal', TRUE,
            'deterministic_order', 'occurred_at_desc_id_desc',
            'source_conflict',
                attribution_status_value = 'source_conflict'
        )
    ) RETURNING * INTO inserted_attribution;
    IF status_value = 'paid' AND amount_value IS NOT NULL THEN
        INSERT INTO payout_events (
            id, workspace_id, project_id, campaign_id,
            conversion_event_id, event_kind, direction, amount, currency,
            status, idempotency_key, occurred_at
        ) VALUES (
            p_payout_id, p_workspace_id, p_project_id, campaign_value,
            inserted_conversion.id, 'payment', 'credit', amount_value,
            currency_value, 'confirmed',
            left(p_idempotency_key, 190) || ':payout', occurred_value
        ) RETURNING * INTO inserted_payout;
    ELSIF status_value = 'reversed' THEN
        SELECT payout_row.* INTO selected_previous_payout
        FROM payout_events payout_row
        WHERE payout_row.conversion_event_id = selected_previous.id
          AND payout_row.direction = 'credit'
          AND payout_row.status = 'confirmed'
        ORDER BY payout_row.occurred_at DESC
        LIMIT 1;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'conversion reversal has no confirmed payout';
        END IF;
        INSERT INTO payout_events (
            id, workspace_id, project_id, campaign_id,
            conversion_event_id, supersedes_id, event_kind, direction,
            amount, currency, status, idempotency_key, occurred_at
        ) VALUES (
            p_payout_id, p_workspace_id, p_project_id, campaign_value,
            inserted_conversion.id, selected_previous_payout.id,
            'reversal', 'debit', selected_previous_payout.amount,
            selected_previous_payout.currency, 'confirmed',
            left(p_idempotency_key, 190) || ':payout', occurred_value
        ) RETURNING * INTO inserted_payout;
    END IF;
    RETURN QUERY SELECT
        to_jsonb(inserted_conversion),
        to_jsonb(inserted_attribution),
        CASE
            WHEN inserted_payout.id IS NULL THEN NULL::JSONB
            ELSE to_jsonb(inserted_payout)
        END;
END
$function$;

CREATE OR REPLACE FUNCTION ingest_lead_v7(
    p_lead_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_actor_type TEXT,
    p_actor_id TEXT,
    p_idempotency_key TEXT,
    p_payload JSONB
) RETURNS SETOF lead_events
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing lead_events%ROWTYPE;
    selected_previous lead_events%ROWTYPE;
    selected_definition conversion_event_definitions%ROWTYPE;
    selected_click click_events%ROWTYPE;
    inserted lead_events%ROWTYPE;
    definition_value UUID;
    campaign_value UUID;
    click_value UUID;
    supersedes_value UUID;
    root_value UUID;
    external_value TEXT;
    adapter_value TEXT;
    status_value TEXT;
BEGIN
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'metadata', '{}'::jsonb)
       ) <> 'object'
       OR p_actor_type NOT IN ('user', 'adapter', 'system')
       OR char_length(btrim(p_actor_id)) NOT BETWEEN 1 AND 200
       OR char_length(p_idempotency_key) NOT BETWEEN 8 AND 200
       OR p_idempotency_key !~ '^[A-Za-z0-9._:-]+$' THEN
        RAISE EXCEPTION 'lead ingestion payload is invalid';
    END IF;
    external_value := btrim(p_payload->>'external_event_id');
    adapter_value := lower(btrim(p_payload->>'adapter_type'));
    status_value := lower(btrim(p_payload->>'status'));
    SELECT * INTO existing FROM lead_events event
    WHERE event.workspace_id = p_workspace_id
      AND event.adapter_type = adapter_value
      AND (
          event.idempotency_key = p_idempotency_key
          OR (
              event.external_event_id = external_value
              AND event.status = status_value
          )
      )
    ORDER BY (event.idempotency_key = p_idempotency_key) DESC
    LIMIT 1;
    IF FOUND THEN
        IF existing.project_id <> p_project_id THEN
            RAISE EXCEPTION 'lead idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    campaign_value := NULLIF(p_payload->>'campaign_id', '')::UUID;
    definition_value := NULLIF(p_payload->>'definition_id', '')::UUID;
    IF campaign_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM campaigns
        WHERE id = campaign_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'lead campaign is invalid'; END IF;
    IF definition_value IS NOT NULL THEN
        SELECT * INTO selected_definition
        FROM conversion_event_definitions
        WHERE id = definition_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND status = 'active';
        IF NOT FOUND
           OR selected_definition.event_key
                <> upper(p_payload->>'event_type')
           OR (
                selected_definition.campaign_id IS NOT NULL
                AND selected_definition.campaign_id
                    IS DISTINCT FROM campaign_value
           ) THEN
            RAISE EXCEPTION 'lead conversion definition is invalid';
        END IF;
    END IF;
    supersedes_value := NULLIF(p_payload->>'supersedes_id', '')::UUID;
    root_value := NULL;
    IF supersedes_value IS NOT NULL THEN
        SELECT * INTO selected_previous FROM lead_events
        WHERE id = supersedes_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND adapter_type = adapter_value
          AND external_event_id = external_value;
        IF NOT FOUND OR selected_previous.status = status_value THEN
            RAISE EXCEPTION 'lead predecessor is invalid';
        END IF;
        root_value := COALESCE(
            selected_previous.root_event_id,
            selected_previous.id
        );
        click_value := selected_previous.click_id;
    ELSE
        click_value := NULLIF(p_payload->>'click_id', '')::UUID;
    END IF;
    IF click_value IS NOT NULL THEN
        SELECT * INTO selected_click FROM click_events click
        WHERE click.id = click_value
          AND click.workspace_id = p_workspace_id
          AND click.project_id = p_project_id
          AND (
              campaign_value IS NULL
              OR click.campaign_id = campaign_value
          )
          AND click.qualified;
        IF NOT FOUND THEN
            click_value := NULL;
        END IF;
    END IF;
    INSERT INTO lead_events (
        id, workspace_id, project_id, campaign_id, definition_id,
        root_event_id, supersedes_id, click_id, external_event_id,
        adapter_type, event_type, status, contact_reference_hash,
        keyword_hash, attribution_status, occurred_at, idempotency_key,
        metadata, created_by_type, created_by_id
    ) VALUES (
        p_lead_id, p_workspace_id, p_project_id, campaign_value,
        definition_value, root_value, supersedes_value, click_value,
        external_value, adapter_value, upper(p_payload->>'event_type'),
        status_value, NULLIF(p_payload->>'contact_reference_hash', ''),
        NULLIF(p_payload->>'keyword_hash', ''),
        CASE
            WHEN click_value IS NULL THEN 'attribution_unknown'
            ELSE 'attributed'
        END,
        COALESCE(
            NULLIF(p_payload->>'occurred_at', '')::TIMESTAMPTZ,
            NOW()
        ),
        p_idempotency_key,
        COALESCE(p_payload->'metadata', '{}'::jsonb),
        p_actor_type, btrim(p_actor_id)
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION create_provider_v7(
    p_provider_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF provider_catalog
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing provider_catalog%ROWTYPE;
    inserted provider_catalog%ROWTYPE;
    formats TEXT[];
BEGIN
    PERFORM assert_attribution_owner_v7(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'limits', '{}'::jsonb)
       ) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'supported_formats', 'null'::jsonb)
       ) <> 'array' THEN
        RAISE EXCEPTION 'provider payload is invalid';
    END IF;
    SELECT * INTO existing FROM provider_catalog WHERE id = p_provider_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.provider_key <> lower(p_payload->>'provider_key') THEN
            RAISE EXCEPTION 'provider idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    formats := ARRAY(
        SELECT DISTINCT lower(btrim(jsonb_array_elements_text(
            p_payload->'supported_formats'
        )))
        ORDER BY 1
    );
    INSERT INTO provider_catalog (
        id, workspace_id, provider_key, category, display_name,
        price_per_unit, currency, unit, quality_score, latency_ms,
        success_rate, supported_formats, limits, health, maturity,
        approval_threshold_amount, created_by_auth_user_id
    ) VALUES (
        p_provider_id, p_workspace_id,
        lower(btrim(p_payload->>'provider_key')),
        lower(btrim(p_payload->>'category')),
        btrim(p_payload->>'display_name'),
        (p_payload->>'price_per_unit')::NUMERIC,
        upper(btrim(p_payload->>'currency')),
        lower(btrim(p_payload->>'unit')),
        (p_payload->>'quality_score')::NUMERIC,
        (p_payload->>'latency_ms')::INTEGER,
        (p_payload->>'success_rate')::NUMERIC,
        formats, COALESCE(p_payload->'limits', '{}'::jsonb),
        COALESCE(NULLIF(p_payload->>'health', ''), 'healthy'),
        upper(COALESCE(NULLIF(
            p_payload->>'maturity',
            ''
        ), 'EXPERIMENTAL')),
        NULLIF(p_payload->>'approval_threshold_amount', '')::NUMERIC,
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION update_provider_v7(
    p_provider_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER,
    p_payload JSONB
) RETURNS SETOF provider_catalog
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_provider provider_catalog%ROWTYPE;
    updated provider_catalog%ROWTYPE;
BEGIN
    PERFORM assert_attribution_owner_v7(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'provider update is invalid';
    END IF;
    SELECT * INTO selected_provider FROM provider_catalog
    WHERE id = p_provider_id AND workspace_id = p_workspace_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'provider not found'; END IF;
    IF selected_provider.version <> p_expected_version THEN
        RAISE EXCEPTION 'provider version conflict';
    END IF;
    UPDATE provider_catalog
    SET price_per_unit = COALESCE(
            (p_payload->>'price_per_unit')::NUMERIC,
            selected_provider.price_per_unit
        ),
        quality_score = COALESCE(
            (p_payload->>'quality_score')::NUMERIC,
            selected_provider.quality_score
        ),
        latency_ms = COALESCE(
            (p_payload->>'latency_ms')::INTEGER,
            selected_provider.latency_ms
        ),
        success_rate = COALESCE(
            (p_payload->>'success_rate')::NUMERIC,
            selected_provider.success_rate
        ),
        limits = COALESCE(
            p_payload->'limits',
            selected_provider.limits
        ),
        health = COALESCE(
            NULLIF(p_payload->>'health', ''),
            selected_provider.health
        ),
        maturity = upper(COALESCE(
            NULLIF(p_payload->>'maturity', ''),
            selected_provider.maturity
        )),
        approval_threshold_amount = CASE
            WHEN p_payload ? 'approval_threshold_amount'
                THEN NULLIF(
                    p_payload->>'approval_threshold_amount',
                    ''
                )::NUMERIC
            ELSE selected_provider.approval_threshold_amount
        END,
        version = version + 1,
        updated_at = NOW()
    WHERE id = p_provider_id
    RETURNING * INTO updated;
    RETURN NEXT updated;
END
$function$;

CREATE OR REPLACE FUNCTION record_provider_benchmark_v7(
    p_benchmark_id UUID,
    p_provider_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF provider_benchmarks
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_provider provider_catalog%ROWTYPE;
    existing provider_benchmarks%ROWTYPE;
    inserted provider_benchmarks%ROWTYPE;
BEGIN
    PERFORM assert_attribution_owner_v7(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'metadata', '{}'::jsonb)
       ) <> 'object' THEN
        RAISE EXCEPTION 'provider benchmark payload is invalid';
    END IF;
    SELECT * INTO selected_provider FROM provider_catalog
    WHERE id = p_provider_id AND workspace_id = p_workspace_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'provider not found'; END IF;
    SELECT * INTO existing FROM provider_benchmarks
    WHERE id = p_benchmark_id;
    IF FOUND THEN
        IF existing.workspace_id <> p_workspace_id
           OR existing.provider_id <> p_provider_id THEN
            RAISE EXCEPTION 'provider benchmark idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    INSERT INTO provider_benchmarks (
        id, workspace_id, provider_id, benchmark_key, sample_size,
        quality_score, latency_p50_ms, latency_p95_ms, success_rate,
        cost_per_success, currency, evidence_reference, measured_at,
        metadata, created_by_type, created_by_id
    ) VALUES (
        p_benchmark_id, p_workspace_id, p_provider_id,
        lower(btrim(p_payload->>'benchmark_key')),
        (p_payload->>'sample_size')::INTEGER,
        (p_payload->>'quality_score')::NUMERIC,
        (p_payload->>'latency_p50_ms')::INTEGER,
        (p_payload->>'latency_p95_ms')::INTEGER,
        (p_payload->>'success_rate')::NUMERIC,
        NULLIF(p_payload->>'cost_per_success', '')::NUMERIC,
        NULLIF(upper(btrim(COALESCE(p_payload->>'currency', ''))), ''),
        NULLIF(p_payload->>'evidence_reference', ''),
        (p_payload->>'measured_at')::TIMESTAMPTZ,
        COALESCE(p_payload->'metadata', '{}'::jsonb),
        'user', p_auth_user_id::TEXT
    ) RETURNING * INTO inserted;
    UPDATE provider_catalog
    SET quality_score = inserted.quality_score,
        latency_ms = inserted.latency_p50_ms,
        success_rate = inserted.success_rate,
        last_benchmark_at = inserted.measured_at,
        version = version + 1,
        updated_at = NOW()
    WHERE id = p_provider_id;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION record_exchange_rate_v7(
    p_rate_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_idempotency_key TEXT,
    p_payload JSONB
) RETURNS SETOF exchange_rates
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing exchange_rates%ROWTYPE;
    inserted exchange_rates%ROWTYPE;
BEGIN
    PERFORM assert_attribution_owner_v7(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'exchange rate payload is invalid';
    END IF;
    SELECT * INTO existing FROM exchange_rates
    WHERE workspace_id = p_workspace_id
      AND idempotency_key = p_idempotency_key;
    IF FOUND THEN
        RETURN NEXT existing;
        RETURN;
    END IF;
    INSERT INTO exchange_rates (
        id, workspace_id, base_currency, quote_currency, rate,
        source_key, observed_at, idempotency_key
    ) VALUES (
        p_rate_id, p_workspace_id,
        upper(btrim(p_payload->>'base_currency')),
        upper(btrim(p_payload->>'quote_currency')),
        (p_payload->>'rate')::NUMERIC,
        lower(btrim(p_payload->>'source_key')),
        (p_payload->>'observed_at')::TIMESTAMPTZ,
        p_idempotency_key
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION record_cost_event_v7(
    p_cost_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_idempotency_key TEXT,
    p_payload JSONB
) RETURNS SETOF cost_events
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing cost_events%ROWTYPE;
    source_cost cost_events%ROWTYPE;
    inserted cost_events%ROWTYPE;
    campaign_value UUID;
    action_value UUID;
    job_value UUID;
    master_value UUID;
    revision_value UUID;
    provider_value UUID;
    source_value UUID;
    event_kind_value TEXT;
    amount_value NUMERIC(20,6);
    allocated_total NUMERIC(20,6);
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'exchange_rate_snapshot', 'null'::jsonb)
       ) <> 'object'
       OR jsonb_typeof(
            COALESCE(p_payload->'metadata', '{}'::jsonb)
       ) <> 'object' THEN
        RAISE EXCEPTION 'cost event payload is invalid';
    END IF;
    SELECT * INTO existing FROM cost_events
    WHERE workspace_id = p_workspace_id
      AND idempotency_key = p_idempotency_key;
    IF FOUND THEN
        IF existing.project_id IS DISTINCT FROM p_project_id THEN
            RAISE EXCEPTION 'cost event idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    IF p_project_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id AND workspace_id = p_workspace_id
    ) THEN RAISE EXCEPTION 'cost project is invalid'; END IF;
    campaign_value := NULLIF(p_payload->>'campaign_id', '')::UUID;
    action_value := NULLIF(p_payload->>'action_proposal_id', '')::UUID;
    job_value := NULLIF(p_payload->>'job_id', '')::UUID;
    master_value := NULLIF(p_payload->>'master_creative_id', '')::UUID;
    revision_value := NULLIF(p_payload->>'revision_id', '')::UUID;
    provider_value := NULLIF(p_payload->>'provider_id', '')::UUID;
    source_value := NULLIF(p_payload->>'source_event_id', '')::UUID;
    event_kind_value := lower(p_payload->>'event_kind');
    amount_value := (p_payload->>'amount')::NUMERIC(20,6);
    IF campaign_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM campaigns
        WHERE id = campaign_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'cost campaign is invalid'; END IF;
    IF action_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM action_proposals
        WHERE id = action_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'cost action is invalid'; END IF;
    IF job_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM jobs
        WHERE id = job_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'cost job is invalid'; END IF;
    IF master_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM master_creatives
        WHERE id = master_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
    ) THEN RAISE EXCEPTION 'cost master creative is invalid'; END IF;
    IF revision_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM creative_revisions
        WHERE id = revision_value
          AND workspace_id = p_workspace_id
          AND project_id = p_project_id
          AND (master_value IS NULL OR master_creative_id = master_value)
    ) THEN RAISE EXCEPTION 'cost creative revision is invalid'; END IF;
    IF provider_value IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM provider_catalog
        WHERE id = provider_value AND workspace_id = p_workspace_id
    ) THEN RAISE EXCEPTION 'cost provider is invalid'; END IF;
    IF event_kind_value IN ('allocation', 'adjustment') THEN
        SELECT * INTO source_cost FROM cost_events
        WHERE id = source_value
          AND workspace_id = p_workspace_id
          AND event_kind = 'source';
        IF NOT FOUND
           OR source_cost.currency <> upper(p_payload->>'currency') THEN
            RAISE EXCEPTION 'cost source event is invalid';
        END IF;
    END IF;
    IF event_kind_value = 'allocation' THEN
        SELECT COALESCE(sum(cost.amount), 0) INTO allocated_total
        FROM cost_events cost
        WHERE cost.source_event_id = source_value
          AND cost.event_kind = 'allocation';
        IF allocated_total + amount_value > source_cost.amount THEN
            RAISE EXCEPTION 'cost allocation exceeds source event';
        END IF;
    END IF;
    INSERT INTO cost_events (
        id, workspace_id, project_id, campaign_id, action_proposal_id,
        job_id, master_creative_id, revision_id, provider_id, operation,
        units, unit, amount, currency, exchange_rate_snapshot,
        base_amount, base_currency, status, event_kind, source_event_id,
        allocation_method, idempotency_key, occurred_at, metadata,
        created_by_type, created_by_id
    ) VALUES (
        p_cost_id, p_workspace_id, p_project_id, campaign_value,
        action_value, job_value, master_value, revision_value,
        provider_value, lower(btrim(p_payload->>'operation')),
        (p_payload->>'units')::NUMERIC,
        lower(btrim(p_payload->>'unit')), amount_value,
        upper(btrim(p_payload->>'currency')),
        p_payload->'exchange_rate_snapshot',
        NULLIF(p_payload->>'base_amount', '')::NUMERIC,
        NULLIF(upper(btrim(COALESCE(
            p_payload->>'base_currency',
            ''
        ))), ''),
        lower(btrim(p_payload->>'status')), event_kind_value,
        source_value, NULLIF(p_payload->>'allocation_method', ''),
        p_idempotency_key,
        COALESCE(
            NULLIF(p_payload->>'occurred_at', '')::TIMESTAMPTZ,
            NOW()
        ),
        COALESCE(p_payload->'metadata', '{}'::jsonb),
        'user', p_auth_user_id::TEXT
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION capture_project_economics_v7(
    p_snapshot_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_period_start TIMESTAMPTZ,
    p_period_end TIMESTAMPTZ,
    p_base_currency TEXT
) RETURNS SETOF project_economics_snapshots
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing project_economics_snapshots%ROWTYPE;
    inserted project_economics_snapshots%ROWTYPE;
    clicks_value INTEGER;
    conversions_value INTEGER;
    attributed_value INTEGER;
    unknown_value INTEGER;
    pending_value INTEGER;
    reversed_value INTEGER;
    revenue_value NUMERIC(20,6);
    cost_value NUMERIC(20,6);
    missing_cost_currency INTEGER;
    missing_payout_currency INTEGER;
    coverage_value NUMERIC(7,6);
    confidence_value TEXT;
BEGIN
    PERFORM assert_workspace_write_access_v2(
        p_workspace_id,
        p_auth_user_id
    );
    IF p_period_end <= p_period_start
       OR upper(p_base_currency) !~ '^[A-Z0-9]{3,12}$' THEN
        RAISE EXCEPTION 'economics snapshot period is invalid';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id AND workspace_id = p_workspace_id
    ) THEN RAISE EXCEPTION 'economics project is invalid'; END IF;
    SELECT * INTO existing FROM project_economics_snapshots
    WHERE project_id = p_project_id
      AND period_start = p_period_start
      AND period_end = p_period_end
      AND base_currency = upper(p_base_currency);
    IF FOUND THEN
        RETURN NEXT existing;
        RETURN;
    END IF;
    SELECT count(*)::INTEGER INTO clicks_value
    FROM click_events click
    WHERE click.workspace_id = p_workspace_id
      AND click.project_id = p_project_id
      AND click.occurred_at >= p_period_start
      AND click.occurred_at < p_period_end;
    WITH current_events AS (
        SELECT DISTINCT ON (COALESCE(event.root_event_id, event.id))
            event.*
        FROM conversion_events event
        WHERE event.workspace_id = p_workspace_id
          AND event.project_id = p_project_id
          AND event.occurred_at >= p_period_start
          AND event.occurred_at < p_period_end
        ORDER BY
            COALESCE(event.root_event_id, event.id),
            event.received_at DESC,
            event.id DESC
    )
    SELECT
        count(*)::INTEGER,
        count(*) FILTER (
            WHERE result.attribution_status IN (
                'attributed', 'source_conflict'
            )
        )::INTEGER,
        count(*) FILTER (
            WHERE result.attribution_status = 'attribution_unknown'
        )::INTEGER,
        count(*) FILTER (
            WHERE current_events.status IN (
                'pending', 'qualified', 'approved'
            )
        )::INTEGER,
        count(*) FILTER (
            WHERE current_events.status = 'reversed'
        )::INTEGER
    INTO
        conversions_value,
        attributed_value,
        unknown_value,
        pending_value,
        reversed_value
    FROM current_events
    JOIN attribution_results result
      ON result.conversion_event_id = current_events.id;
    SELECT COALESCE(sum(
        CASE payout.direction
            WHEN 'credit' THEN payout.amount
            ELSE -payout.amount
        END
    ) FILTER (
        WHERE payout.currency = upper(p_base_currency)
    ), 0)::NUMERIC(20,6),
    count(*) FILTER (
        WHERE payout.currency <> upper(p_base_currency)
    )::INTEGER
    INTO revenue_value, missing_payout_currency
    FROM payout_events payout
    WHERE payout.workspace_id = p_workspace_id
      AND payout.project_id = p_project_id
      AND payout.status = 'confirmed'
      AND payout.occurred_at >= p_period_start
      AND payout.occurred_at < p_period_end;
    SELECT COALESCE(sum(
        CASE
            WHEN cost.status = 'credited'
                THEN -COALESCE(
                    cost.base_amount,
                    CASE
                        WHEN cost.currency = upper(p_base_currency)
                            THEN cost.amount
                    END
                )
            ELSE COALESCE(
                cost.base_amount,
                CASE
                    WHEN cost.currency = upper(p_base_currency)
                        THEN cost.amount
                END
            )
        END
    ), 0)::NUMERIC(20,6),
    count(*) FILTER (
        WHERE cost.base_amount IS NULL
          AND cost.currency <> upper(p_base_currency)
    )::INTEGER
    INTO cost_value, missing_cost_currency
    FROM cost_events cost
    WHERE cost.workspace_id = p_workspace_id
      AND cost.project_id = p_project_id
      AND cost.event_kind IN ('source', 'adjustment')
      AND cost.status NOT IN ('estimated', 'voided')
      AND cost.occurred_at >= p_period_start
      AND cost.occurred_at < p_period_end;
    coverage_value := CASE
        WHEN conversions_value = 0 THEN 0
        ELSE attributed_value::NUMERIC / conversions_value
    END;
    confidence_value := CASE
        WHEN coverage_value >= 0.9
             AND conversions_value >= 20
             AND missing_cost_currency = 0
             AND missing_payout_currency = 0 THEN 'high'
        WHEN coverage_value >= 0.6
             AND conversions_value >= 5 THEN 'medium'
        ELSE 'low'
    END;
    INSERT INTO project_economics_snapshots (
        id, workspace_id, project_id, period_start, period_end,
        base_currency, revenue_amount, cost_amount, net_amount, clicks,
        conversions, attributed_conversions, attribution_unknown,
        pending_conversions, reversed_conversions, coverage,
        missing_events, confidence, created_by_type, created_by_id
    ) VALUES (
        p_snapshot_id, p_workspace_id, p_project_id, p_period_start,
        p_period_end, upper(p_base_currency), revenue_value, cost_value,
        revenue_value - cost_value, clicks_value, conversions_value,
        attributed_value, unknown_value, pending_value, reversed_value,
        coverage_value,
        jsonb_build_object(
            'cost_events_without_base_currency', missing_cost_currency,
            'payout_events_outside_base_currency', missing_payout_currency,
            'attribution_unknown', unknown_value
        ),
        confidence_value, 'user', p_auth_user_id::TEXT
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

DO $rls$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'tracking_domains', 'tracking_links', 'tracking_rate_buckets',
        'click_events', 'conversion_event_definitions',
        'conversion_events', 'attribution_results', 'payout_events',
        'lead_events', 'provider_catalog', 'provider_benchmarks',
        'exchange_rates', 'cost_events', 'project_economics_snapshots'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
        EXECUTE format(
            'DROP POLICY IF EXISTS %I ON %I',
            table_name || '_member_read_v7',
            table_name
        );
        IF table_name <> 'tracking_rate_buckets' THEN
            EXECUTE format(
                'CREATE POLICY %I ON %I FOR SELECT TO authenticated '
                'USING (is_active_workspace_member(workspace_id))',
                table_name || '_member_read_v7',
                table_name
            );
        END IF;
    END LOOP;
END
$rls$;

REVOKE ALL ON TABLE tracking_domains, tracking_links,
    tracking_rate_buckets, click_events, conversion_event_definitions,
    conversion_events, attribution_results, payout_events, lead_events,
    provider_catalog, provider_benchmarks, exchange_rates, cost_events,
    project_economics_snapshots FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION prevent_attribution_history_mutation_v7() FROM PUBLIC;
REVOKE ALL ON FUNCTION assert_attribution_owner_v7(UUID, UUID) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_tracking_domain_v7(
    UUID, UUID, UUID, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION update_tracking_domain_v7(
    UUID, UUID, UUID, INTEGER, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_tracking_link_v7(
    UUID, UUID, UUID, UUID, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION update_tracking_link_v7(
    UUID, UUID, UUID, UUID, INTEGER, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_conversion_definition_v7(
    UUID, UUID, UUID, UUID, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_tracking_click_v7(
    UUID, TEXT, TEXT, TIMESTAMPTZ, TEXT, TEXT, TEXT,
    JSONB, JSONB, JSONB, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION ingest_conversion_v7(
    UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION ingest_lead_v7(
    UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION create_provider_v7(
    UUID, UUID, UUID, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION update_provider_v7(
    UUID, UUID, UUID, INTEGER, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_provider_benchmark_v7(
    UUID, UUID, UUID, UUID, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_exchange_rate_v7(
    UUID, UUID, UUID, TEXT, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_cost_event_v7(
    UUID, UUID, UUID, UUID, TEXT, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION capture_project_economics_v7(
    UUID, UUID, UUID, UUID, TIMESTAMPTZ, TIMESTAMPTZ, TEXT
) FROM PUBLIC;
DO $grants$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT SELECT ON tracking_domains, tracking_links, click_events,
            conversion_event_definitions, conversion_events,
            attribution_results, payout_events, lead_events,
            provider_catalog, provider_benchmarks, exchange_rates,
            cost_events, project_economics_snapshots TO authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION assert_attribution_owner_v7(UUID, UUID)
            TO service_role;
        GRANT EXECUTE ON FUNCTION create_tracking_domain_v7(
            UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION update_tracking_domain_v7(
            UUID, UUID, UUID, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_tracking_link_v7(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION update_tracking_link_v7(
            UUID, UUID, UUID, UUID, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_conversion_definition_v7(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_tracking_click_v7(
            UUID, TEXT, TEXT, TIMESTAMPTZ, TEXT, TEXT, TEXT,
            JSONB, JSONB, JSONB, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION ingest_conversion_v7(
            UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION ingest_lead_v7(
            UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_provider_v7(
            UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION update_provider_v7(
            UUID, UUID, UUID, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_provider_benchmark_v7(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_exchange_rate_v7(
            UUID, UUID, UUID, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_cost_event_v7(
            UUID, UUID, UUID, UUID, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION capture_project_economics_v7(
            UUID, UUID, UUID, UUID, TIMESTAMPTZ, TIMESTAMPTZ, TEXT
        ) TO service_role;
        GRANT ALL ON tracking_domains, tracking_links,
            tracking_rate_buckets, click_events,
            conversion_event_definitions, conversion_events,
            attribution_results, payout_events, lead_events,
            provider_catalog, provider_benchmarks, exchange_rates,
            cost_events, project_economics_snapshots TO service_role;
        GRANT EXECUTE ON FUNCTION create_tracking_domain_v7(
            UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION update_tracking_domain_v7(
            UUID, UUID, UUID, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_tracking_link_v7(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION update_tracking_link_v7(
            UUID, UUID, UUID, UUID, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_conversion_definition_v7(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_tracking_click_v7(
            UUID, TEXT, TEXT, TIMESTAMPTZ, TEXT, TEXT, TEXT,
            JSONB, JSONB, JSONB, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION ingest_conversion_v7(
            UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION ingest_lead_v7(
            UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION create_provider_v7(
            UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION update_provider_v7(
            UUID, UUID, UUID, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_provider_benchmark_v7(
            UUID, UUID, UUID, UUID, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_exchange_rate_v7(
            UUID, UUID, UUID, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_cost_event_v7(
            UUID, UUID, UUID, UUID, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION capture_project_economics_v7(
            UUID, UUID, UUID, UUID, TIMESTAMPTZ, TIMESTAMPTZ, TEXT
        ) TO service_role;
    END IF;
END
$grants$;

CREATE OR REPLACE FUNCTION get_attribution_economics_report_v7(
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_period_start TIMESTAMPTZ,
    p_period_end TIMESTAMPTZ,
    p_base_currency TEXT
) RETURNS TABLE (report JSONB)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    clicks_value INTEGER;
    qualified_clicks_value INTEGER;
    conversions_value INTEGER;
    attributed_value INTEGER;
    unknown_value INTEGER;
    pending_value INTEGER;
    paid_value INTEGER;
    reversed_value INTEGER;
    revenue_value NUMERIC(20,6);
    cost_value NUMERIC(20,6);
    missing_cost_currency INTEGER;
    missing_payout_currency INTEGER;
    coverage_value NUMERIC(7,6);
    confidence_value TEXT;
    creative_costs_value JSONB;
BEGIN
    PERFORM assert_workspace_read_access_v4(
        p_workspace_id,
        p_auth_user_id
    );
    IF p_period_end <= p_period_start
       OR upper(p_base_currency) !~ '^[A-Z0-9]{3,12}$'
       OR NOT EXISTS (
            SELECT 1 FROM projects
            WHERE id = p_project_id
              AND workspace_id = p_workspace_id
       ) THEN
        RAISE EXCEPTION 'attribution report request is invalid';
    END IF;
    SELECT
        count(*)::INTEGER,
        count(*) FILTER (WHERE click.qualified)::INTEGER
    INTO clicks_value, qualified_clicks_value
    FROM click_events click
    WHERE click.workspace_id = p_workspace_id
      AND click.project_id = p_project_id
      AND click.occurred_at >= p_period_start
      AND click.occurred_at < p_period_end;
    WITH current_events AS (
        SELECT DISTINCT ON (COALESCE(event.root_event_id, event.id))
            event.*
        FROM conversion_events event
        WHERE event.workspace_id = p_workspace_id
          AND event.project_id = p_project_id
          AND event.occurred_at >= p_period_start
          AND event.occurred_at < p_period_end
        ORDER BY
            COALESCE(event.root_event_id, event.id),
            event.received_at DESC,
            event.id DESC
    )
    SELECT
        count(*)::INTEGER,
        count(*) FILTER (
            WHERE result.attribution_status IN (
                'attributed', 'source_conflict'
            )
        )::INTEGER,
        count(*) FILTER (
            WHERE result.attribution_status = 'attribution_unknown'
        )::INTEGER,
        count(*) FILTER (
            WHERE current_events.status IN (
                'pending', 'qualified', 'approved'
            )
        )::INTEGER,
        count(*) FILTER (
            WHERE current_events.status = 'paid'
        )::INTEGER,
        count(*) FILTER (
            WHERE current_events.status = 'reversed'
        )::INTEGER
    INTO
        conversions_value,
        attributed_value,
        unknown_value,
        pending_value,
        paid_value,
        reversed_value
    FROM current_events
    JOIN attribution_results result
      ON result.conversion_event_id = current_events.id;
    SELECT
        COALESCE(sum(
            CASE payout.direction
                WHEN 'credit' THEN payout.amount
                ELSE -payout.amount
            END
        ) FILTER (
            WHERE payout.currency = upper(p_base_currency)
        ), 0)::NUMERIC(20,6),
        count(*) FILTER (
            WHERE payout.currency <> upper(p_base_currency)
        )::INTEGER
    INTO revenue_value, missing_payout_currency
    FROM payout_events payout
    WHERE payout.workspace_id = p_workspace_id
      AND payout.project_id = p_project_id
      AND payout.status = 'confirmed'
      AND payout.occurred_at >= p_period_start
      AND payout.occurred_at < p_period_end;
    SELECT
        COALESCE(sum(
            CASE
                WHEN cost.status = 'credited'
                    THEN -COALESCE(
                        cost.base_amount,
                        CASE
                            WHEN cost.currency = upper(p_base_currency)
                                THEN cost.amount
                        END
                    )
                ELSE COALESCE(
                    cost.base_amount,
                    CASE
                        WHEN cost.currency = upper(p_base_currency)
                            THEN cost.amount
                    END
                )
            END
        ), 0)::NUMERIC(20,6),
        count(*) FILTER (
            WHERE cost.base_amount IS NULL
              AND cost.currency <> upper(p_base_currency)
        )::INTEGER
    INTO cost_value, missing_cost_currency
    FROM cost_events cost
    WHERE cost.workspace_id = p_workspace_id
      AND cost.project_id = p_project_id
      AND cost.event_kind IN ('source', 'adjustment')
      AND cost.status NOT IN ('estimated', 'voided')
      AND cost.occurred_at >= p_period_start
      AND cost.occurred_at < p_period_end;
    SELECT COALESCE(jsonb_agg(row_value ORDER BY row_value->>'revision_id'), '[]'::jsonb)
    INTO creative_costs_value
    FROM (
        SELECT jsonb_build_object(
            'revision_id', cost.revision_id,
            'amount', sum(COALESCE(
                cost.base_amount,
                CASE
                    WHEN cost.currency = upper(p_base_currency)
                        THEN cost.amount
                END
            )),
            'currency', upper(p_base_currency)
        ) AS row_value
        FROM cost_events cost
        WHERE cost.workspace_id = p_workspace_id
          AND cost.project_id = p_project_id
          AND cost.revision_id IS NOT NULL
          AND cost.status NOT IN ('estimated', 'voided')
          AND cost.occurred_at >= p_period_start
          AND cost.occurred_at < p_period_end
        GROUP BY cost.revision_id
    ) creative_costs;
    coverage_value := CASE
        WHEN conversions_value = 0 THEN 0
        ELSE attributed_value::NUMERIC / conversions_value
    END;
    confidence_value := CASE
        WHEN coverage_value >= 0.9
             AND conversions_value >= 20
             AND missing_cost_currency = 0
             AND missing_payout_currency = 0 THEN 'high'
        WHEN coverage_value >= 0.6
             AND conversions_value >= 5 THEN 'medium'
        ELSE 'low'
    END;
    RETURN QUERY SELECT jsonb_build_object(
        'schema_version', 1,
        'workspace_id', p_workspace_id,
        'project_id', p_project_id,
        'period_start', p_period_start,
        'period_end', p_period_end,
        'base_currency', upper(p_base_currency),
        'clicks', clicks_value,
        'qualified_clicks', qualified_clicks_value,
        'conversions', conversions_value,
        'conversion_statuses', jsonb_build_object(
            'pending', pending_value,
            'paid', paid_value,
            'reversed', reversed_value
        ),
        'attributed_conversions', attributed_value,
        'attribution_unknown', unknown_value,
        'attribution_coverage', coverage_value,
        'revenue', revenue_value,
        'cost', cost_value,
        'net', revenue_value - cost_value,
        'creative_costs', creative_costs_value,
        'missing_events', jsonb_build_object(
            'cost_events_without_base_currency', missing_cost_currency,
            'payout_events_outside_base_currency', missing_payout_currency,
            'attribution_unknown', unknown_value
        ),
        'confidence', confidence_value,
        'core_independent_of_external_tracker', TRUE
    );
END
$function$;

REVOKE ALL ON FUNCTION get_attribution_economics_report_v7(
    UUID, UUID, UUID, TIMESTAMPTZ, TIMESTAMPTZ, TEXT
) FROM PUBLIC;

DO $report_grant$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION get_attribution_economics_report_v7(
            UUID, UUID, UUID, TIMESTAMPTZ, TIMESTAMPTZ, TEXT
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION get_attribution_economics_report_v7(
            UUID, UUID, UUID, TIMESTAMPTZ, TIMESTAMPTZ, TEXT
        ) TO service_role;
    END IF;
END
$report_grant$;

COMMIT;
