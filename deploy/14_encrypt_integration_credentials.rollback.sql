-- Compensation for 14_encrypt_integration_credentials.sql.
-- This aborts if any row no longer has a rollback-compatible legacy copy.

BEGIN;

DO $rollback$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM direct_publish_accounts
        WHERE credentials_ciphertext IS NOT NULL
          AND NOT credentials_legacy_compatible
    ) THEN
        RAISE EXCEPTION
            'Rollback blocked: encrypted-only credential rows exist';
    END IF;
END
$rollback$;

DROP INDEX IF EXISTS idx_direct_publish_accounts_credentials_key;

ALTER TABLE direct_publish_accounts
    DROP CONSTRAINT IF EXISTS
        direct_publish_accounts_encrypted_credentials_check,
    DROP COLUMN IF EXISTS credentials_ciphertext,
    DROP COLUMN IF EXISTS credentials_key_id,
    DROP COLUMN IF EXISTS credentials_version,
    DROP COLUMN IF EXISTS credentials_encrypted_at,
    DROP COLUMN IF EXISTS credentials_legacy_compatible;

COMMIT;
