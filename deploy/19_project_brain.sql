-- Additive Project Brain и ограниченное ночное обучение Phase 4.
-- Требует миграции 16–18. Legacy kb_entries остаётся без изменений.
BEGIN;

CREATE TABLE IF NOT EXISTS workspace_learning_settings (
    workspace_id UUID PRIMARY KEY REFERENCES workspaces(id) ON DELETE CASCADE,
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    schedule_time TIME NOT NULL DEFAULT TIME '03:00:00',
    timezone VARCHAR(100) NOT NULL DEFAULT 'Europe/Moscow',
    max_seconds INTEGER NOT NULL DEFAULT 3600,
    max_cost_minor BIGINT NOT NULL,
    currency CHAR(3) NOT NULL DEFAULT 'USD',
    digest_min_changes INTEGER NOT NULL DEFAULT 1,
    updated_by_auth_user_id UUID NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (char_length(btrim(timezone)) BETWEEN 1 AND 100),
    CHECK (max_seconds BETWEEN 1 AND 3600),
    CHECK (max_cost_minor BETWEEN 1 AND 100000000),
    CHECK (currency ~ '^[A-Z]{3}$'),
    CHECK (digest_min_changes BETWEEN 1 AND 100)
);

CREATE TABLE IF NOT EXISTS knowledge_sources (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    source_type VARCHAR(40) NOT NULL,
    source_reference VARCHAR(2000) NOT NULL,
    title VARCHAR(300) NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    content_hash VARCHAR(64) NOT NULL,
    captured_at TIMESTAMPTZ NOT NULL,
    valid_from TIMESTAMPTZ,
    expires_at TIMESTAMPTZ,
    created_by_type VARCHAR(20) NOT NULL,
    created_by_id VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (source_type IN (
        'official_api', 'official_page', 'user_input', 'internal_metric',
        'experiment', 'import', 'connector', 'other'
    )),
    CHECK (char_length(btrim(source_reference)) BETWEEN 1 AND 2000),
    CHECK (char_length(btrim(title)) BETWEEN 1 AND 300),
    CHECK (jsonb_typeof(metadata) = 'object'),
    CHECK (content_hash ~ '^[0-9a-f]{32}([0-9a-f]{32})?$'),
    CHECK (expires_at IS NULL OR expires_at > captured_at),
    CHECK (created_by_type IN ('user', 'system', 'connector', 'experiment')),
    CHECK (char_length(btrim(created_by_id)) BETWEEN 1 AND 200)
);

CREATE TABLE IF NOT EXISTS knowledge_items (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    source_id UUID NOT NULL,
    scope VARCHAR(20) NOT NULL,
    scope_ref VARCHAR(300),
    knowledge_type VARCHAR(30) NOT NULL,
    title VARCHAR(300) NOT NULL,
    normalized_content TEXT NOT NULL,
    content_hash VARCHAR(64) NOT NULL,
    captured_at TIMESTAMPTZ NOT NULL,
    valid_from TIMESTAMPTZ,
    expires_at TIMESTAMPTZ,
    review_at TIMESTAMPTZ,
    confidence NUMERIC(4,3) NOT NULL,
    status VARCHAR(20) NOT NULL,
    language VARCHAR(20) NOT NULL DEFAULT 'und',
    geo VARCHAR(20),
    tags TEXT[] NOT NULL DEFAULT '{}'::TEXT[],
    related_entities JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by_type VARCHAR(20) NOT NULL,
    created_by_id VARCHAR(200) NOT NULL,
    approved_by_auth_user_id UUID,
    supersedes_id UUID,
    contradiction_group UUID,
    policy_critical BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (source_id, workspace_id)
        REFERENCES knowledge_sources(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (supersedes_id, workspace_id)
        REFERENCES knowledge_items(id, workspace_id) ON DELETE RESTRICT,
    CHECK (scope IN (
        'GLOBAL', 'NICHE', 'WORKSPACE', 'PROJECT', 'MARKET', 'CAMPAIGN',
        'PLATFORM', 'SOURCE', 'ACCOUNT'
    )),
    CHECK (
        scope NOT IN ('PROJECT', 'MARKET', 'CAMPAIGN', 'SOURCE', 'ACCOUNT')
        OR project_id IS NOT NULL
    ),
    CHECK (knowledge_type IN (
        'FACT', 'RULE', 'HYPOTHESIS', 'OBSERVATION', 'DECISION', 'FAILURE',
        'PATTERN', 'PLAYBOOK', 'TERM', 'CLAIM_EVIDENCE'
    )),
    CHECK (char_length(btrim(title)) BETWEEN 1 AND 300),
    CHECK (char_length(btrim(normalized_content)) BETWEEN 1 AND 50000),
    CHECK (content_hash ~ '^[0-9a-f]{32}([0-9a-f]{32})?$'),
    CHECK (expires_at IS NULL OR expires_at > captured_at),
    CHECK (review_at IS NULL OR review_at >= captured_at),
    CHECK (confidence BETWEEN 0 AND 1),
    CHECK (status IN ('candidate', 'active', 'verified', 'rejected')),
    CHECK (language ~ '^[A-Za-z]{2,3}([_-][A-Za-z0-9]{2,8})?$|^und$'),
    CHECK (geo IS NULL OR geo ~ '^[A-Za-z0-9_-]{2,20}$'),
    CHECK (array_position(tags, NULL) IS NULL AND cardinality(tags) <= 50),
    CHECK (jsonb_typeof(related_entities) = 'object'),
    CHECK (created_by_type IN ('user', 'system', 'connector', 'experiment')),
    CHECK (char_length(btrim(created_by_id)) BETWEEN 1 AND 200),
    CHECK (
        NOT policy_critical
        OR status = 'candidate'
        OR approved_by_auth_user_id IS NOT NULL
    ),
    CHECK (supersedes_id IS NULL OR supersedes_id <> id)
);

CREATE TABLE IF NOT EXISTS knowledge_relations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    from_item_id UUID NOT NULL,
    to_item_id UUID NOT NULL,
    relation_type VARCHAR(30) NOT NULL,
    explanation VARCHAR(2000),
    created_by_type VARCHAR(20) NOT NULL,
    created_by_id VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (workspace_id, from_item_id, to_item_id, relation_type),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (from_item_id, workspace_id)
        REFERENCES knowledge_items(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (to_item_id, workspace_id)
        REFERENCES knowledge_items(id, workspace_id) ON DELETE RESTRICT,
    CHECK (from_item_id <> to_item_id),
    CHECK (relation_type IN (
        'supports', 'contradicts', 'derived_from', 'supersedes', 'related_to'
    )),
    CHECK (
        explanation IS NULL
        OR char_length(btrim(explanation)) BETWEEN 1 AND 2000
    ),
    CHECK (created_by_type IN ('user', 'system', 'connector', 'experiment')),
    CHECK (char_length(btrim(created_by_id)) BETWEEN 1 AND 200)
);

CREATE TABLE IF NOT EXISTS knowledge_conflicts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    contradiction_group UUID NOT NULL,
    item_a_id UUID NOT NULL,
    item_b_id UUID NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'open',
    explanation VARCHAR(2000) NOT NULL,
    resolution_item_id UUID,
    resolved_by_auth_user_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at TIMESTAMPTZ,
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (item_a_id, workspace_id)
        REFERENCES knowledge_items(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (item_b_id, workspace_id)
        REFERENCES knowledge_items(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (resolution_item_id, workspace_id)
        REFERENCES knowledge_items(id, workspace_id) ON DELETE RESTRICT,
    CHECK (item_a_id <> item_b_id),
    CHECK (status IN ('open', 'resolved', 'dismissed')),
    CHECK (char_length(btrim(explanation)) BETWEEN 1 AND 2000),
    CHECK (
        (status = 'open' AND resolved_at IS NULL)
        OR (status <> 'open' AND resolved_at IS NOT NULL)
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_knowledge_conflict_pair
    ON knowledge_conflicts (
        workspace_id,
        contradiction_group,
        LEAST(item_a_id, item_b_id),
        GREATEST(item_a_id, item_b_id)
    );

CREATE TABLE IF NOT EXISTS knowledge_snapshots (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    snapshot_type VARCHAR(30) NOT NULL,
    version INTEGER NOT NULL,
    title VARCHAR(300) NOT NULL,
    snapshot JSONB NOT NULL,
    knowledge_item_ids UUID[] NOT NULL DEFAULT '{}'::UUID[],
    created_by_auth_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (project_id, snapshot_type, version),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (snapshot_type IN ('niche_passport', 'project_brain')),
    CHECK (version > 0),
    CHECK (char_length(btrim(title)) BETWEEN 1 AND 300),
    CHECK (jsonb_typeof(snapshot) = 'object'),
    CHECK (array_position(knowledge_item_ids, NULL) IS NULL)
);

CREATE TABLE IF NOT EXISTS learning_runs (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID,
    job_id UUID NOT NULL,
    run_kind VARCHAR(20) NOT NULL,
    scheduled_local_date DATE,
    status VARCHAR(20) NOT NULL DEFAULT 'scheduled',
    scheduled_for TIMESTAMPTZ NOT NULL,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    worker_id VARCHAR(200),
    time_cap_seconds INTEGER NOT NULL,
    elapsed_seconds INTEGER,
    cost_cap_minor BIGINT NOT NULL,
    spent_minor BIGINT NOT NULL DEFAULT 0,
    currency CHAR(3) NOT NULL,
    significant_changes INTEGER NOT NULL DEFAULT 0,
    digest JSONB,
    error_summary VARCHAR(2000),
    created_by_type VARCHAR(20) NOT NULL,
    created_by_id VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (id, workspace_id),
    UNIQUE (job_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (job_id, workspace_id)
        REFERENCES jobs(id, workspace_id) ON DELETE RESTRICT,
    CHECK (run_kind IN ('nightly', 'manual')),
    CHECK (status IN ('scheduled', 'running', 'succeeded', 'failed', 'cancelled')),
    CHECK (time_cap_seconds BETWEEN 1 AND 3600),
    CHECK (
        elapsed_seconds IS NULL
        OR elapsed_seconds BETWEEN 0 AND time_cap_seconds
    ),
    CHECK (cost_cap_minor BETWEEN 1 AND 100000000),
    CHECK (spent_minor BETWEEN 0 AND cost_cap_minor),
    CHECK (currency ~ '^[A-Z]{3}$'),
    CHECK (significant_changes >= 0),
    CHECK (digest IS NULL OR jsonb_typeof(digest) = 'object'),
    CHECK (
        significant_changes = 0
        OR digest IS NOT NULL
    ),
    CHECK (
        (status = 'scheduled' AND started_at IS NULL AND completed_at IS NULL)
        OR (status = 'running' AND started_at IS NOT NULL AND completed_at IS NULL)
        OR (
            status IN ('succeeded', 'failed', 'cancelled')
            AND completed_at IS NOT NULL
        )
    ),
    CHECK (created_by_type IN ('user', 'system')),
    CHECK (char_length(btrim(created_by_id)) BETWEEN 1 AND 200)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_learning_runs_nightly_date
    ON learning_runs (workspace_id, run_kind, scheduled_local_date)
    WHERE run_kind = 'nightly';

CREATE TABLE IF NOT EXISTS research_queue (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    run_id UUID NOT NULL,
    project_id UUID,
    priority SMALLINT NOT NULL,
    topic VARCHAR(500) NOT NULL,
    dedupe_key VARCHAR(200) NOT NULL,
    source_type VARCHAR(40) NOT NULL,
    source_reference VARCHAR(2000),
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    estimated_cost_minor BIGINT NOT NULL DEFAULT 0,
    actual_cost_minor BIGINT NOT NULL DEFAULT 0,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    result_summary VARCHAR(2000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    UNIQUE (run_id, dedupe_key),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (run_id, workspace_id)
        REFERENCES learning_runs(id, workspace_id) ON DELETE CASCADE,
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    CHECK (priority BETWEEN 1 AND 6),
    CHECK (char_length(btrim(topic)) BETWEEN 1 AND 500),
    CHECK (
        char_length(dedupe_key) BETWEEN 8 AND 200
        AND dedupe_key ~ '^[A-Za-z0-9._:-]+$'
    ),
    CHECK (source_type ~ '^[a-z][a-z0-9_.-]{1,39}$'),
    CHECK (
        source_reference IS NULL
        OR char_length(btrim(source_reference)) BETWEEN 1 AND 2000
    ),
    CHECK (status IN ('pending', 'succeeded', 'skipped', 'failed')),
    CHECK (estimated_cost_minor >= 0 AND actual_cost_minor >= 0),
    CHECK (jsonb_typeof(metadata) = 'object'),
    CHECK (
        (status = 'pending' AND completed_at IS NULL)
        OR (status <> 'pending' AND completed_at IS NOT NULL)
    )
);

CREATE TABLE IF NOT EXISTS experiment_learning_events (
    id UUID PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID NOT NULL,
    experiment_reference VARCHAR(300) NOT NULL,
    hypothesis TEXT NOT NULL,
    control_definition JSONB NOT NULL,
    variants JSONB NOT NULL,
    changed_variable VARCHAR(200) NOT NULL,
    sample_size INTEGER NOT NULL,
    social_metrics JSONB NOT NULL,
    conversion_metrics JSONB NOT NULL,
    cost_minor BIGINT NOT NULL DEFAULT 0,
    cost_currency CHAR(3) NOT NULL DEFAULT 'USD',
    confirmed_result BOOLEAN NOT NULL DEFAULT FALSE,
    conclusion TEXT NOT NULL,
    outcome VARCHAR(20) NOT NULL,
    limitations TEXT[] NOT NULL DEFAULT '{}'::TEXT[],
    confidence NUMERIC(4,3) NOT NULL,
    decision TEXT NOT NULL,
    knowledge_item_id UUID NOT NULL,
    recorded_by_auth_user_id UUID NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (workspace_id, project_id, experiment_reference),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (project_id, workspace_id)
        REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
    FOREIGN KEY (knowledge_item_id, workspace_id)
        REFERENCES knowledge_items(id, workspace_id) ON DELETE RESTRICT,
    CHECK (char_length(btrim(experiment_reference)) BETWEEN 1 AND 300),
    CHECK (char_length(btrim(hypothesis)) BETWEEN 1 AND 10000),
    CHECK (jsonb_typeof(control_definition) = 'object'),
    CHECK (jsonb_typeof(variants) IN ('array', 'object')),
    CHECK (char_length(btrim(changed_variable)) BETWEEN 1 AND 200),
    CHECK (sample_size >= 0),
    CHECK (jsonb_typeof(social_metrics) = 'object'),
    CHECK (jsonb_typeof(conversion_metrics) = 'object'),
    CHECK (cost_minor >= 0),
    CHECK (cost_currency ~ '^[A-Z]{3}$'),
    CHECK (char_length(btrim(conclusion)) BETWEEN 1 AND 20000),
    CHECK (outcome IN ('winner', 'loser', 'inconclusive', 'failure')),
    CHECK (
        array_position(limitations, NULL) IS NULL
        AND cardinality(limitations) <= 100
    ),
    CHECK (confidence BETWEEN 0 AND 1),
    CHECK (char_length(btrim(decision)) BETWEEN 1 AND 2000)
);

CREATE INDEX IF NOT EXISTS idx_knowledge_items_retrieval
    ON knowledge_items (
        workspace_id, project_id, status, scope, confidence DESC, captured_at DESC
    );
CREATE INDEX IF NOT EXISTS idx_knowledge_items_review
    ON knowledge_items (workspace_id, review_at, expires_at)
    WHERE status IN ('active', 'verified');
CREATE INDEX IF NOT EXISTS idx_knowledge_items_contradiction
    ON knowledge_items (workspace_id, contradiction_group)
    WHERE contradiction_group IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_knowledge_sources_project
    ON knowledge_sources (workspace_id, project_id, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_snapshots_project
    ON knowledge_snapshots (workspace_id, project_id, snapshot_type, version DESC);
CREATE INDEX IF NOT EXISTS idx_learning_runs_workspace
    ON learning_runs (workspace_id, scheduled_for DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_research_queue_run
    ON research_queue (workspace_id, run_id, status, priority, created_at);

CREATE OR REPLACE FUNCTION prevent_project_brain_history_mutation_v4()
RETURNS TRIGGER LANGUAGE plpgsql AS $function$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END
$function$;

DO $append_only$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'knowledge_sources', 'knowledge_items', 'knowledge_relations',
        'knowledge_snapshots', 'experiment_learning_events'
    ] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS %I ON %I',
            table_name || '_append_only_v4', table_name);
        EXECUTE format(
            'CREATE TRIGGER %I BEFORE UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION prevent_project_brain_history_mutation_v4()',
            table_name || '_append_only_v4', table_name
        );
    END LOOP;
END
$append_only$;

CREATE OR REPLACE FUNCTION assert_workspace_read_access_v4(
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
    ) THEN
        RAISE EXCEPTION 'workspace read access denied';
    END IF;
END
$function$;

CREATE OR REPLACE FUNCTION record_knowledge_item_v4(
    p_item_id UUID,
    p_source_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF knowledge_items
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    source_payload JSONB;
    source_type_value TEXT;
    source_reference_value TEXT;
    source_title_value TEXT;
    source_hash_value TEXT;
    scope_value TEXT;
    type_value TEXT;
    status_value TEXT;
    title_value TEXT;
    content_value TEXT;
    content_hash_value TEXT;
    captured_value TIMESTAMPTZ;
    valid_from_value TIMESTAMPTZ;
    expires_value TIMESTAMPTZ;
    review_value TIMESTAMPTZ;
    confidence_value NUMERIC;
    language_value TEXT;
    geo_value TEXT;
    tags_value TEXT[];
    related_value JSONB;
    contradiction_value UUID;
    supersedes_value UUID;
    policy_critical_value BOOLEAN;
    inserted knowledge_items%ROWTYPE;
    conflicting knowledge_items%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'knowledge payload must be an object';
    END IF;
    IF p_project_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id AND workspace_id = p_workspace_id
    ) THEN
        RAISE EXCEPTION 'project not found';
    END IF;

    source_payload := COALESCE(p_payload->'source', '{}'::jsonb);
    IF jsonb_typeof(source_payload) <> 'object' THEN
        RAISE EXCEPTION 'knowledge source must be an object';
    END IF;
    source_type_value := lower(COALESCE(source_payload->>'source_type', ''));
    source_reference_value := btrim(COALESCE(source_payload->>'source_reference', ''));
    source_title_value := btrim(COALESCE(source_payload->>'title', ''));
    source_hash_value := lower(COALESCE(
        NULLIF(source_payload->>'content_hash', ''),
        md5(source_reference_value || source_payload::TEXT)
    ));

    scope_value := upper(COALESCE(p_payload->>'scope', ''));
    type_value := upper(COALESCE(p_payload->>'knowledge_type', ''));
    status_value := lower(COALESCE(p_payload->>'status', 'candidate'));
    title_value := btrim(COALESCE(p_payload->>'title', ''));
    content_value := btrim(COALESCE(p_payload->>'normalized_content', ''));
    content_hash_value := lower(COALESCE(
        NULLIF(p_payload->>'content_hash', ''),
        md5(content_value)
    ));
    captured_value := COALESCE(
        NULLIF(p_payload->>'captured_at', '')::TIMESTAMPTZ,
        NOW()
    );
    valid_from_value := NULLIF(p_payload->>'valid_from', '')::TIMESTAMPTZ;
    expires_value := NULLIF(p_payload->>'expires_at', '')::TIMESTAMPTZ;
    review_value := NULLIF(p_payload->>'review_at', '')::TIMESTAMPTZ;
    confidence_value := COALESCE((p_payload->>'confidence')::NUMERIC, 0);
    language_value := COALESCE(NULLIF(p_payload->>'language', ''), 'und');
    geo_value := NULLIF(p_payload->>'geo', '');
    related_value := COALESCE(p_payload->'related_entities', '{}'::jsonb);
    policy_critical_value := COALESCE(
        (p_payload->>'policy_critical')::BOOLEAN,
        FALSE
    );
    contradiction_value := NULLIF(
        p_payload->>'contradiction_group', ''
    )::UUID;
    supersedes_value := NULLIF(p_payload->>'supersedes_id', '')::UUID;

    IF jsonb_typeof(COALESCE(p_payload->'tags', '[]'::jsonb)) <> 'array'
       OR jsonb_typeof(related_value) <> 'object' THEN
        RAISE EXCEPTION 'knowledge tags or related entities are invalid';
    END IF;
    tags_value := ARRAY(
        SELECT value
        FROM jsonb_array_elements_text(COALESCE(p_payload->'tags', '[]'::jsonb))
            AS value
    );
    IF status_value NOT IN ('candidate', 'active') THEN
        RAISE EXCEPTION 'new knowledge status is invalid';
    END IF;
    IF policy_critical_value THEN
        status_value := 'candidate';
    END IF;

    INSERT INTO knowledge_sources (
        id, workspace_id, project_id, source_type, source_reference, title,
        metadata, content_hash, captured_at, valid_from, expires_at,
        created_by_type, created_by_id
    ) VALUES (
        p_source_id, p_workspace_id, p_project_id, source_type_value,
        source_reference_value, source_title_value,
        COALESCE(source_payload->'metadata', '{}'::jsonb),
        source_hash_value, captured_value, valid_from_value, expires_value,
        'user', p_auth_user_id::TEXT
    ) ON CONFLICT (id) DO NOTHING;

    SELECT * INTO inserted FROM knowledge_items WHERE id = p_item_id;
    IF FOUND THEN
        IF inserted.workspace_id <> p_workspace_id THEN
            RAISE EXCEPTION 'knowledge idempotency conflict';
        END IF;
        RETURN NEXT inserted;
        RETURN;
    END IF;

    INSERT INTO knowledge_items (
        id, workspace_id, project_id, source_id, scope, scope_ref,
        knowledge_type, title, normalized_content, content_hash, captured_at,
        valid_from, expires_at, review_at, confidence, status, language, geo,
        tags, related_entities, created_by_type, created_by_id, supersedes_id,
        contradiction_group, policy_critical
    ) VALUES (
        p_item_id, p_workspace_id, p_project_id, p_source_id, scope_value,
        NULLIF(p_payload->>'scope_ref', ''), type_value, title_value,
        content_value, content_hash_value, captured_value, valid_from_value,
        expires_value, review_value, confidence_value, status_value,
        language_value, geo_value, tags_value, related_value, 'user',
        p_auth_user_id::TEXT, supersedes_value, contradiction_value,
        policy_critical_value
    ) RETURNING * INTO inserted;

    IF supersedes_value IS NOT NULL THEN
        INSERT INTO knowledge_relations (
            workspace_id, project_id, from_item_id, to_item_id, relation_type,
            explanation, created_by_type, created_by_id
        ) VALUES (
            p_workspace_id, p_project_id, p_item_id, supersedes_value,
            'supersedes', 'New knowledge explicitly supersedes prior knowledge',
            'user', p_auth_user_id::TEXT
        ) ON CONFLICT DO NOTHING;
    END IF;

    IF contradiction_value IS NOT NULL
       AND status_value IN ('active', 'verified') THEN
        FOR conflicting IN
            SELECT item.* FROM knowledge_items item
            WHERE item.workspace_id = p_workspace_id
              AND item.id <> p_item_id
              AND item.contradiction_group = contradiction_value
              AND item.content_hash <> content_hash_value
              AND item.status IN ('active', 'verified')
        LOOP
            INSERT INTO knowledge_conflicts (
                workspace_id, project_id, contradiction_group, item_a_id,
                item_b_id, explanation
            ) VALUES (
                p_workspace_id, COALESCE(p_project_id, conflicting.project_id),
                contradiction_value, conflicting.id, p_item_id,
                'Active knowledge items disagree inside one contradiction group'
            ) ON CONFLICT DO NOTHING;
            INSERT INTO knowledge_relations (
                workspace_id, project_id, from_item_id, to_item_id,
                relation_type, explanation, created_by_type, created_by_id
            ) VALUES (
                p_workspace_id, COALESCE(p_project_id, conflicting.project_id),
                conflicting.id, p_item_id, 'contradicts',
                'Detected by contradiction group', 'system', 'project-brain-v4'
            ) ON CONFLICT DO NOTHING;
        END LOOP;
    END IF;

    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        p_workspace_id, p_project_id, 'knowledge.item_recorded', 'user',
        p_auth_user_id::TEXT, 'Knowledge item recorded with provenance',
        jsonb_build_object(
            'knowledge_item_id', p_item_id,
            'source_id', p_source_id,
            'status', status_value,
            'policy_critical', policy_critical_value
        )
    );
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION verify_knowledge_item_v4(
    p_verified_item_id UUID,
    p_candidate_id UUID,
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_reason TEXT
) RETURNS SETOF knowledge_items
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE candidate knowledge_items%ROWTYPE; verified knowledge_items%ROWTYPE;
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM workspace_members
        WHERE workspace_id = p_workspace_id
          AND auth_user_id = p_auth_user_id
          AND status = 'active'
          AND role_key IN ('owner', 'admin')
    ) THEN
        RAISE EXCEPTION 'knowledge verification requires owner or admin';
    END IF;
    IF char_length(btrim(p_reason)) NOT BETWEEN 1 AND 2000 THEN
        RAISE EXCEPTION 'verification reason is invalid';
    END IF;
    SELECT * INTO candidate FROM knowledge_items
    WHERE id = p_candidate_id AND workspace_id = p_workspace_id;
    IF NOT FOUND OR candidate.status <> 'candidate' THEN
        RAISE EXCEPTION 'knowledge candidate not found';
    END IF;
    SELECT * INTO verified FROM knowledge_items WHERE id = p_verified_item_id;
    IF FOUND THEN
        IF verified.workspace_id <> p_workspace_id
           OR verified.supersedes_id IS DISTINCT FROM p_candidate_id THEN
            RAISE EXCEPTION 'knowledge verification idempotency conflict';
        END IF;
        RETURN NEXT verified;
        RETURN;
    END IF;
    INSERT INTO knowledge_items (
        id, workspace_id, project_id, source_id, scope, scope_ref,
        knowledge_type, title, normalized_content, content_hash, captured_at,
        valid_from, expires_at, review_at, confidence, status, language, geo,
        tags, related_entities, created_by_type, created_by_id,
        approved_by_auth_user_id, supersedes_id, contradiction_group,
        policy_critical
    ) SELECT
        p_verified_item_id, workspace_id, project_id, source_id, scope,
        scope_ref, knowledge_type, title, normalized_content, content_hash,
        captured_at, valid_from, expires_at, review_at, confidence, 'verified',
        language, geo, tags, related_entities, 'user', p_auth_user_id::TEXT,
        p_auth_user_id, id, contradiction_group, policy_critical
    FROM knowledge_items WHERE id = p_candidate_id
    RETURNING * INTO verified;
    INSERT INTO knowledge_relations (
        workspace_id, project_id, from_item_id, to_item_id, relation_type,
        explanation, created_by_type, created_by_id
    ) VALUES (
        p_workspace_id, candidate.project_id, p_verified_item_id,
        p_candidate_id, 'supersedes', btrim(p_reason), 'user',
        p_auth_user_id::TEXT
    ) ON CONFLICT DO NOTHING;
    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        p_workspace_id, candidate.project_id, 'knowledge.item_verified', 'user',
        p_auth_user_id::TEXT, btrim(p_reason),
        jsonb_build_object(
            'candidate_id', p_candidate_id,
            'verified_item_id', p_verified_item_id,
            'policy_critical', candidate.policy_critical
        )
    );
    RETURN NEXT verified;
END
$function$;

CREATE OR REPLACE FUNCTION search_project_knowledge_v4(
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_query TEXT,
    p_include_stale BOOLEAN DEFAULT FALSE,
    p_limit INTEGER DEFAULT 40
) RETURNS TABLE (
    id UUID,
    workspace_id UUID,
    project_id UUID,
    source_id UUID,
    scope VARCHAR,
    knowledge_type VARCHAR,
    title VARCHAR,
    normalized_content TEXT,
    confidence NUMERIC,
    status VARCHAR,
    language VARCHAR,
    geo VARCHAR,
    tags TEXT[],
    captured_at TIMESTAMPTZ,
    valid_from TIMESTAMPTZ,
    expires_at TIMESTAMPTZ,
    review_at TIMESTAMPTZ,
    policy_critical BOOLEAN,
    approved_by_auth_user_id UUID,
    conflict_status TEXT,
    source_type VARCHAR,
    source_reference VARCHAR,
    source_title VARCHAR,
    source_metadata JSONB
) LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
BEGIN
    PERFORM assert_workspace_read_access_v4(p_workspace_id, p_auth_user_id);
    IF NOT EXISTS (
        SELECT 1 FROM projects
        WHERE projects.id = p_project_id
          AND projects.workspace_id = p_workspace_id
    ) THEN
        RAISE EXCEPTION 'project not found';
    END IF;
    IF char_length(btrim(p_query)) NOT BETWEEN 2 AND 500
       OR p_limit NOT BETWEEN 1 AND 200 THEN
        RAISE EXCEPTION 'knowledge search is invalid';
    END IF;
    RETURN QUERY
    SELECT
        item.id, item.workspace_id, item.project_id, item.source_id,
        item.scope, item.knowledge_type, item.title, item.normalized_content,
        item.confidence, item.status, item.language, item.geo, item.tags,
        item.captured_at, item.valid_from, item.expires_at, item.review_at,
        item.policy_critical, item.approved_by_auth_user_id,
        CASE WHEN EXISTS (
            SELECT 1 FROM knowledge_conflicts conflict
            WHERE conflict.workspace_id = item.workspace_id
              AND conflict.status = 'open'
              AND (conflict.item_a_id = item.id OR conflict.item_b_id = item.id)
        ) THEN 'open' ELSE NULL END,
        source.source_type, source.source_reference, source.title,
        source.metadata
    FROM knowledge_items item
    JOIN knowledge_sources source
      ON source.id = item.source_id
     AND source.workspace_id = item.workspace_id
    WHERE item.workspace_id = p_workspace_id
      AND (item.project_id IS NULL OR item.project_id = p_project_id)
      AND item.status IN ('active', 'verified')
      AND (NOT item.policy_critical OR item.approved_by_auth_user_id IS NOT NULL)
      AND NOT EXISTS (
          SELECT 1 FROM knowledge_items newer
          WHERE newer.workspace_id = item.workspace_id
            AND newer.supersedes_id = item.id
            AND newer.status IN ('active', 'verified')
      )
      AND (
          p_include_stale
          OR (
              (item.expires_at IS NULL OR item.expires_at > NOW())
              AND (item.review_at IS NULL OR item.review_at > NOW())
          )
      )
      AND to_tsvector(
          'simple',
          item.title || ' ' || item.normalized_content || ' '
          || array_to_string(item.tags, ' ')
      ) @@ plainto_tsquery('simple', btrim(p_query))
    ORDER BY
        ts_rank_cd(
            to_tsvector(
                'simple',
                item.title || ' ' || item.normalized_content || ' '
                || array_to_string(item.tags, ' ')
            ),
            plainto_tsquery('simple', btrim(p_query))
        ) DESC,
        item.confidence DESC,
        item.captured_at DESC,
        item.id
    LIMIT p_limit;
END
$function$;

CREATE OR REPLACE FUNCTION bootstrap_project_brain_v4(
    p_snapshot_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID
) RETURNS SETOF knowledge_snapshots
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_project projects%ROWTYPE;
    next_version INTEGER;
    selected_item_ids UUID[];
    passport JSONB;
    inserted knowledge_snapshots%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    SELECT * INTO selected_project FROM projects
    WHERE id = p_project_id AND workspace_id = p_workspace_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'project not found'; END IF;
    SELECT * INTO inserted FROM knowledge_snapshots WHERE id = p_snapshot_id;
    IF FOUND THEN
        IF inserted.workspace_id <> p_workspace_id
           OR inserted.project_id <> p_project_id
           OR inserted.snapshot_type <> 'niche_passport' THEN
            RAISE EXCEPTION 'knowledge snapshot idempotency conflict';
        END IF;
        RETURN NEXT inserted;
        RETURN;
    END IF;
    SELECT COALESCE(MAX(version), 0) + 1 INTO next_version
    FROM knowledge_snapshots
    WHERE project_id = p_project_id AND snapshot_type = 'niche_passport';
    selected_item_ids := ARRAY(
        SELECT item.id FROM knowledge_items item
        WHERE item.workspace_id = p_workspace_id
          AND (item.project_id IS NULL OR item.project_id = p_project_id)
          AND item.status IN ('active', 'verified')
          AND (NOT item.policy_critical OR item.approved_by_auth_user_id IS NOT NULL)
          AND (item.expires_at IS NULL OR item.expires_at > NOW())
          AND (item.review_at IS NULL OR item.review_at > NOW())
          AND NOT EXISTS (
              SELECT 1 FROM knowledge_items newer
              WHERE newer.workspace_id = item.workspace_id
                AND newer.supersedes_id = item.id
                AND newer.status IN ('active', 'verified')
          )
        ORDER BY item.confidence DESC, item.captured_at DESC, item.id
        LIMIT 200
    );
    passport := jsonb_build_object(
        'schema_version', 1,
        'project', jsonb_build_object(
            'id', selected_project.id,
            'name', selected_project.name,
            'description', selected_project.description,
            'status', selected_project.status
        ),
        'markets', COALESCE((
            SELECT jsonb_agg(jsonb_build_object(
                'id', market.id,
                'name', market.name,
                'geo', market.geo_country_codes,
                'languages', market.languages,
                'timezone', market.timezone
            ) ORDER BY market.name)
            FROM markets market
            WHERE market.workspace_id = p_workspace_id
              AND market.project_id = p_project_id
              AND market.status <> 'archived'
        ), '[]'::jsonb),
        'knowledge', COALESCE((
            SELECT jsonb_agg(jsonb_build_object(
                'id', item.id,
                'type', item.knowledge_type,
                'scope', item.scope,
                'title', item.title,
                'content', item.normalized_content,
                'confidence', item.confidence,
                'source_reference', source.source_reference,
                'captured_at', item.captured_at
            ) ORDER BY item.confidence DESC, item.captured_at DESC)
            FROM knowledge_items item
            JOIN knowledge_sources source
              ON source.id = item.source_id
             AND source.workspace_id = item.workspace_id
            WHERE item.id = ANY(selected_item_ids)
        ), '[]'::jsonb),
        'open_conflicts', (
            SELECT count(*) FROM knowledge_conflicts conflict
            WHERE conflict.workspace_id = p_workspace_id
              AND (conflict.project_id IS NULL OR conflict.project_id = p_project_id)
              AND conflict.status = 'open'
        ),
        'stale_items', (
            SELECT count(*) FROM knowledge_items item
            WHERE item.workspace_id = p_workspace_id
              AND (item.project_id IS NULL OR item.project_id = p_project_id)
              AND item.status IN ('active', 'verified')
              AND (
                  item.expires_at <= NOW()
                  OR item.review_at <= NOW()
              )
        ),
        'generated_at', NOW()
    );
    INSERT INTO knowledge_snapshots (
        id, workspace_id, project_id, snapshot_type, version, title, snapshot,
        knowledge_item_ids, created_by_auth_user_id
    ) VALUES (
        p_snapshot_id, p_workspace_id, p_project_id, 'niche_passport',
        next_version, selected_project.name || ' — niche passport', passport,
        selected_item_ids, p_auth_user_id
    ) RETURNING * INTO inserted;
    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        p_workspace_id, p_project_id, 'knowledge.passport_created', 'user',
        p_auth_user_id::TEXT, 'Project Brain niche passport created',
        jsonb_build_object(
            'snapshot_id', p_snapshot_id,
            'version', next_version,
            'knowledge_items', cardinality(selected_item_ids)
        )
    );
    RETURN NEXT inserted;
END
$function$;

CREATE OR REPLACE FUNCTION upsert_learning_settings_v4(
    p_workspace_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF workspace_learning_settings
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    timezone_value TEXT;
    settings_row workspace_learning_settings%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object' THEN
        RAISE EXCEPTION 'learning settings must be an object';
    END IF;
    timezone_value := COALESCE(
        NULLIF(p_payload->>'timezone', ''),
        'Europe/Moscow'
    );
    IF NOT EXISTS (
        SELECT 1 FROM pg_timezone_names WHERE name = timezone_value
    ) THEN
        RAISE EXCEPTION 'learning timezone is invalid';
    END IF;
    INSERT INTO workspace_learning_settings (
        workspace_id, enabled, schedule_time, timezone, max_seconds,
        max_cost_minor, currency, digest_min_changes, updated_by_auth_user_id
    ) VALUES (
        p_workspace_id,
        COALESCE((p_payload->>'enabled')::BOOLEAN, FALSE),
        COALESCE(NULLIF(p_payload->>'schedule_time', '')::TIME, TIME '03:00'),
        timezone_value,
        COALESCE((p_payload->>'max_seconds')::INTEGER, 3600),
        (p_payload->>'max_cost_minor')::BIGINT,
        COALESCE(NULLIF(p_payload->>'currency', ''), 'USD'),
        COALESCE((p_payload->>'digest_min_changes')::INTEGER, 1),
        p_auth_user_id
    ) ON CONFLICT (workspace_id) DO UPDATE SET
        enabled = EXCLUDED.enabled,
        schedule_time = EXCLUDED.schedule_time,
        timezone = EXCLUDED.timezone,
        max_seconds = EXCLUDED.max_seconds,
        max_cost_minor = EXCLUDED.max_cost_minor,
        currency = EXCLUDED.currency,
        digest_min_changes = EXCLUDED.digest_min_changes,
        updated_by_auth_user_id = EXCLUDED.updated_by_auth_user_id,
        updated_at = NOW()
    RETURNING * INTO settings_row;
    INSERT INTO audit_events (
        workspace_id, event_type, actor_type, actor_id, explanation, metadata
    ) VALUES (
        p_workspace_id, 'knowledge.learning_settings_changed', 'user',
        p_auth_user_id::TEXT, 'Nightly learning settings changed',
        jsonb_build_object(
            'enabled', settings_row.enabled,
            'schedule_time', settings_row.schedule_time,
            'timezone', settings_row.timezone,
            'max_seconds', settings_row.max_seconds,
            'max_cost_minor', settings_row.max_cost_minor,
            'currency', settings_row.currency
        )
    );
    RETURN NEXT settings_row;
END
$function$;

CREATE OR REPLACE FUNCTION seed_research_queue_v4(p_run_id UUID)
RETURNS INTEGER
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_run learning_runs%ROWTYPE;
    inserted_count INTEGER := 0;
    added_count INTEGER := 0;
BEGIN
    SELECT * INTO selected_run FROM learning_runs WHERE id = p_run_id;
    IF NOT FOUND THEN RAISE EXCEPTION 'learning run not found'; END IF;

    INSERT INTO research_queue (
        id, workspace_id, run_id, project_id, priority, topic, dedupe_key,
        source_type, source_reference, metadata
    )
    SELECT
        gen_random_uuid(), offer.workspace_id, p_run_id, offer.project_id, 1,
        'Refresh active offer terms: ' || offer.name,
        'offer:' || offer.id::TEXT || ':' || md5(
            offer.terms::TEXT || offer.updated_at::TEXT
        ),
        'offer', COALESCE(offer.external_ref, offer.destination_url),
        jsonb_build_object('offer_id', offer.id, 'terms', offer.terms)
    FROM offers offer
    WHERE offer.workspace_id = selected_run.workspace_id
      AND offer.status = 'active'
      AND (
          selected_run.project_id IS NULL
          OR offer.project_id = selected_run.project_id
      )
    ON CONFLICT (run_id, dedupe_key) DO NOTHING;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;

    INSERT INTO research_queue (
        id, workspace_id, run_id, project_id, priority, topic, dedupe_key,
        source_type, source_reference, metadata
    )
    SELECT
        gen_random_uuid(), source.workspace_id, p_run_id, source.project_id, 1,
        'Refresh active source: ' || source.name,
        'source:' || source.id::TEXT || ':' || md5(source.updated_at::TEXT),
        'source', source.external_ref,
        jsonb_build_object('source_id', source.id, 'source_type', source.source_type)
    FROM sources source
    WHERE source.workspace_id = selected_run.workspace_id
      AND source.status = 'active'
      AND (
          selected_run.project_id IS NULL
          OR source.project_id IS NULL
          OR source.project_id = selected_run.project_id
      )
    ON CONFLICT (run_id, dedupe_key) DO NOTHING;
    GET DIAGNOSTICS added_count = ROW_COUNT;
    inserted_count := inserted_count + added_count;

    INSERT INTO research_queue (
        id, workspace_id, run_id, project_id, priority, topic, dedupe_key,
        source_type, metadata
    ) VALUES (
        gen_random_uuid(), selected_run.workspace_id, p_run_id, NULL, 2,
        'Platform API and policy changes',
        'platform-policy:' || selected_run.workspace_id::TEXT,
        'platform_policy', '{}'::jsonb
    ) ON CONFLICT (run_id, dedupe_key) DO NOTHING;
    GET DIAGNOSTICS added_count = ROW_COUNT;
    inserted_count := inserted_count + added_count;

    INSERT INTO research_queue (
        id, workspace_id, run_id, project_id, priority, topic, dedupe_key,
        source_type, metadata
    )
    SELECT
        gen_random_uuid(), project.workspace_id, p_run_id, project.id, 3,
        'Review active project risks: ' || project.name,
        'project-risk:' || project.id::TEXT,
        'project_state', jsonb_build_object('project_id', project.id)
    FROM projects project
    WHERE project.workspace_id = selected_run.workspace_id
      AND project.status IN ('draft', 'active', 'paused')
      AND (
          selected_run.project_id IS NULL
          OR project.id = selected_run.project_id
      )
    ON CONFLICT (run_id, dedupe_key) DO NOTHING;
    GET DIAGNOSTICS added_count = ROW_COUNT;
    inserted_count := inserted_count + added_count;

    INSERT INTO research_queue (
        id, workspace_id, run_id, project_id, priority, topic, dedupe_key,
        source_type, metadata
    ) VALUES (
        gen_random_uuid(), selected_run.workspace_id, p_run_id, NULL, 4,
        'Discover new permitted sources and opportunities',
        'opportunities:' || selected_run.workspace_id::TEXT,
        'opportunity_scan', '{}'::jsonb
    ) ON CONFLICT (run_id, dedupe_key) DO NOTHING;
    GET DIAGNOSTICS added_count = ROW_COUNT;
    inserted_count := inserted_count + added_count;

    INSERT INTO research_queue (
        id, workspace_id, run_id, project_id, priority, topic, dedupe_key,
        source_type, metadata
    )
    SELECT
        gen_random_uuid(), project.workspace_id, p_run_id, project.id, 5,
        'Refresh niche knowledge: ' || project.name,
        'niche:' || project.id::TEXT,
        'niche_refresh', jsonb_build_object('project_id', project.id)
    FROM projects project
    WHERE project.workspace_id = selected_run.workspace_id
      AND project.status IN ('draft', 'active')
      AND (
          selected_run.project_id IS NULL
          OR project.id = selected_run.project_id
      )
    ON CONFLICT (run_id, dedupe_key) DO NOTHING;
    GET DIAGNOSTICS added_count = ROW_COUNT;
    inserted_count := inserted_count + added_count;

    INSERT INTO research_queue (
        id, workspace_id, run_id, project_id, priority, topic, dedupe_key,
        source_type, metadata
    ) VALUES (
        gen_random_uuid(), selected_run.workspace_id, p_run_id, NULL, 6,
        'Future direction research',
        'future:' || selected_run.workspace_id::TEXT,
        'future_research', '{}'::jsonb
    ) ON CONFLICT (run_id, dedupe_key) DO NOTHING;
    GET DIAGNOSTICS added_count = ROW_COUNT;
    inserted_count := inserted_count + added_count;
    RETURN inserted_count;
END
$function$;

CREATE OR REPLACE FUNCTION schedule_learning_run_v4(
    p_run_id UUID,
    p_job_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_idempotency_key TEXT
) RETURNS SETOF learning_runs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    settings_row workspace_learning_settings%ROWTYPE;
    selected_run learning_runs%ROWTYPE;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    SELECT * INTO settings_row FROM workspace_learning_settings
    WHERE workspace_id = p_workspace_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'learning monetary and time caps are not configured';
    END IF;
    IF p_project_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id AND workspace_id = p_workspace_id
    ) THEN
        RAISE EXCEPTION 'project not found';
    END IF;
    INSERT INTO jobs (
        id, workspace_id, project_id, job_type, handler_version, payload,
        status, priority, idempotency_key, concurrency_key, timeout_seconds,
        max_attempts
    ) VALUES (
        p_job_id, p_workspace_id, p_project_id, 'project_brain.nightly', 1,
        jsonb_build_object(
            'run_id', p_run_id,
            'time_cap_seconds', settings_row.max_seconds,
            'cost_cap_minor', settings_row.max_cost_minor,
            'currency', settings_row.currency
        ),
        'queued', 40, p_idempotency_key,
        p_workspace_id::TEXT || ':project-brain',
        settings_row.max_seconds, 1
    ) ON CONFLICT (workspace_id, job_type, idempotency_key) DO NOTHING;
    INSERT INTO learning_runs (
        id, workspace_id, project_id, job_id, run_kind, status, scheduled_for,
        time_cap_seconds, cost_cap_minor, currency, created_by_type,
        created_by_id
    ) VALUES (
        p_run_id, p_workspace_id, p_project_id, p_job_id, 'manual', 'scheduled',
        NOW(), settings_row.max_seconds, settings_row.max_cost_minor,
        settings_row.currency, 'user', p_auth_user_id::TEXT
    ) ON CONFLICT (id) DO NOTHING;
    SELECT * INTO selected_run FROM learning_runs WHERE id = p_run_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'learning run could not be scheduled';
    END IF;
    IF selected_run.workspace_id <> p_workspace_id
       OR selected_run.job_id <> p_job_id
       OR selected_run.project_id IS DISTINCT FROM p_project_id THEN
        RAISE EXCEPTION 'learning run idempotency conflict';
    END IF;
    PERFORM seed_research_queue_v4(p_run_id);
    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        p_workspace_id, p_project_id, 'knowledge.learning_run_scheduled',
        'user', p_auth_user_id::TEXT, 'Bounded learning run scheduled',
        jsonb_build_object(
            'run_id', p_run_id,
            'job_id', p_job_id,
            'time_cap_seconds', selected_run.time_cap_seconds,
            'cost_cap_minor', selected_run.cost_cap_minor
        )
    );
    RETURN NEXT selected_run;
END
$function$;

CREATE OR REPLACE FUNCTION schedule_due_learning_runs_v4(
    p_now TIMESTAMPTZ DEFAULT NOW(),
    p_limit INTEGER DEFAULT 100
) RETURNS TABLE (scheduled_count INTEGER)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    settings_row workspace_learning_settings%ROWTYPE;
    local_date DATE;
    run_id_value UUID;
    job_id_value UUID;
    inserted_run learning_runs%ROWTYPE;
    processed INTEGER := 0;
BEGIN
    IF p_limit NOT BETWEEN 1 AND 1000 THEN
        RAISE EXCEPTION 'scheduler limit is invalid';
    END IF;
    FOR settings_row IN
        SELECT setting.*
        FROM workspace_learning_settings setting
        JOIN workspaces workspace ON workspace.id = setting.workspace_id
        WHERE setting.enabled
          AND workspace.status = 'active'
          AND (p_now AT TIME ZONE setting.timezone)::TIME
                >= setting.schedule_time
        ORDER BY setting.workspace_id
        LIMIT p_limit
    LOOP
        local_date := (p_now AT TIME ZONE settings_row.timezone)::DATE;
        IF EXISTS (
            SELECT 1 FROM learning_runs run
            WHERE run.workspace_id = settings_row.workspace_id
              AND run.run_kind = 'nightly'
              AND run.scheduled_local_date = local_date
        ) THEN
            CONTINUE;
        END IF;
        run_id_value := gen_random_uuid();
        job_id_value := gen_random_uuid();
        INSERT INTO jobs (
            id, workspace_id, job_type, handler_version, payload, status,
            priority, idempotency_key, concurrency_key, timeout_seconds,
            max_attempts
        ) VALUES (
            job_id_value, settings_row.workspace_id, 'project_brain.nightly', 1,
            jsonb_build_object(
                'run_id', run_id_value,
                'time_cap_seconds', settings_row.max_seconds,
                'cost_cap_minor', settings_row.max_cost_minor,
                'currency', settings_row.currency
            ),
            'queued', 40,
            'brain:' || to_char(local_date, 'YYYYMMDD') || ':'
                || settings_row.workspace_id::TEXT,
            settings_row.workspace_id::TEXT || ':project-brain',
            settings_row.max_seconds, 1
        );
        INSERT INTO learning_runs (
            id, workspace_id, job_id, run_kind, scheduled_local_date, status,
            scheduled_for, time_cap_seconds, cost_cap_minor, currency,
            created_by_type, created_by_id
        ) VALUES (
            run_id_value, settings_row.workspace_id, job_id_value, 'nightly',
            local_date, 'scheduled', p_now, settings_row.max_seconds,
            settings_row.max_cost_minor, settings_row.currency, 'system',
            'project-brain-scheduler-v4'
        ) RETURNING * INTO inserted_run;
        PERFORM seed_research_queue_v4(run_id_value);
        processed := processed + 1;
    END LOOP;
    RETURN QUERY SELECT processed;
END
$function$;

CREATE OR REPLACE FUNCTION claim_project_brain_job_v4(
    p_worker_id TEXT,
    p_lease_seconds INTEGER DEFAULT 60
) RETURNS SETOF jobs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE selected_job jobs%ROWTYPE; new_lease_token UUID := gen_random_uuid();
BEGIN
    IF char_length(btrim(p_worker_id)) NOT BETWEEN 1 AND 200
       OR p_lease_seconds NOT BETWEEN 5 AND 3600 THEN
        RAISE EXCEPTION 'Project Brain worker lease is invalid';
    END IF;
    PERFORM reap_expired_jobs_v2(100);
    SELECT job.* INTO selected_job
    FROM jobs job
    JOIN learning_runs run ON run.job_id = job.id
    LEFT JOIN orchestrator_control_state control
      ON control.workspace_id = job.workspace_id
    WHERE job.job_type = 'project_brain.nightly'
      AND job.status IN ('scheduled', 'queued', 'retry_wait')
      AND job.available_at <= NOW()
      AND job.attempts_count < job.max_attempts
      AND run.status = 'scheduled'
      AND COALESCE(control.paused, FALSE) = FALSE
      AND NOT EXISTS (
          SELECT 1 FROM jobs running
          WHERE running.workspace_id = job.workspace_id
            AND running.concurrency_key = job.concurrency_key
            AND running.status = 'running'
      )
    ORDER BY job.priority DESC, job.available_at, job.created_at, job.id
    LIMIT 1 FOR UPDATE OF job SKIP LOCKED;
    IF NOT FOUND THEN RETURN; END IF;
    BEGIN
        UPDATE jobs SET
            status = 'running',
            attempts_count = attempts_count + 1,
            lease_owner = p_worker_id,
            lease_token = new_lease_token,
            leased_until = NOW() + make_interval(
                secs => LEAST(p_lease_seconds, timeout_seconds)
            ),
            run_deadline_at = NOW() + make_interval(secs => timeout_seconds),
            heartbeat_at = NOW(),
            started_at = COALESCE(started_at, NOW()),
            updated_at = NOW()
        WHERE id = selected_job.id
        RETURNING * INTO selected_job;
    EXCEPTION WHEN unique_violation THEN
        RETURN;
    END;
    INSERT INTO job_attempts (
        id, workspace_id, job_id, attempt_no, worker_id, lease_token
    ) VALUES (
        gen_random_uuid(), selected_job.workspace_id, selected_job.id,
        selected_job.attempts_count, p_worker_id, new_lease_token
    );
    RETURN NEXT selected_job;
END
$function$;

CREATE OR REPLACE FUNCTION start_learning_run_v4(
    p_run_id UUID,
    p_job_id UUID,
    p_worker_id TEXT
) RETURNS SETOF learning_runs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE selected_run learning_runs%ROWTYPE;
BEGIN
    UPDATE learning_runs SET
        status = 'running',
        started_at = NOW(),
        worker_id = btrim(p_worker_id)
    WHERE id = p_run_id
      AND job_id = p_job_id
      AND status = 'scheduled'
    RETURNING * INTO selected_run;
    IF NOT FOUND THEN RAISE EXCEPTION 'scheduled learning run not found'; END IF;
    RETURN NEXT selected_run;
END
$function$;

CREATE OR REPLACE FUNCTION finish_research_item_v4(
    p_queue_item_id UUID,
    p_run_id UUID,
    p_status TEXT,
    p_actual_cost_minor BIGINT,
    p_result_summary TEXT
) RETURNS SETOF research_queue
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE selected_run learning_runs%ROWTYPE; selected_item research_queue%ROWTYPE;
DECLARE current_spend BIGINT;
BEGIN
    IF p_status NOT IN ('succeeded', 'skipped', 'failed')
       OR p_actual_cost_minor < 0
       OR char_length(btrim(p_result_summary)) NOT BETWEEN 1 AND 2000 THEN
        RAISE EXCEPTION 'research result is invalid';
    END IF;
    IF p_result_summary ~* (
        '(authorization|cookie|password|secret|token|api[_-]?key)'
        '[[:space:]]*[:=]'
    ) THEN
        RAISE EXCEPTION 'research summary contains sensitive data';
    END IF;
    SELECT * INTO selected_run FROM learning_runs
    WHERE id = p_run_id AND status = 'running' FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'running learning run not found'; END IF;
    SELECT COALESCE(SUM(actual_cost_minor), 0) INTO current_spend
    FROM research_queue WHERE run_id = p_run_id;
    IF current_spend + p_actual_cost_minor > selected_run.cost_cap_minor THEN
        RAISE EXCEPTION 'learning monetary cap exceeded';
    END IF;
    UPDATE research_queue SET
        status = p_status,
        actual_cost_minor = p_actual_cost_minor,
        result_summary = btrim(p_result_summary),
        completed_at = NOW()
    WHERE id = p_queue_item_id
      AND run_id = p_run_id
      AND status = 'pending'
    RETURNING * INTO selected_item;
    IF NOT FOUND THEN RAISE EXCEPTION 'pending research item not found'; END IF;
    RETURN NEXT selected_item;
END
$function$;

CREATE OR REPLACE FUNCTION finish_learning_run_v4(
    p_run_id UUID,
    p_status TEXT,
    p_elapsed_seconds INTEGER,
    p_significant_changes INTEGER,
    p_digest JSONB,
    p_error_summary TEXT
) RETURNS SETOF learning_runs
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE selected_run learning_runs%ROWTYPE; spent_value BIGINT;
BEGIN
    IF p_status NOT IN ('succeeded', 'failed')
       OR p_elapsed_seconds < 0
       OR p_significant_changes < 0
       OR (p_digest IS NOT NULL AND jsonb_typeof(p_digest) <> 'object')
       OR (p_significant_changes > 0 AND p_digest IS NULL) THEN
        RAISE EXCEPTION 'learning completion is invalid';
    END IF;
    SELECT * INTO selected_run FROM learning_runs
    WHERE id = p_run_id AND status = 'running' FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'running learning run not found'; END IF;
    IF p_elapsed_seconds > selected_run.time_cap_seconds THEN
        RAISE EXCEPTION 'learning time cap exceeded';
    END IF;
    SELECT COALESCE(SUM(actual_cost_minor), 0) INTO spent_value
    FROM research_queue WHERE run_id = p_run_id;
    IF spent_value > selected_run.cost_cap_minor THEN
        RAISE EXCEPTION 'learning monetary cap exceeded';
    END IF;
    UPDATE research_queue SET
        status = 'skipped',
        result_summary = 'Learning budget window closed before execution',
        completed_at = NOW()
    WHERE run_id = p_run_id AND status = 'pending';
    UPDATE learning_runs SET
        status = p_status,
        completed_at = NOW(),
        elapsed_seconds = p_elapsed_seconds,
        spent_minor = spent_value,
        significant_changes = p_significant_changes,
        digest = CASE
            WHEN p_significant_changes > 0 THEN p_digest
            ELSE NULL
        END,
        error_summary = p_error_summary
    WHERE id = p_run_id
    RETURNING * INTO selected_run;
    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        selected_run.workspace_id, selected_run.project_id,
        'knowledge.learning_run_' || p_status, 'worker',
        COALESCE(selected_run.worker_id, 'project-brain-worker-v4'),
        COALESCE(p_error_summary, 'Bounded learning run completed'),
        jsonb_build_object(
            'run_id', p_run_id,
            'elapsed_seconds', p_elapsed_seconds,
            'spent_minor', spent_value,
            'significant_changes', p_significant_changes
        )
    );
    RETURN NEXT selected_run;
END
$function$;

CREATE OR REPLACE FUNCTION record_experiment_learning_v4(
    p_event_id UUID,
    p_source_id UUID,
    p_item_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_payload JSONB
) RETURNS SETOF experiment_learning_events
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_event experiment_learning_events%ROWTYPE;
    outcome_value TEXT;
    conclusion_value TEXT;
    reference_value TEXT;
    captured_value TIMESTAMPTZ := NOW();
    confidence_value NUMERIC;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'control_definition', 'null')) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'variants', 'null'))
            NOT IN ('array', 'object')
       OR jsonb_typeof(COALESCE(p_payload->'social_metrics', 'null')) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'conversion_metrics', 'null')) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'limitations', 'null')) <> 'array' THEN
        RAISE EXCEPTION 'experiment learning payload is invalid';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM projects
        WHERE id = p_project_id AND workspace_id = p_workspace_id
    ) THEN
        RAISE EXCEPTION 'project not found';
    END IF;
    SELECT * INTO selected_event FROM experiment_learning_events
    WHERE id = p_event_id;
    IF FOUND THEN
        IF selected_event.workspace_id <> p_workspace_id
           OR selected_event.project_id <> p_project_id THEN
            RAISE EXCEPTION 'experiment learning idempotency conflict';
        END IF;
        RETURN NEXT selected_event;
        RETURN;
    END IF;
    outcome_value := lower(COALESCE(p_payload->>'outcome', ''));
    conclusion_value := btrim(COALESCE(p_payload->>'conclusion', ''));
    reference_value := btrim(COALESCE(p_payload->>'experiment_reference', ''));
    confidence_value := COALESCE((p_payload->>'confidence')::NUMERIC, 0.5);
    IF outcome_value NOT IN ('winner', 'loser', 'inconclusive', 'failure')
       OR COALESCE((p_payload->>'cost_minor')::BIGINT, -1) < 0
       OR COALESCE(p_payload->>'cost_currency', '') !~ '^[A-Z]{3}$'
       OR confidence_value NOT BETWEEN 0 AND 1
       OR char_length(btrim(COALESCE(p_payload->>'decision', '')))
            NOT BETWEEN 1 AND 2000 THEN
        RAISE EXCEPTION 'experiment learning values are invalid';
    END IF;
    INSERT INTO knowledge_sources (
        id, workspace_id, project_id, source_type, source_reference, title,
        metadata, content_hash, captured_at, created_by_type, created_by_id
    ) VALUES (
        p_source_id, p_workspace_id, p_project_id, 'experiment',
        reference_value, 'Experiment ' || reference_value,
        jsonb_build_object(
            'sample_size', (p_payload->>'sample_size')::INTEGER,
            'changed_variable', p_payload->>'changed_variable',
            'social_metrics', p_payload->'social_metrics',
            'conversion_metrics', p_payload->'conversion_metrics',
            'cost_minor', (p_payload->>'cost_minor')::BIGINT,
            'cost_currency', p_payload->>'cost_currency',
            'confirmed_result', (p_payload->>'confirmed_result')::BOOLEAN,
            'limitations', p_payload->'limitations',
            'decision', p_payload->>'decision'
        ),
        md5(p_payload::TEXT), captured_value, 'experiment',
        p_auth_user_id::TEXT
    );
    INSERT INTO knowledge_items (
        id, workspace_id, project_id, source_id, scope, scope_ref,
        knowledge_type, title, normalized_content, content_hash, captured_at,
        confidence, status, language, geo, tags, related_entities,
        created_by_type, created_by_id
    ) VALUES (
        p_item_id, p_workspace_id, p_project_id, p_source_id, 'PROJECT',
        p_project_id::TEXT,
        CASE WHEN outcome_value = 'failure' THEN 'FAILURE' ELSE 'OBSERVATION' END,
        'Experiment result: ' || reference_value, conclusion_value,
        md5(conclusion_value), captured_value, confidence_value, 'active',
        COALESCE(NULLIF(p_payload->>'language', ''), 'und'),
        NULLIF(p_payload->>'geo', ''),
        ARRAY['experiment', outcome_value, p_payload->>'changed_variable'],
        jsonb_build_object(
            'experiment_reference', reference_value,
            'changed_variable', p_payload->>'changed_variable'
        ),
        'experiment', p_auth_user_id::TEXT
    );
    INSERT INTO experiment_learning_events (
        id, workspace_id, project_id, experiment_reference, hypothesis,
        control_definition, variants, changed_variable, sample_size,
        social_metrics, conversion_metrics, cost_minor, cost_currency,
        confirmed_result, conclusion, outcome, limitations, confidence,
        decision, knowledge_item_id, recorded_by_auth_user_id
    ) VALUES (
        p_event_id, p_workspace_id, p_project_id, reference_value,
        btrim(p_payload->>'hypothesis'), p_payload->'control_definition',
        p_payload->'variants', btrim(p_payload->>'changed_variable'),
        (p_payload->>'sample_size')::INTEGER, p_payload->'social_metrics',
        p_payload->'conversion_metrics', (p_payload->>'cost_minor')::BIGINT,
        p_payload->>'cost_currency',
        (p_payload->>'confirmed_result')::BOOLEAN,
        conclusion_value, outcome_value,
        ARRAY(
            SELECT value FROM jsonb_array_elements_text(
                COALESCE(p_payload->'limitations', '[]'::jsonb)
            ) AS value
        ),
        confidence_value, btrim(p_payload->>'decision'),
        p_item_id, p_auth_user_id
    ) RETURNING * INTO selected_event;
    INSERT INTO audit_events (
        workspace_id, project_id, event_type, actor_type, actor_id,
        explanation, metadata
    ) VALUES (
        p_workspace_id, p_project_id, 'knowledge.experiment_recorded', 'user',
        p_auth_user_id::TEXT, 'Experiment result added to Project Brain',
        jsonb_build_object(
            'experiment_event_id', p_event_id,
            'knowledge_item_id', p_item_id,
            'outcome', outcome_value
        )
    );
    RETURN NEXT selected_event;
END
$function$;

DO $rls$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'workspace_learning_settings', 'knowledge_sources', 'knowledge_items',
        'knowledge_relations', 'knowledge_conflicts', 'knowledge_snapshots',
        'learning_runs', 'research_queue', 'experiment_learning_events'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
        EXECUTE format('DROP POLICY IF EXISTS %I ON %I',
            table_name || '_member_read_v4', table_name);
        EXECUTE format(
            'CREATE POLICY %I ON %I FOR SELECT TO authenticated '
            'USING (is_active_workspace_member(workspace_id))',
            table_name || '_member_read_v4', table_name
        );
    END LOOP;
END
$rls$;

REVOKE ALL ON TABLE workspace_learning_settings, knowledge_sources,
    knowledge_items, knowledge_relations, knowledge_conflicts,
    knowledge_snapshots, learning_runs, research_queue,
    experiment_learning_events FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION prevent_project_brain_history_mutation_v4() FROM PUBLIC;
REVOKE ALL ON FUNCTION assert_workspace_read_access_v4(UUID, UUID) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_knowledge_item_v4(UUID, UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION verify_knowledge_item_v4(UUID, UUID, UUID, UUID, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION search_project_knowledge_v4(UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER) FROM PUBLIC;
REVOKE ALL ON FUNCTION bootstrap_project_brain_v4(UUID, UUID, UUID, UUID) FROM PUBLIC;
REVOKE ALL ON FUNCTION upsert_learning_settings_v4(UUID, UUID, JSONB) FROM PUBLIC;
REVOKE ALL ON FUNCTION seed_research_queue_v4(UUID) FROM PUBLIC;
REVOKE ALL ON FUNCTION schedule_learning_run_v4(UUID, UUID, UUID, UUID, UUID, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION schedule_due_learning_runs_v4(TIMESTAMPTZ, INTEGER) FROM PUBLIC;
REVOKE ALL ON FUNCTION claim_project_brain_job_v4(TEXT, INTEGER) FROM PUBLIC;
REVOKE ALL ON FUNCTION start_learning_run_v4(UUID, UUID, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION finish_research_item_v4(UUID, UUID, TEXT, BIGINT, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION finish_learning_run_v4(UUID, TEXT, INTEGER, INTEGER, JSONB, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION record_experiment_learning_v4(UUID, UUID, UUID, UUID, UUID, UUID, JSONB) FROM PUBLIC;

DO $grants$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT SELECT ON workspace_learning_settings, knowledge_sources,
            knowledge_items, knowledge_relations, knowledge_conflicts,
            knowledge_snapshots, learning_runs, research_queue,
            experiment_learning_events TO authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION assert_workspace_read_access_v4(UUID, UUID) TO service_role;
        GRANT EXECUTE ON FUNCTION record_knowledge_item_v4(UUID, UUID, UUID, UUID, UUID, JSONB) TO service_role;
        GRANT EXECUTE ON FUNCTION verify_knowledge_item_v4(UUID, UUID, UUID, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION search_project_knowledge_v4(UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER) TO service_role;
        GRANT EXECUTE ON FUNCTION bootstrap_project_brain_v4(UUID, UUID, UUID, UUID) TO service_role;
        GRANT EXECUTE ON FUNCTION upsert_learning_settings_v4(UUID, UUID, JSONB) TO service_role;
        GRANT EXECUTE ON FUNCTION seed_research_queue_v4(UUID) TO service_role;
        GRANT EXECUTE ON FUNCTION schedule_learning_run_v4(UUID, UUID, UUID, UUID, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION schedule_due_learning_runs_v4(TIMESTAMPTZ, INTEGER) TO service_role;
        GRANT EXECUTE ON FUNCTION claim_project_brain_job_v4(TEXT, INTEGER) TO service_role;
        GRANT EXECUTE ON FUNCTION start_learning_run_v4(UUID, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION finish_research_item_v4(UUID, UUID, TEXT, BIGINT, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION finish_learning_run_v4(UUID, TEXT, INTEGER, INTEGER, JSONB, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION record_experiment_learning_v4(UUID, UUID, UUID, UUID, UUID, UUID, JSONB) TO service_role;
        GRANT ALL ON workspace_learning_settings, knowledge_sources,
            knowledge_items, knowledge_relations, knowledge_conflicts,
            knowledge_snapshots, learning_runs, research_queue,
            experiment_learning_events TO service_role;
        GRANT EXECUTE ON FUNCTION assert_workspace_read_access_v4(UUID, UUID) TO service_role;
        GRANT EXECUTE ON FUNCTION record_knowledge_item_v4(UUID, UUID, UUID, UUID, UUID, JSONB) TO service_role;
        GRANT EXECUTE ON FUNCTION verify_knowledge_item_v4(UUID, UUID, UUID, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION search_project_knowledge_v4(UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER) TO service_role;
        GRANT EXECUTE ON FUNCTION bootstrap_project_brain_v4(UUID, UUID, UUID, UUID) TO service_role;
        GRANT EXECUTE ON FUNCTION upsert_learning_settings_v4(UUID, UUID, JSONB) TO service_role;
        GRANT EXECUTE ON FUNCTION schedule_learning_run_v4(UUID, UUID, UUID, UUID, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION schedule_due_learning_runs_v4(TIMESTAMPTZ, INTEGER) TO service_role;
        GRANT EXECUTE ON FUNCTION claim_project_brain_job_v4(TEXT, INTEGER) TO service_role;
        GRANT EXECUTE ON FUNCTION start_learning_run_v4(UUID, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION finish_research_item_v4(UUID, UUID, TEXT, BIGINT, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION finish_learning_run_v4(UUID, TEXT, INTEGER, INTEGER, JSONB, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION record_experiment_learning_v4(UUID, UUID, UUID, UUID, UUID, UUID, JSONB) TO service_role;
    END IF;
END
$grants$;

COMMIT;
