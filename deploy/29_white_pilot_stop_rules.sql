-- Phase 9 follow-up: observation-window and budget status for white pilots.
--
-- Read-only. Nothing here pauses a pilot or otherwise acts on what it
-- reports: every other decision in this schema (action_proposals, the
-- workspace pause) is a caller-driven, explicitly confirmed action, and an
-- automatic status flip on a budget threshold would be the first exception
-- to that rule. The owner-confirmed default is to report status and let a
-- human decide, matching Phase 9's own read/decide separation everywhere
-- else.
--
-- Deliberately not computed here: a budget_reached/within_budget verdict.
-- `campaigns.budget_minor` is stored in integer minor units; `cost_events`
-- amounts (reused below via the identical aggregation `evaluate_white_pilot_v9`
-- already uses) are plain NUMERIC(20,6) currency amounts, not minor units.
-- Nothing in this schema documents the minor-unit scale `budget_minor` is
-- meant to use per currency, and inventing one here would be exactly the
-- kind of unowned money-precision assumption this codebase avoids elsewhere
-- (see money_rounding.py, the Money contract's explicit refusal to infer a
-- two-decimal scale). Both numbers are reported side by side instead, so a
-- caller with the missing scale information can compare them correctly;
-- computing the comparison itself is a follow-up once that scale is
-- confirmed.
BEGIN;

CREATE OR REPLACE FUNCTION get_white_pilot_stop_rule_status_v9(
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID
) RETURNS TABLE (
    profile_id UUID,
    pilot_type VARCHAR(30),
    budget_minor BIGINT,
    budget_currency CHAR(3),
    spend_by_currency JSONB,
    observation_window_days INTEGER,
    days_since_start INTEGER,
    observation_window_status TEXT
)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    selected_profile white_pilot_profiles%ROWTYPE;
    selected_campaign campaigns%ROWTYPE;
    spend_value JSONB;
    -- One fixed window for both pilot types: nothing in the roadmap or the
    -- existing schema distinguishes a Tourism observation period from a
    -- Korea Auto one, and inventing separate numbers without evidence for
    -- either would be a second unowned assumption stacked on the first.
    window_days CONSTANT INTEGER := 14;
BEGIN
    PERFORM assert_white_pilot_manager_v9(p_workspace_id, p_auth_user_id);

    SELECT * INTO selected_profile
    FROM white_pilot_profiles profile
    WHERE profile.workspace_id = p_workspace_id
      AND profile.project_id = p_project_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'white pilot profile does not exist';
    END IF;

    SELECT * INTO selected_campaign
    FROM campaigns campaign
    WHERE campaign.id = selected_profile.campaign_id
      AND campaign.workspace_id = p_workspace_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'white pilot campaign no longer exists';
    END IF;

    SELECT COALESCE(jsonb_object_agg(cost.currency, cost.total), '{}'::jsonb)
    INTO spend_value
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

    RETURN QUERY SELECT
        selected_profile.id,
        selected_profile.pilot_type,
        selected_campaign.budget_minor,
        selected_campaign.budget_currency,
        spend_value,
        window_days,
        GREATEST(
            0,
            EXTRACT(DAY FROM NOW() - selected_profile.created_at)::INTEGER
        ),
        CASE
            WHEN (NOW() - selected_profile.created_at)
                >= (window_days || ' days')::INTERVAL
                THEN 'window_elapsed'
            ELSE 'in_window'
        END;
END
$function$;

REVOKE ALL ON FUNCTION get_white_pilot_stop_rule_status_v9(UUID, UUID, UUID)
    FROM PUBLIC;

DO $grants$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION get_white_pilot_stop_rule_status_v9(UUID, UUID, UUID)
            TO service_role;
        GRANT EXECUTE ON FUNCTION get_white_pilot_stop_rule_status_v9(
            UUID, UUID, UUID
        ) TO service_role;
    END IF;
END
$grants$;

COMMIT;
