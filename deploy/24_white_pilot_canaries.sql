-- Phase 9: two evidence-backed white pilots over the canonical Phase 2-8 data.
BEGIN;

CREATE TABLE IF NOT EXISTS white_pilot_profiles (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    pilot_type VARCHAR(30) NOT NULL,
    market_id UUID NOT NULL,
    campaign_id UUID NOT NULL,
    conversion_definition_id UUID NOT NULL,
    tracking_link_id UUID NOT NULL,
    primary_event_type VARCHAR(100) NOT NULL,
    allowed_adapters TEXT[] NOT NULL,
    optional_statuses TEXT[] NOT NULL,
    default_currency VARCHAR(12) NOT NULL,
    quality_feedback_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    deal_status_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(20) NOT NULL DEFAULT 'draft',
    version INTEGER NOT NULL DEFAULT 1,
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (project_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (market_id, workspace_id)
        REFERENCES markets(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (campaign_id)
        REFERENCES campaigns(id) ON DELETE RESTRICT,
    FOREIGN KEY (conversion_definition_id, workspace_id)
        REFERENCES conversion_event_definitions(id, workspace_id)
        ON DELETE RESTRICT,
    FOREIGN KEY (tracking_link_id, workspace_id)
        REFERENCES tracking_links(id, workspace_id) ON DELETE RESTRICT,
    CHECK (pilot_type IN ('tourism', 'korea_auto')),
    CHECK (
        (pilot_type = 'tourism'
            AND primary_event_type = 'INBOUND_MESSAGE_RECEIVED')
        OR (pilot_type = 'korea_auto'
            AND primary_event_type = 'APPLICATION_RECEIVED')
    ),
    CHECK (
        cardinality(allowed_adapters) BETWEEN 1 AND 5
        AND array_position(allowed_adapters, NULL) IS NULL
        AND allowed_adapters <@ ARRAY[
            'telegram', 'form', 'webhook', 'tracked_landing', 'manual'
        ]::TEXT[]
    ),
    CHECK (
        cardinality(optional_statuses) BETWEEN 1 AND 20
        AND array_position(optional_statuses, NULL) IS NULL
    ),
    CHECK (default_currency ~ '^[A-Z0-9]{3,12}$'),
    CHECK (status IN ('draft', 'canary', 'paused', 'passed')),
    CHECK (version > 0)
);

CREATE TABLE IF NOT EXISTS backup_restore_rehearsals (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    backup_reference VARCHAR(500) NOT NULL,
    backup_sha256 CHAR(64) NOT NULL,
    source_schema_version INTEGER NOT NULL,
    restored_schema_version INTEGER NOT NULL,
    rpo_seconds INTEGER NOT NULL,
    rto_seconds INTEGER NOT NULL,
    verification JSONB NOT NULL,
    status VARCHAR(20) NOT NULL,
    idempotency_key VARCHAR(200) NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL,
    recorded_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, idempotency_key),
    CHECK (
        backup_reference ~
            '^(vault|s3|supabase-storage|archive)://[A-Za-z0-9._:/-]+$'
    ),
    CHECK (backup_sha256 ~ '^[0-9a-f]{64}$'),
    CHECK (
        source_schema_version >= 24
        AND restored_schema_version = source_schema_version
    ),
    CHECK (rpo_seconds >= 0 AND rto_seconds > 0),
    CHECK (jsonb_typeof(verification) = 'object'),
    CHECK (status IN ('passed', 'failed')),
    CHECK (completed_at >= started_at),
    CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    )
);

CREATE TABLE IF NOT EXISTS white_pilot_canary_runs (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    profile_id UUID NOT NULL,
    status VARCHAR(20) NOT NULL,
    checks JSONB NOT NULL,
    total_leads INTEGER NOT NULL,
    attributed_leads INTEGER NOT NULL,
    attribution_unknown INTEGER NOT NULL,
    attribution_coverage NUMERIC(7,6) NOT NULL,
    costs_by_currency JSONB NOT NULL,
    cost_per_lead_by_currency JSONB NOT NULL,
    publication_post_id UUID,
    attributed_lead_id UUID,
    daily_report_id UUID,
    weekly_report_id UUID,
    backup_rehearsal_id UUID,
    idempotency_key VARCHAR(200) NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL,
    generated_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, profile_id, idempotency_key),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (profile_id, workspace_id)
        REFERENCES white_pilot_profiles(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (publication_post_id, workspace_id)
        REFERENCES platform_posts(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (attributed_lead_id, workspace_id)
        REFERENCES lead_events(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (daily_report_id, workspace_id)
        REFERENCES reports(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (weekly_report_id, workspace_id)
        REFERENCES reports(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (backup_rehearsal_id, workspace_id)
        REFERENCES backup_restore_rehearsals(id, workspace_id)
        ON DELETE RESTRICT,
    CHECK (status IN ('passed', 'failed')),
    CHECK (jsonb_typeof(checks) = 'object'),
    CHECK (
        total_leads >= 0
        AND attributed_leads >= 0
        AND attribution_unknown >= 0
        AND total_leads = attributed_leads + attribution_unknown
    ),
    CHECK (attribution_coverage BETWEEN 0 AND 1),
    CHECK (jsonb_typeof(costs_by_currency) = 'object'),
    CHECK (jsonb_typeof(cost_per_lead_by_currency) = 'object'),
    CHECK (
        char_length(idempotency_key) BETWEEN 8 AND 200
        AND idempotency_key ~ '^[A-Za-z0-9._:-]+$'
    ),
    CHECK (completed_at >= started_at)
);

CREATE INDEX IF NOT EXISTS idx_white_pilot_profiles_workspace
    ON white_pilot_profiles (workspace_id, pilot_type, status);
CREATE INDEX IF NOT EXISTS idx_backup_restore_rehearsals_latest
    ON backup_restore_rehearsals (workspace_id, status, completed_at DESC);
CREATE INDEX IF NOT EXISTS idx_white_pilot_canary_latest
    ON white_pilot_canary_runs (
        workspace_id, profile_id, completed_at DESC
    );

CREATE OR REPLACE FUNCTION prevent_white_pilot_evidence_mutation_v9()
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
        'backup_restore_rehearsals', 'white_pilot_canary_runs'
    ] LOOP
        IF NOT EXISTS (
            SELECT 1 FROM pg_trigger
            WHERE tgrelid = to_regclass('public.' || table_name)
              AND tgname = table_name || '_append_only_v9'
        ) THEN
            EXECUTE format(
                'CREATE TRIGGER %I BEFORE UPDATE OR DELETE ON %I '
                'FOR EACH ROW EXECUTE FUNCTION '
                'prevent_white_pilot_evidence_mutation_v9()',
                table_name || '_append_only_v9',
                table_name
            );
        END IF;
    END LOOP;
END
$append_only$;

CREATE OR REPLACE FUNCTION assert_white_pilot_manager_v9(
    p_workspace_id UUID,
    p_auth_user_id UUID
) RETURNS TEXT
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE selected_role TEXT;
BEGIN
    SELECT member.role_key INTO selected_role
    FROM workspace_members member
    WHERE member.workspace_id = p_workspace_id
      AND member.auth_user_id = p_auth_user_id
      AND member.status = 'active';
    IF selected_role NOT IN ('owner', 'admin') THEN
        RAISE EXCEPTION 'white pilot manager role is required';
    END IF;
    RETURN selected_role;
END
$function$;

CREATE OR REPLACE FUNCTION configure_white_pilot_v9(
    p_profile_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_expected_version INTEGER,
    p_payload JSONB
) RETURNS SETOF white_pilot_profiles
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_project projects%ROWTYPE;
    selected_market markets%ROWTYPE;
    selected_campaign campaigns%ROWTYPE;
    selected_definition conversion_event_definitions%ROWTYPE;
    selected_link tracking_links%ROWTYPE;
    existing white_pilot_profiles%ROWTYPE;
    changed white_pilot_profiles%ROWTYPE;
    pilot_value TEXT;
    event_value TEXT;
    status_value TEXT;
    market_value UUID;
    campaign_value UUID;
    definition_value UUID;
    link_value UUID;
    adapters_value TEXT[];
    statuses_value TEXT[];
    currency_value TEXT;
BEGIN
    PERFORM assert_white_pilot_manager_v9(
        p_workspace_id,
        p_auth_user_id
    );
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'white pilot payload must be an object';
    END IF;
    pilot_value := p_payload->>'pilot_type';
    status_value := COALESCE(NULLIF(p_payload->>'status', ''), 'draft');
    market_value := (p_payload->>'market_id')::UUID;
    campaign_value := (p_payload->>'campaign_id')::UUID;
    definition_value := (p_payload->>'conversion_definition_id')::UUID;
    link_value := (p_payload->>'tracking_link_id')::UUID;
    currency_value := upper(btrim(p_payload->>'default_currency'));

    IF pilot_value = 'tourism' THEN
        event_value := 'INBOUND_MESSAGE_RECEIVED';
        adapters_value := ARRAY[
            'telegram', 'form', 'webhook', 'tracked_landing', 'manual'
        ]::TEXT[];
        statuses_value := ARRAY[
            'qualified', 'non_target', 'offer_sent',
            'booked', 'lost', 'commission_received'
        ]::TEXT[];
    ELSIF pilot_value = 'korea_auto' THEN
        event_value := 'APPLICATION_RECEIVED';
        adapters_value := ARRAY[
            'form', 'telegram', 'webhook', 'tracked_landing', 'manual'
        ]::TEXT[];
        statuses_value := ARRAY[
            'contacted', 'qualified', 'quote_sent', 'offer_accepted',
            'deposit_received', 'completed', 'lost'
        ]::TEXT[];
    ELSE
        RAISE EXCEPTION 'unsupported white pilot type';
    END IF;
    IF status_value NOT IN ('draft', 'canary', 'paused') THEN
        RAISE EXCEPTION 'white pilot status is invalid';
    END IF;
    IF currency_value !~ '^[A-Z0-9]{3,12}$' THEN
        RAISE EXCEPTION 'white pilot currency is invalid';
    END IF;

    SELECT * INTO selected_project
    FROM projects project
    WHERE project.id = p_project_id
      AND project.workspace_id = p_workspace_id;
    IF NOT FOUND OR selected_project.status <> 'active' THEN
        RAISE EXCEPTION 'white pilot project must be active';
    END IF;
    SELECT * INTO selected_market
    FROM markets market
    WHERE market.id = market_value
      AND market.workspace_id = p_workspace_id
      AND market.project_id = p_project_id;
    IF NOT FOUND OR selected_market.status <> 'active' THEN
        RAISE EXCEPTION 'white pilot market must be active';
    END IF;
    SELECT * INTO selected_campaign
    FROM campaigns campaign
    WHERE campaign.id = campaign_value
      AND campaign.workspace_id = p_workspace_id
      AND campaign.project_id = p_project_id
      AND campaign.market_id = market_value;
    IF NOT FOUND
       OR selected_campaign.status <> 'active'
       OR selected_campaign.primary_conversion_key <> event_value THEN
        RAISE EXCEPTION 'white pilot campaign is not ready';
    END IF;
    SELECT * INTO selected_definition
    FROM conversion_event_definitions definition
    WHERE definition.id = definition_value
      AND definition.workspace_id = p_workspace_id
      AND definition.project_id = p_project_id
      AND definition.status = 'active';
    IF NOT FOUND
       OR selected_definition.event_key <> event_value
       OR NOT selected_definition.is_primary
       OR (
            selected_definition.campaign_id IS NOT NULL
            AND selected_definition.campaign_id <> campaign_value
       ) THEN
        RAISE EXCEPTION 'white pilot conversion definition is invalid';
    END IF;
    SELECT * INTO selected_link
    FROM tracking_links link
    WHERE link.id = link_value
      AND link.workspace_id = p_workspace_id
      AND link.project_id = p_project_id;
    IF NOT FOUND
       OR selected_link.market_id IS DISTINCT FROM market_value
       OR selected_link.campaign_id IS DISTINCT FROM campaign_value
       OR selected_link.risk_class <> 'white_general'
       OR selected_link.status <> 'active'
       OR selected_link.publication_job_id IS NULL THEN
        RAISE EXCEPTION 'white pilot tracking link lacks publication lineage';
    END IF;

    SELECT * INTO existing
    FROM white_pilot_profiles profile
    WHERE profile.project_id = p_project_id
    FOR UPDATE;
    IF FOUND THEN
        IF existing.id <> p_profile_id
           OR p_expected_version IS NULL
           OR existing.version <> p_expected_version THEN
            RAISE EXCEPTION 'white pilot profile version conflict';
        END IF;
        UPDATE white_pilot_profiles SET
            pilot_type = pilot_value,
            market_id = market_value,
            campaign_id = campaign_value,
            conversion_definition_id = definition_value,
            tracking_link_id = link_value,
            primary_event_type = event_value,
            allowed_adapters = adapters_value,
            optional_statuses = statuses_value,
            default_currency = currency_value,
            quality_feedback_enabled = COALESCE(
                (p_payload->>'quality_feedback_enabled')::BOOLEAN,
                FALSE
            ),
            deal_status_enabled = COALESCE(
                (p_payload->>'deal_status_enabled')::BOOLEAN,
                FALSE
            ),
            status = status_value,
            version = version + 1,
            updated_at = NOW()
        WHERE id = existing.id
        RETURNING * INTO changed;
    ELSE
        IF p_expected_version IS NOT NULL THEN
            RAISE EXCEPTION 'white pilot profile does not exist';
        END IF;
        INSERT INTO white_pilot_profiles (
            id, workspace_id, project_id, pilot_type, market_id,
            campaign_id, conversion_definition_id, tracking_link_id,
            primary_event_type, allowed_adapters, optional_statuses,
            default_currency, quality_feedback_enabled,
            deal_status_enabled, status, created_by_auth_user_id
        ) VALUES (
            p_profile_id, p_workspace_id, p_project_id, pilot_value,
            market_value, campaign_value, definition_value, link_value,
            event_value, adapters_value, statuses_value, currency_value,
            COALESCE(
                (p_payload->>'quality_feedback_enabled')::BOOLEAN,
                FALSE
            ),
            COALESCE(
                (p_payload->>'deal_status_enabled')::BOOLEAN,
                FALSE
            ),
            status_value, p_auth_user_id
        ) RETURNING * INTO changed;
    END IF;
    RETURN NEXT changed;
END
$function$;

CREATE OR REPLACE FUNCTION ingest_white_pilot_lead_v9(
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
    selected_profile white_pilot_profiles%ROWTYPE;
    selected_click click_events%ROWTYPE;
    selected_previous lead_events%ROWTYPE;
    adapter_value TEXT;
    event_value TEXT;
    status_value TEXT;
    click_value UUID;
    definition_value UUID;
    campaign_value UUID;
    supersedes_value UUID;
    normalized_payload JSONB;
BEGIN
    IF jsonb_typeof(p_payload) <> 'object'
       OR p_actor_type NOT IN ('user', 'adapter', 'system')
       OR char_length(btrim(p_actor_id)) NOT BETWEEN 1 AND 200 THEN
        RAISE EXCEPTION 'white pilot lead envelope is invalid';
    END IF;
    SELECT * INTO selected_profile
    FROM white_pilot_profiles profile
    WHERE profile.workspace_id = p_workspace_id
      AND profile.project_id = p_project_id
      AND profile.status IN ('canary', 'passed');
    IF NOT FOUND THEN
        RAISE EXCEPTION 'white pilot is not accepting leads';
    END IF;

    adapter_value := p_payload->>'adapter_type';
    event_value := p_payload->>'event_type';
    status_value := p_payload->>'status';
    click_value := NULLIF(p_payload->>'click_id', '')::UUID;
    definition_value := NULLIF(
        p_payload->>'definition_id',
        ''
    )::UUID;
    campaign_value := NULLIF(p_payload->>'campaign_id', '')::UUID;
    supersedes_value := NULLIF(p_payload->>'supersedes_id', '')::UUID;

    IF NOT (adapter_value = ANY(selected_profile.allowed_adapters))
       OR event_value <> selected_profile.primary_event_type
       OR (
            definition_value IS NOT NULL
            AND definition_value <> selected_profile.conversion_definition_id
       )
       OR (
            campaign_value IS NOT NULL
            AND campaign_value <> selected_profile.campaign_id
       ) THEN
        RAISE EXCEPTION 'white pilot lead does not match its profile';
    END IF;
    IF supersedes_value IS NULL THEN
        IF status_value <> 'received' THEN
            RAISE EXCEPTION 'white pilot primary lead must start as received';
        END IF;
    ELSE
        IF NOT (status_value = ANY(selected_profile.optional_statuses)) THEN
            RAISE EXCEPTION 'white pilot optional status is invalid';
        END IF;
        IF selected_profile.pilot_type = 'tourism'
           AND NOT selected_profile.quality_feedback_enabled THEN
            RAISE EXCEPTION 'tourism quality feedback is disabled';
        END IF;
        IF selected_profile.pilot_type = 'korea_auto'
           AND NOT selected_profile.deal_status_enabled THEN
            RAISE EXCEPTION 'korea auto deal status is disabled';
        END IF;
        SELECT * INTO selected_previous
        FROM lead_events lead
        WHERE lead.id = supersedes_value
          AND lead.workspace_id = p_workspace_id
          AND lead.project_id = p_project_id;
        IF NOT FOUND
           OR selected_previous.event_type <> selected_profile.primary_event_type
           OR selected_previous.campaign_id <> selected_profile.campaign_id THEN
            RAISE EXCEPTION 'white pilot lead lineage is invalid';
        END IF;
    END IF;

    IF click_value IS NOT NULL THEN
        SELECT * INTO selected_click
        FROM click_events click
        WHERE click.id = click_value
          AND click.workspace_id = p_workspace_id
          AND click.project_id = p_project_id
          AND click.tracking_link_id = selected_profile.tracking_link_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'white pilot click lineage is invalid';
        END IF;
    ELSIF adapter_value = 'tracked_landing' THEN
        RAISE EXCEPTION 'tracked landing lead requires a click';
    END IF;

    normalized_payload := p_payload || jsonb_build_object(
        'campaign_id', selected_profile.campaign_id,
        'definition_id', selected_profile.conversion_definition_id
    );
    RETURN QUERY
    SELECT * FROM ingest_lead_v7(
        p_lead_id,
        p_workspace_id,
        p_project_id,
        p_actor_type,
        p_actor_id,
        p_idempotency_key,
        normalized_payload
    );
END
$function$;

CREATE OR REPLACE FUNCTION record_backup_restore_rehearsal_v9(
    p_rehearsal_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_idempotency_key TEXT,
    p_payload JSONB
) RETURNS SETOF backup_restore_rehearsals
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing backup_restore_rehearsals%ROWTYPE;
    inserted backup_restore_rehearsals%ROWTYPE;
    verification_value JSONB;
    status_value TEXT;
BEGIN
    PERFORM assert_white_pilot_manager_v9(
        p_workspace_id,
        p_auth_user_id
    );
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(p_payload->'verification') <> 'object' THEN
        RAISE EXCEPTION 'backup rehearsal payload is invalid';
    END IF;
    SELECT * INTO existing
    FROM backup_restore_rehearsals rehearsal
    WHERE rehearsal.workspace_id = p_workspace_id
      AND rehearsal.idempotency_key = p_idempotency_key;
    IF FOUND THEN
        IF existing.id <> p_rehearsal_id THEN
            RAISE EXCEPTION 'backup rehearsal idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    verification_value := p_payload->'verification';
    status_value := p_payload->>'status';
    IF status_value = 'passed' AND NOT (
        COALESCE(
            (verification_value->>'artifact_checksum_verified')::BOOLEAN,
            FALSE
        )
        AND COALESCE(
            (verification_value->>'independent_restore_target')::BOOLEAN,
            FALSE
        )
        AND COALESCE(
            (verification_value->>'schema_version_verified')::BOOLEAN,
            FALSE
        )
        AND COALESCE(
            (verification_value->>'row_counts_verified')::BOOLEAN,
            FALSE
        )
        AND COALESCE(
            (verification_value->>'tenant_rls_verified')::BOOLEAN,
            FALSE
        )
        AND COALESCE(
            (verification_value->>'source_untouched')::BOOLEAN,
            FALSE
        )
    ) THEN
        RAISE EXCEPTION 'passed backup rehearsal lacks required evidence';
    END IF;
    INSERT INTO backup_restore_rehearsals (
        id, workspace_id, backup_reference, backup_sha256,
        source_schema_version, restored_schema_version,
        rpo_seconds, rto_seconds, verification, status,
        idempotency_key, started_at, completed_at,
        recorded_by_auth_user_id
    ) VALUES (
        p_rehearsal_id,
        p_workspace_id,
        p_payload->>'backup_reference',
        lower(p_payload->>'backup_sha256'),
        (p_payload->>'source_schema_version')::INTEGER,
        (p_payload->>'restored_schema_version')::INTEGER,
        (p_payload->>'rpo_seconds')::INTEGER,
        (p_payload->>'rto_seconds')::INTEGER,
        verification_value,
        status_value,
        p_idempotency_key,
        (p_payload->>'started_at')::TIMESTAMPTZ,
        (p_payload->>'completed_at')::TIMESTAMPTZ,
        p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION enhance_white_pilot_report_v9(
    p_report_id UUID
) RETURNS SETOF reports
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_report reports%ROWTYPE;
    selected_profile white_pilot_profiles%ROWTYPE;
    enhanced_report reports%ROWTYPE;
    total_value INTEGER := 0;
    attributed_value INTEGER := 0;
    unknown_value INTEGER := 0;
    coverage_value NUMERIC(7,6) := 0;
    status_value JSONB := '{}'::jsonb;
    spend_value JSONB := '{}'::jsonb;
    cpl_value JSONB := '{}'::jsonb;
    payload_value JSONB;
BEGIN
    SELECT * INTO selected_report
    FROM reports report
    WHERE report.id = p_report_id
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'report was not found';
    END IF;
    IF selected_report.status <> 'generated'
       OR selected_report.project_id IS NULL THEN
        RETURN NEXT selected_report;
        RETURN;
    END IF;
    SELECT * INTO selected_profile
    FROM white_pilot_profiles profile
    WHERE profile.workspace_id = selected_report.workspace_id
      AND profile.project_id = selected_report.project_id
      AND profile.status IN ('canary', 'passed');
    IF NOT FOUND THEN
        RETURN NEXT selected_report;
        RETURN;
    END IF;

    WITH roots AS (
        SELECT lead.*
        FROM lead_events lead
        WHERE lead.workspace_id = selected_report.workspace_id
          AND lead.project_id = selected_report.project_id
          AND lead.event_type = selected_profile.primary_event_type
          AND lead.supersedes_id IS NULL
          AND lead.occurred_at >= selected_report.period_start
          AND lead.occurred_at < selected_report.period_end
    ),
    latest AS (
        SELECT
            root.id,
            root.attribution_status,
            COALESCE(change.status, root.status) AS current_status
        FROM roots root
        LEFT JOIN LATERAL (
            SELECT candidate.status
            FROM lead_events candidate
            WHERE candidate.root_event_id = root.id
            ORDER BY candidate.received_at DESC, candidate.id DESC
            LIMIT 1
        ) change ON TRUE
    )
    SELECT
        (SELECT count(*)::INTEGER FROM latest),
        (
            SELECT count(*)::INTEGER
            FROM latest
            WHERE attribution_status = 'attributed'
        ),
        (
            SELECT count(*)::INTEGER
            FROM latest
            WHERE attribution_status = 'attribution_unknown'
        ),
        (
            SELECT COALESCE(
                jsonb_object_agg(grouped.current_status, grouped.total),
                '{}'::jsonb
            )
            FROM (
                SELECT current_status, count(*)::INTEGER AS total
                FROM latest
                GROUP BY current_status
            ) grouped
        )
    INTO total_value, attributed_value, unknown_value, status_value
    ;

    coverage_value := CASE
        WHEN total_value = 0 THEN 0
        ELSE round(attributed_value::NUMERIC / total_value, 6)
    END;
    spend_value := COALESCE(
        selected_report.payload #> '{spend,by_currency}',
        '{}'::jsonb
    );
    SELECT COALESCE(
        jsonb_object_agg(
            cost.key,
            CASE
                WHEN total_value = 0 THEN NULL
                ELSE round((cost.value::TEXT)::NUMERIC / total_value, 6)
            END
        ),
        '{}'::jsonb
    ) INTO cpl_value
    FROM jsonb_each(spend_value) cost;

    payload_value := selected_report.payload || jsonb_build_object(
        'direct_leads',
        jsonb_build_object(
            'primary_event_type', selected_profile.primary_event_type,
            'total', total_value,
            'attributed', attributed_value,
            'attribution_unknown', unknown_value,
            'coverage', coverage_value,
            'statuses', status_value
        )
    );
    payload_value := jsonb_set(
        payload_value,
        '{economics,cost_per_lead_by_currency}',
        cpl_value,
        TRUE
    );
    payload_value := jsonb_set(
        payload_value,
        '{quality,direct_lead_coverage}',
        to_jsonb(coverage_value),
        TRUE
    );
    payload_value := jsonb_set(
        payload_value,
        '{quality,direct_lead_attribution_unknown}',
        to_jsonb(unknown_value),
        TRUE
    );

    UPDATE reports SET
        payload = payload_value,
        missing_events = CASE
            WHEN unknown_value > 0
             AND NOT (missing_events ? 'direct_lead_attribution')
            THEN missing_events || '["direct_lead_attribution"]'::jsonb
            ELSE missing_events
        END,
        version = version + 1,
        updated_at = NOW()
    WHERE id = selected_report.id
    RETURNING * INTO enhanced_report;
    RETURN NEXT enhanced_report;
END
$function$;

CREATE OR REPLACE FUNCTION evaluate_white_pilot_v9(
    p_run_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_idempotency_key TEXT
) RETURNS SETOF white_pilot_canary_runs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_profile white_pilot_profiles%ROWTYPE;
    existing white_pilot_canary_runs%ROWTYPE;
    inserted white_pilot_canary_runs%ROWTYPE;
    post_value UUID;
    lead_value UUID;
    daily_value UUID;
    weekly_value UUID;
    rehearsal_value UUID;
    total_value INTEGER := 0;
    attributed_value INTEGER := 0;
    unknown_value INTEGER := 0;
    cost_events_value INTEGER := 0;
    coverage_value NUMERIC(7,6) := 0;
    costs_value JSONB := '{}'::jsonb;
    cpl_value JSONB := '{}'::jsonb;
    checks_value JSONB;
    passed_value BOOLEAN;
    started_value TIMESTAMPTZ := clock_timestamp();
BEGIN
    PERFORM assert_white_pilot_manager_v9(
        p_workspace_id,
        p_auth_user_id
    );
    SELECT * INTO existing
    FROM white_pilot_canary_runs run
    WHERE run.workspace_id = p_workspace_id
      AND run.idempotency_key = p_idempotency_key
      AND run.profile_id = (
          SELECT profile.id
          FROM white_pilot_profiles profile
          WHERE profile.project_id = p_project_id
            AND profile.workspace_id = p_workspace_id
      );
    IF FOUND THEN
        IF existing.id <> p_run_id THEN
            RAISE EXCEPTION 'white pilot canary idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    SELECT * INTO selected_profile
    FROM white_pilot_profiles profile
    WHERE profile.workspace_id = p_workspace_id
      AND profile.project_id = p_project_id
      AND profile.status = 'canary';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'white pilot is not in canary state';
    END IF;

    SELECT post.id INTO post_value
    FROM tracking_links link
    JOIN platform_posts post
      ON post.publication_job_id = link.publication_job_id
     AND post.workspace_id = link.workspace_id
    WHERE link.id = selected_profile.tracking_link_id
      AND post.status = 'published'
      AND char_length(btrim(post.external_post_id)) > 0
    ORDER BY post.confirmed_at DESC
    LIMIT 1;

    WITH roots AS (
        SELECT lead.*
        FROM lead_events lead
        WHERE lead.workspace_id = p_workspace_id
          AND lead.project_id = p_project_id
          AND lead.campaign_id = selected_profile.campaign_id
          AND lead.event_type = selected_profile.primary_event_type
          AND lead.supersedes_id IS NULL
          AND lead.created_at >= selected_profile.created_at
    )
    SELECT
        count(*)::INTEGER,
        count(*) FILTER (
            WHERE root.attribution_status = 'attributed'
        )::INTEGER,
        count(*) FILTER (
            WHERE root.attribution_status = 'attribution_unknown'
        )::INTEGER,
        (
            array_agg(root.id ORDER BY root.created_at DESC)
                FILTER (
                    WHERE root.attribution_status = 'attributed'
                      AND EXISTS (
                          SELECT 1 FROM click_events click
                          WHERE click.id = root.click_id
                            AND click.tracking_link_id =
                                selected_profile.tracking_link_id
                      )
                )
        )[1]
    INTO total_value, attributed_value, unknown_value, lead_value
    FROM roots root;
    coverage_value := CASE
        WHEN total_value = 0 THEN 0
        ELSE round(attributed_value::NUMERIC / total_value, 6)
    END;

    SELECT report.id INTO daily_value
    FROM reports report
    WHERE report.workspace_id = p_workspace_id
      AND report.project_id = p_project_id
      AND report.report_type = 'daily'
      AND report.status = 'generated'
      AND report.generated_at >= selected_profile.created_at
      AND report.payload ? 'direct_leads'
    ORDER BY report.generated_at DESC
    LIMIT 1;
    SELECT report.id INTO weekly_value
    FROM reports report
    WHERE report.workspace_id = p_workspace_id
      AND report.project_id = p_project_id
      AND report.report_type = 'weekly'
      AND report.status = 'generated'
      AND report.generated_at >= selected_profile.created_at
      AND report.payload ? 'direct_leads'
    ORDER BY report.generated_at DESC
    LIMIT 1;
    SELECT rehearsal.id INTO rehearsal_value
    FROM backup_restore_rehearsals rehearsal
    WHERE rehearsal.workspace_id = p_workspace_id
      AND rehearsal.status = 'passed'
      AND rehearsal.completed_at >= selected_profile.created_at
    ORDER BY rehearsal.completed_at DESC
    LIMIT 1;

    SELECT
        count(*)::INTEGER,
        COALESCE(
            jsonb_object_agg(cost.currency, cost.total),
            '{}'::jsonb
        )
    INTO cost_events_value, costs_value
    FROM (
        SELECT
            COALESCE(event.base_currency, event.currency) AS currency,
            sum(
                CASE
                    WHEN event.status = 'credited'
                        THEN -COALESCE(event.base_amount, event.amount)
                    ELSE COALESCE(event.base_amount, event.amount)
                END
            ) AS total
        FROM cost_events event
        WHERE event.workspace_id = p_workspace_id
          AND event.project_id = p_project_id
          AND event.event_kind = 'source'
          AND event.status IN ('incurred', 'credited')
          AND event.created_at >= selected_profile.created_at
        GROUP BY COALESCE(event.base_currency, event.currency)
    ) cost;
    SELECT COALESCE(
        jsonb_object_agg(
            cost.key,
            CASE
                WHEN total_value = 0 THEN NULL
                ELSE round((cost.value::TEXT)::NUMERIC / total_value, 6)
            END
        ),
        '{}'::jsonb
    ) INTO cpl_value
    FROM jsonb_each(costs_value) cost;

    checks_value := jsonb_build_object(
        'project_market_campaign', EXISTS (
            SELECT 1
            FROM projects project
            JOIN markets market
              ON market.id = selected_profile.market_id
             AND market.project_id = project.id
            JOIN campaigns campaign
              ON campaign.id = selected_profile.campaign_id
             AND campaign.project_id = project.id
             AND campaign.market_id = market.id
            WHERE project.id = p_project_id
              AND project.workspace_id = p_workspace_id
              AND project.status = 'active'
              AND market.status = 'active'
              AND campaign.status = 'active'
        ),
        'content_publication_lead',
            post_value IS NOT NULL AND lead_value IS NOT NULL,
        'attribution_coverage_reported',
            total_value > 0
            AND total_value = attributed_value + unknown_value,
        'daily_report', daily_value IS NOT NULL,
        'weekly_report', weekly_value IS NOT NULL,
        'costs_and_cost_per_lead',
            cost_events_value > 0 AND cpl_value <> '{}'::jsonb,
        'backup_restore_rehearsal', rehearsal_value IS NOT NULL
    );
    passed_value := NOT EXISTS (
        SELECT 1
        FROM jsonb_each_text(checks_value) check_item
        WHERE check_item.value <> 'true'
    );

    INSERT INTO white_pilot_canary_runs (
        id, workspace_id, project_id, profile_id, status, checks,
        total_leads, attributed_leads, attribution_unknown,
        attribution_coverage, costs_by_currency,
        cost_per_lead_by_currency, publication_post_id,
        attributed_lead_id, daily_report_id, weekly_report_id,
        backup_rehearsal_id, idempotency_key, started_at,
        completed_at, generated_by_auth_user_id
    ) VALUES (
        p_run_id, p_workspace_id, p_project_id, selected_profile.id,
        CASE WHEN passed_value THEN 'passed' ELSE 'failed' END,
        checks_value, total_value, attributed_value, unknown_value,
        coverage_value, costs_value, cpl_value, post_value, lead_value,
        daily_value, weekly_value, rehearsal_value, p_idempotency_key,
        started_value, clock_timestamp(), p_auth_user_id
    ) RETURNING * INTO inserted;
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION get_white_pilot_program_gate_v9(
    p_workspace_id UUID,
    p_auth_user_id UUID
) RETURNS TABLE (gate JSONB)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    tourism_passed BOOLEAN;
    auto_passed BOOLEAN;
    profile_count INTEGER;
BEGIN
    PERFORM assert_white_pilot_manager_v9(
        p_workspace_id,
        p_auth_user_id
    );
    SELECT
        count(*)::INTEGER,
        COALESCE(bool_or(
            profile.pilot_type = 'tourism'
            AND latest.status = 'passed'
        ), FALSE),
        COALESCE(bool_or(
            profile.pilot_type = 'korea_auto'
            AND latest.status = 'passed'
        ), FALSE)
    INTO profile_count, tourism_passed, auto_passed
    FROM white_pilot_profiles profile
    LEFT JOIN LATERAL (
        SELECT run.status
        FROM white_pilot_canary_runs run
        WHERE run.profile_id = profile.id
          AND run.workspace_id = profile.workspace_id
        ORDER BY run.completed_at DESC, run.id DESC
        LIMIT 1
    ) latest ON TRUE
    WHERE profile.workspace_id = p_workspace_id;

    RETURN QUERY SELECT jsonb_build_object(
        'workspace_id', p_workspace_id,
        'profile_count', profile_count,
        'tourism_canary_passed', tourism_passed,
        'korea_auto_canary_passed', auto_passed,
        'two_end_to_end_canaries',
            tourism_passed AND auto_passed AND profile_count >= 2,
        'evaluated_at', NOW()
    );
END
$function$;

ALTER TABLE white_pilot_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE white_pilot_profiles FORCE ROW LEVEL SECURITY;
ALTER TABLE backup_restore_rehearsals ENABLE ROW LEVEL SECURITY;
ALTER TABLE backup_restore_rehearsals FORCE ROW LEVEL SECURITY;
ALTER TABLE white_pilot_canary_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE white_pilot_canary_runs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS white_pilot_profiles_member_select
    ON white_pilot_profiles;
CREATE POLICY white_pilot_profiles_member_select
ON white_pilot_profiles FOR SELECT TO authenticated
USING (
    EXISTS (
        SELECT 1 FROM workspace_members member
        WHERE member.workspace_id = white_pilot_profiles.workspace_id
          AND member.auth_user_id = NULLIF(
              current_setting('request.jwt.claim.sub', TRUE),
              ''
          )::UUID
          AND member.status = 'active'
    )
);
DROP POLICY IF EXISTS backup_restore_rehearsals_manager_select
    ON backup_restore_rehearsals;
CREATE POLICY backup_restore_rehearsals_manager_select
ON backup_restore_rehearsals FOR SELECT TO authenticated
USING (
    EXISTS (
        SELECT 1 FROM workspace_members member
        WHERE member.workspace_id = backup_restore_rehearsals.workspace_id
          AND member.auth_user_id = NULLIF(
              current_setting('request.jwt.claim.sub', TRUE),
              ''
          )::UUID
          AND member.status = 'active'
          AND member.role_key IN ('owner', 'admin')
    )
);
DROP POLICY IF EXISTS white_pilot_canary_runs_member_select
    ON white_pilot_canary_runs;
CREATE POLICY white_pilot_canary_runs_member_select
ON white_pilot_canary_runs FOR SELECT TO authenticated
USING (
    EXISTS (
        SELECT 1 FROM workspace_members member
        WHERE member.workspace_id = white_pilot_canary_runs.workspace_id
          AND member.auth_user_id = NULLIF(
              current_setting('request.jwt.claim.sub', TRUE),
              ''
          )::UUID
          AND member.status = 'active'
    )
);

DROP POLICY IF EXISTS white_pilot_profiles_service_all
    ON white_pilot_profiles;
CREATE POLICY white_pilot_profiles_service_all
ON white_pilot_profiles FOR ALL TO service_role
USING (TRUE) WITH CHECK (TRUE);
DROP POLICY IF EXISTS backup_restore_rehearsals_service_all
    ON backup_restore_rehearsals;
CREATE POLICY backup_restore_rehearsals_service_all
ON backup_restore_rehearsals FOR ALL TO service_role
USING (TRUE) WITH CHECK (TRUE);
DROP POLICY IF EXISTS white_pilot_canary_runs_service_all
    ON white_pilot_canary_runs;
CREATE POLICY white_pilot_canary_runs_service_all
ON white_pilot_canary_runs FOR ALL TO service_role
USING (TRUE) WITH CHECK (TRUE);

REVOKE ALL ON TABLE white_pilot_profiles, backup_restore_rehearsals,
    white_pilot_canary_runs FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION prevent_white_pilot_evidence_mutation_v9()
    FROM PUBLIC;
REVOKE ALL ON FUNCTION assert_white_pilot_manager_v9(UUID, UUID)
    FROM PUBLIC;
REVOKE ALL ON FUNCTION configure_white_pilot_v9(
    UUID, UUID, UUID, UUID, INTEGER, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION ingest_white_pilot_lead_v9(
    UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_backup_restore_rehearsal_v9(
    UUID, UUID, UUID, TEXT, JSONB
) FROM PUBLIC;
REVOKE ALL ON FUNCTION enhance_white_pilot_report_v9(UUID)
    FROM PUBLIC;
REVOKE ALL ON FUNCTION evaluate_white_pilot_v9(
    UUID, UUID, UUID, UUID, TEXT
) FROM PUBLIC;
REVOKE ALL ON FUNCTION get_white_pilot_program_gate_v9(UUID, UUID)
    FROM PUBLIC;

DO $grants$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT SELECT ON white_pilot_profiles, backup_restore_rehearsals,
            white_pilot_canary_runs TO authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION assert_white_pilot_manager_v9(UUID, UUID)
            TO service_role;
        GRANT EXECUTE ON FUNCTION configure_white_pilot_v9(
            UUID, UUID, UUID, UUID, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION ingest_white_pilot_lead_v9(
            UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_backup_restore_rehearsal_v9(
            UUID, UUID, UUID, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION enhance_white_pilot_report_v9(UUID)
            TO service_role;
        GRANT EXECUTE ON FUNCTION evaluate_white_pilot_v9(
            UUID, UUID, UUID, UUID, TEXT
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION get_white_pilot_program_gate_v9(UUID, UUID)
            TO service_role;
        GRANT ALL ON white_pilot_profiles, backup_restore_rehearsals,
            white_pilot_canary_runs TO service_role;
        GRANT EXECUTE ON FUNCTION configure_white_pilot_v9(
            UUID, UUID, UUID, UUID, INTEGER, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION ingest_white_pilot_lead_v9(
            UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION record_backup_restore_rehearsal_v9(
            UUID, UUID, UUID, TEXT, JSONB
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION enhance_white_pilot_report_v9(UUID)
            TO service_role;
        GRANT EXECUTE ON FUNCTION evaluate_white_pilot_v9(
            UUID, UUID, UUID, UUID, TEXT
        ) TO service_role;
        GRANT EXECUTE ON FUNCTION get_white_pilot_program_gate_v9(UUID, UUID)
            TO service_role;
    END IF;
END
$grants$;

COMMIT;
