-- Phase 9 follow-up: exclude test-marked leads from a white pilot's own KPI.
--
-- Closes a proven gap (not merely a missing test): a lead submitted against
-- an is_test/is_bot/is_internal click still counted toward
-- evaluate_white_pilot_v9's total_leads, because ingest_lead_v7 drops an
-- unqualified click's id to NULL before insert, leaving the resulting lead
-- indistinguishable from a genuinely organic one with truly unknown
-- attribution — the one signal that would let anything downstream exclude
-- it was lost at that point.
--
-- Deliberately scoped to the white-pilot layer only, not to
-- ingest_lead_v7/lead_events/click_events themselves (deploy/22_attribution_
-- economics.sql). Those are shared by every consumer of lead attribution in
-- this codebase; changing their schema or behavior is a decision with a
-- blast radius well past white pilots and was not made here. Instead:
-- ingest_white_pilot_lead_v9 already looks up the click BEFORE
-- ingest_lead_v7's own "AND click.qualified" filter drops it, so its
-- is_test/is_bot/is_internal flags are still in hand at that point. This
-- copies them into the lead's own metadata JSONB — a column every lead
-- already has, writable by any caller, touching no schema — and
-- evaluate_white_pilot_v9 excludes a lead whose metadata says is_test.
--
-- A lead with no click at all (direct/manual submission) defaults to
-- is_test = false, unchanged from today's behavior — this only affects
-- leads that trace back to a click this system itself marked as a test.
BEGIN;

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

    -- selected_click is fetched above without ingest_lead_v7's own
    -- "AND click.qualified" filter, so its test flags are still available
    -- here even for a click that will end up unqualified. A lead with no
    -- click at all (selected_click stays the empty ROWTYPE default, every
    -- field NULL) correctly falls through the COALESCE to false.
    normalized_payload := p_payload || jsonb_build_object(
        'campaign_id', selected_profile.campaign_id,
        'definition_id', selected_profile.conversion_definition_id,
        'metadata', COALESCE(p_payload->'metadata', '{}'::jsonb)
            || jsonb_build_object(
                'is_test', COALESCE(selected_click.is_test, FALSE),
                'is_bot', COALESCE(selected_click.is_bot, FALSE),
                'is_internal', COALESCE(selected_click.is_internal, FALSE)
            )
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
          -- The one behavior change in this migration: a lead this
          -- system itself marked as test/bot/internal at ingestion no
          -- longer inflates the pilot's own counts.
          AND COALESCE((lead.metadata->>'is_test')::boolean, FALSE) = FALSE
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

COMMIT;
