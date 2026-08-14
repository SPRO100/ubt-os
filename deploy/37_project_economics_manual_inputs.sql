-- Migration 37: append-only owner-entered economics inputs.
-- Additive only; all other economics tables remain canonical sources.
BEGIN;

ALTER TABLE payout_events
    ADD COLUMN IF NOT EXISTS amount_scale SMALLINT NOT NULL DEFAULT 6,
    ADD COLUMN IF NOT EXISTS source_kind VARCHAR(30) NOT NULL DEFAULT 'system',
    ADD COLUMN IF NOT EXISTS source_reference VARCHAR(500),
    ADD COLUMN IF NOT EXISTS correction_reason VARCHAR(500),
    ADD COLUMN IF NOT EXISTS created_by_type VARCHAR(20) NOT NULL DEFAULT 'system',
    ADD COLUMN IF NOT EXISTS created_by_id VARCHAR(200) NOT NULL DEFAULT 'legacy-migration';

ALTER TABLE cost_events
    ADD COLUMN IF NOT EXISTS amount_scale SMALLINT NOT NULL DEFAULT 6;
ALTER TABLE content_cost_events
    ADD COLUMN IF NOT EXISTS amount_scale SMALLINT NOT NULL DEFAULT 0;
DO $scale_guard$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'cost_events_manual_scale_v1') THEN
        ALTER TABLE cost_events ADD CONSTRAINT cost_events_manual_scale_v1 CHECK (amount_scale BETWEEN 0 AND 6);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'content_cost_events_manual_scale_v1') THEN
        ALTER TABLE content_cost_events ADD CONSTRAINT content_cost_events_manual_scale_v1 CHECK (amount_scale BETWEEN 0 AND 18);
    END IF;
END
$scale_guard$;

-- The historical content table used CHAR(3), which cannot represent USDT.
-- Widen only this canonical source; unrelated legacy money tables are untouched.
ALTER TABLE content_cost_events
    ALTER COLUMN currency TYPE VARCHAR(12) USING btrim(currency);
ALTER TABLE content_cost_events
    DROP CONSTRAINT IF EXISTS content_cost_events_currency_check;
ALTER TABLE content_cost_events
    ADD CONSTRAINT content_cost_events_currency_code_v1
    CHECK (currency ~ '^[A-Z0-9]{3,12}$');

DO $guard$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'payout_events_manual_scale_v1') THEN
        ALTER TABLE payout_events ADD CONSTRAINT payout_events_manual_scale_v1
            CHECK (amount_scale BETWEEN 0 AND 6);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'payout_events_manual_source_kind_v1') THEN
        ALTER TABLE payout_events ADD CONSTRAINT payout_events_manual_source_kind_v1
            CHECK (source_kind IN ('manual', 'provider_adapter', 'system', 'reconciliation'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'payout_events_manual_provenance_v1') THEN
        ALTER TABLE payout_events ADD CONSTRAINT payout_events_manual_provenance_v1
            CHECK (source_reference IS NULL OR char_length(btrim(source_reference)) BETWEEN 1 AND 500);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'payout_events_manual_correction_v1') THEN
        ALTER TABLE payout_events ADD CONSTRAINT payout_events_manual_correction_v1
            CHECK (correction_reason IS NULL OR char_length(btrim(correction_reason)) BETWEEN 1 AND 500);
    END IF;
END
$guard$;

CREATE OR REPLACE FUNCTION record_manual_payout_v1(
    p_payout_id UUID,
    p_workspace_id UUID,
    p_project_id UUID,
    p_auth_user_id UUID,
    p_idempotency_key TEXT,
    p_payload JSONB
) RETURNS SETOF payout_events
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp AS $function$
DECLARE
    existing payout_events%ROWTYPE;
    predecessor payout_events%ROWTYPE;
    conversion_row conversion_events%ROWTYPE;
    event_kind_value TEXT;
    direction_value TEXT;
    status_value TEXT;
    amount_value NUMERIC(20,6);
    currency_value TEXT;
    supersedes_value UUID;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR char_length(p_idempotency_key) NOT BETWEEN 8 AND 200
       OR p_idempotency_key !~ '^[A-Za-z0-9._:-]+$' THEN
        RAISE EXCEPTION 'manual payout payload is invalid';
    END IF;
    SELECT * INTO existing FROM payout_events
    WHERE workspace_id = p_workspace_id AND idempotency_key = p_idempotency_key
    FOR UPDATE;
    IF FOUND THEN
        IF existing.project_id <> p_project_id THEN
            RAISE EXCEPTION 'manual payout idempotency conflict';
        END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    SELECT * INTO conversion_row FROM conversion_events
    WHERE id = (p_payload->>'conversion_event_id')::UUID
      AND workspace_id = p_workspace_id AND project_id = p_project_id
    FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'manual payout conversion is invalid'; END IF;
    event_kind_value := lower(btrim(p_payload->>'event_kind'));
    direction_value := lower(btrim(p_payload->>'direction'));
    status_value := lower(btrim(p_payload->>'status'));
    amount_value := (p_payload->>'amount')::NUMERIC(20,6);
    currency_value := upper(btrim(p_payload->>'currency'));
    supersedes_value := NULLIF(p_payload->>'supersedes_id', '')::UUID;
    IF event_kind_value NOT IN ('payment', 'reversal', 'adjustment')
       OR direction_value NOT IN ('credit', 'debit')
       OR status_value NOT IN ('pending', 'confirmed', 'reversed')
       OR amount_value IS NULL OR amount_value < 0
       OR currency_value !~ '^[A-Z0-9]{3,12}$'
       OR (p_payload->>'amount_scale')::INTEGER NOT BETWEEN 0 AND 6 THEN
        RAISE EXCEPTION 'manual payout fields are invalid';
    END IF;
    IF supersedes_value IS NOT NULL THEN
        SELECT * INTO predecessor FROM payout_events
        WHERE id = supersedes_value AND workspace_id = p_workspace_id AND project_id = p_project_id
        FOR UPDATE;
        IF NOT FOUND OR predecessor.conversion_event_id <> conversion_row.id
           OR predecessor.currency <> currency_value THEN
            RAISE EXCEPTION 'manual payout predecessor is invalid';
        END IF;
        IF event_kind_value = 'reversal' AND predecessor.status <> 'confirmed' THEN
            RAISE EXCEPTION 'manual payout reversal requires confirmed predecessor';
        END IF;
    ELSIF event_kind_value = 'reversal' THEN
        RAISE EXCEPTION 'manual payout reversal requires predecessor';
    END IF;
    INSERT INTO payout_events (
        id, workspace_id, project_id, campaign_id, conversion_event_id, supersedes_id,
        event_kind, direction, amount, currency, status, idempotency_key, occurred_at,
        amount_scale, source_kind, source_reference, correction_reason, created_by_type, created_by_id
    ) VALUES (
        p_payout_id, p_workspace_id, p_project_id, conversion_row.campaign_id,
        conversion_row.id, supersedes_value, event_kind_value, direction_value,
        amount_value, currency_value, status_value, p_idempotency_key,
        COALESCE(NULLIF(p_payload->>'occurred_at', '')::TIMESTAMPTZ, NOW()),
        (p_payload->>'amount_scale')::INTEGER, 'manual',
        NULLIF(p_payload->>'source_reference', ''), NULLIF(p_payload->>'correction_reason', ''),
        'user', p_auth_user_id::TEXT
    ) RETURNING * INTO existing;
    RETURN NEXT existing;
END
$function$;

CREATE OR REPLACE FUNCTION record_manual_cost_v1(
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
    predecessor cost_events%ROWTYPE;
    kind_value TEXT;
    source_value UUID;
    currency_value TEXT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    SELECT * INTO existing FROM cost_events
    WHERE workspace_id = p_workspace_id AND idempotency_key = p_idempotency_key FOR UPDATE;
    IF FOUND THEN
        IF existing.project_id <> p_project_id THEN RAISE EXCEPTION 'manual cost idempotency conflict'; END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM projects WHERE id = p_project_id AND workspace_id = p_workspace_id) THEN
        RAISE EXCEPTION 'manual cost project is invalid';
    END IF;
    kind_value := lower(p_payload->>'event_kind');
    source_value := NULLIF(p_payload->>'source_event_id', '')::UUID;
    currency_value := upper(btrim(p_payload->>'currency'));
    IF kind_value NOT IN ('source', 'adjustment')
       OR (p_payload->>'amount')::NUMERIC < 0
       OR currency_value !~ '^[A-Z0-9]{3,12}$'
       OR (p_payload->>'amount_scale')::INTEGER NOT BETWEEN 0 AND 6 THEN
        RAISE EXCEPTION 'manual cost fields are invalid';
    END IF;
    IF kind_value = 'adjustment' THEN
        SELECT * INTO predecessor FROM cost_events
        WHERE id = source_value AND workspace_id = p_workspace_id AND project_id = p_project_id FOR UPDATE;
        IF NOT FOUND OR predecessor.currency <> currency_value
           OR COALESCE(p_payload->'metadata'->>'correction_reason', '') = '' THEN
            RAISE EXCEPTION 'manual cost predecessor is invalid';
        END IF;
    ELSIF source_value IS NOT NULL THEN
        RAISE EXCEPTION 'manual source cost cannot reference predecessor';
    END IF;
    INSERT INTO cost_events (
        id, workspace_id, project_id, operation, units, unit, amount, currency,
        exchange_rate_snapshot, base_amount, base_currency, status, event_kind,
        source_event_id, allocation_method, idempotency_key, occurred_at, metadata,
        created_by_type, created_by_id, amount_scale
    ) VALUES (
        p_cost_id, p_workspace_id, p_project_id, lower(p_payload->>'operation'),
        (p_payload->>'units')::NUMERIC, lower(p_payload->>'unit'),
        (p_payload->>'amount')::NUMERIC, currency_value, '{}'::jsonb, NULL, NULL,
        lower(p_payload->>'status'), kind_value, source_value, NULL, p_idempotency_key,
        COALESCE(NULLIF(p_payload->>'occurred_at', '')::TIMESTAMPTZ, NOW()),
        p_payload->'metadata', 'user', p_auth_user_id::TEXT,
        (p_payload->>'amount_scale')::INTEGER
    ) RETURNING * INTO existing;
    RETURN NEXT existing;
END
$function$;

CREATE OR REPLACE FUNCTION record_manual_content_cost_v1(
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
    predecessor content_cost_events%ROWTYPE;
    event_kind_value TEXT;
    source_value UUID;
    currency_value TEXT;
    amount_value BIGINT;
BEGIN
    PERFORM assert_workspace_write_access_v2(p_workspace_id, p_auth_user_id);
    IF jsonb_typeof(p_payload) <> 'object'
       OR jsonb_typeof(COALESCE(p_payload->'metadata', '{}'::jsonb)) <> 'object' THEN
        RAISE EXCEPTION 'manual content cost payload is invalid';
    END IF;
    SELECT * INTO existing FROM content_cost_events
    WHERE workspace_id = p_workspace_id AND idempotency_key = p_payload->>'idempotency_key'
    FOR UPDATE;
    IF FOUND THEN
        IF existing.project_id <> p_project_id THEN RAISE EXCEPTION 'content cost idempotency conflict'; END IF;
        RETURN NEXT existing;
        RETURN;
    END IF;
    PERFORM assert_content_entity_v5(
        p_workspace_id, p_project_id, lower(COALESCE(p_payload->>'entity_type', '')),
        NULLIF(p_payload->>'entity_id', '')::UUID
    );
    event_kind_value := lower(COALESCE(p_payload->>'event_kind', ''));
    source_value := NULLIF(p_payload->>'source_event_id', '')::UUID;
    amount_value := (p_payload->>'amount_minor')::BIGINT;
    currency_value := upper(btrim(p_payload->>'currency'));
    IF event_kind_value NOT IN ('incurred', 'adjustment')
       OR amount_value IS NULL OR amount_value < 0
       OR currency_value !~ '^[A-Z0-9]{3,12}$' THEN
        RAISE EXCEPTION 'manual content cost fields are invalid';
    END IF;
    IF event_kind_value = 'adjustment' THEN
        SELECT * INTO predecessor FROM content_cost_events
        WHERE id = source_value AND workspace_id = p_workspace_id AND project_id = p_project_id
        FOR UPDATE;
        IF NOT FOUND OR predecessor.currency <> currency_value
           OR COALESCE(p_payload->'metadata'->>'correction_reason', '') = '' THEN
            RAISE EXCEPTION 'manual content cost predecessor is invalid';
        END IF;
    ELSIF source_value IS NOT NULL THEN
        RAISE EXCEPTION 'manual incurred content cost cannot reference predecessor';
    END IF;
    INSERT INTO content_cost_events (
        id, workspace_id, project_id, entity_type, entity_id, event_kind,
        component, provider, model, quantity, unit, amount_minor, currency,
        source_event_id, idempotency_key, metadata, created_by_type, created_by_id, amount_scale
    ) VALUES (
        p_event_id, p_workspace_id, p_project_id, lower(p_payload->>'entity_type'),
        (p_payload->>'entity_id')::UUID, event_kind_value,
        lower(p_payload->>'component'), NULLIF(btrim(p_payload->>'provider'), ''),
        NULLIF(btrim(p_payload->>'model'), ''), COALESCE((p_payload->>'quantity')::NUMERIC, 1),
        COALESCE(NULLIF(p_payload->>'unit', ''), 'operation'), amount_value,
        currency_value, source_value, p_payload->>'idempotency_key',
        p_payload->'metadata', 'user', p_auth_user_id::TEXT,
        (p_payload->>'amount_scale')::INTEGER
    ) RETURNING * INTO existing;
    RETURN NEXT existing;
END
$function$;

COMMIT;
