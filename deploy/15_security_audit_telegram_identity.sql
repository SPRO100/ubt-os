-- Phase 1 additive security foundation: append-only audit events and
-- server-only Telegram-to-dashboard identity bindings.
--
-- Run only after scripts/backup-before-migration.sh and with ON_ERROR_STOP=1.

BEGIN;

CREATE TABLE IF NOT EXISTS security_audit_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_key CHAR(64) NOT NULL UNIQUE,
    event_type VARCHAR(100) NOT NULL,
    actor_type VARCHAR(40) NOT NULL,
    actor_id VARCHAR(200),
    trace_id VARCHAR(200) NOT NULL,
    outcome VARCHAR(20) NOT NULL,
    resource_type VARCHAR(100),
    resource_id VARCHAR(200),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT security_audit_event_key_check
        CHECK (event_key ~ '^[0-9a-f]{64}$'),
    CONSTRAINT security_audit_event_type_check
        CHECK (event_type ~ '^[a-z][a-z0-9_.-]{2,99}$'),
    CONSTRAINT security_audit_actor_type_check
        CHECK (actor_type IN (
            'dashboard_user',
            'telegram_user',
            'service',
            'anonymous'
        )),
    CONSTRAINT security_audit_outcome_check
        CHECK (outcome IN ('requested', 'succeeded', 'denied', 'failed')),
    CONSTRAINT security_audit_metadata_object_check
        CHECK (jsonb_typeof(metadata) = 'object')
);

CREATE INDEX IF NOT EXISTS idx_security_audit_events_occurred_at
    ON security_audit_events (occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_security_audit_events_actor
    ON security_audit_events (actor_type, actor_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_security_audit_events_trace
    ON security_audit_events (trace_id);

CREATE OR REPLACE FUNCTION prevent_security_audit_event_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $function$
BEGIN
    RAISE EXCEPTION 'security_audit_events is append-only';
END
$function$;

DROP TRIGGER IF EXISTS security_audit_events_append_only
    ON security_audit_events;
CREATE TRIGGER security_audit_events_append_only
    BEFORE UPDATE OR DELETE ON security_audit_events
    FOR EACH ROW
    EXECUTE FUNCTION prevent_security_audit_event_mutation();

CREATE TABLE IF NOT EXISTS telegram_identity_bindings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    telegram_user_id BIGINT NOT NULL,
    auth_user_id UUID NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    bound_by_user_id UUID,
    bound_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT telegram_identity_user_id_check
        CHECK (telegram_user_id > 0),
    CONSTRAINT telegram_identity_status_check
        CHECK (status IN ('active', 'revoked')),
    CONSTRAINT telegram_identity_revocation_check
        CHECK (
            (status = 'active' AND revoked_at IS NULL)
            OR (status = 'revoked' AND revoked_at IS NOT NULL)
        )
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_telegram_identity_active_telegram_user
    ON telegram_identity_bindings (telegram_user_id)
    WHERE status = 'active';
CREATE UNIQUE INDEX IF NOT EXISTS idx_telegram_identity_active_auth_user
    ON telegram_identity_bindings (auth_user_id)
    WHERE status = 'active';

ALTER TABLE security_audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE security_audit_events FORCE ROW LEVEL SECURITY;
ALTER TABLE telegram_identity_bindings ENABLE ROW LEVEL SECURITY;
ALTER TABLE telegram_identity_bindings FORCE ROW LEVEL SECURITY;

REVOKE ALL PRIVILEGES ON TABLE security_audit_events FROM PUBLIC;
REVOKE ALL PRIVILEGES ON TABLE telegram_identity_bindings FROM PUBLIC;
REVOKE ALL PRIVILEGES ON FUNCTION
    prevent_security_audit_event_mutation() FROM PUBLIC;

DO $permissions$
DECLARE
    browser_role TEXT;
BEGIN
    FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated']
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = browser_role) THEN
            EXECUTE format(
                'REVOKE ALL PRIVILEGES ON TABLE security_audit_events FROM %I',
                browser_role
            );
            EXECUTE format(
                'REVOKE ALL PRIVILEGES ON TABLE telegram_identity_bindings FROM %I',
                browser_role
            );
            EXECUTE format(
                'REVOKE ALL PRIVILEGES ON FUNCTION '
                'prevent_security_audit_event_mutation() FROM %I',
                browser_role
            );
        END IF;
    END LOOP;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT SELECT, INSERT ON TABLE security_audit_events TO service_role;
        GRANT SELECT, INSERT, UPDATE ON TABLE
            telegram_identity_bindings TO service_role;
    END IF;
END
$permissions$;

COMMIT;
