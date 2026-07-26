-- Compensation for 15_security_audit_telegram_identity.sql.
-- Audit/identity history is never discarded implicitly.

BEGIN;

DO $rollback$
DECLARE
    has_rows BOOLEAN;
BEGIN
    IF to_regclass('public.security_audit_events') IS NOT NULL THEN
        EXECUTE
            'SELECT EXISTS (SELECT 1 FROM security_audit_events LIMIT 1)'
            INTO has_rows;
        IF has_rows THEN
            RAISE EXCEPTION
                'Rollback blocked: security audit events exist';
        END IF;
    END IF;
    IF to_regclass('public.telegram_identity_bindings') IS NOT NULL THEN
        EXECUTE
            'SELECT EXISTS (SELECT 1 FROM telegram_identity_bindings LIMIT 1)'
            INTO has_rows;
        IF has_rows THEN
            RAISE EXCEPTION
                'Rollback blocked: Telegram identity bindings exist';
        END IF;
    END IF;
END
$rollback$;

DO $drop_trigger$
BEGIN
    IF to_regclass('public.security_audit_events') IS NOT NULL THEN
        DROP TRIGGER IF EXISTS security_audit_events_append_only
            ON security_audit_events;
    END IF;
END
$drop_trigger$;

DROP FUNCTION IF EXISTS prevent_security_audit_event_mutation();
DROP TABLE IF EXISTS telegram_identity_bindings;
DROP TABLE IF EXISTS security_audit_events;

COMMIT;
