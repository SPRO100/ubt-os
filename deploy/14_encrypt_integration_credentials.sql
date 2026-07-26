-- Phase 1 additive envelope-encryption columns for integration credentials.
-- Existing plaintext columns stay intact until encrypted-read parity is proven.
-- Apply only after scripts/backup-before-migration.sh with ON_ERROR_STOP=1.

BEGIN;

ALTER TABLE direct_publish_accounts
    ADD COLUMN IF NOT EXISTS credentials_ciphertext TEXT,
    ADD COLUMN IF NOT EXISTS credentials_key_id VARCHAR(64),
    ADD COLUMN IF NOT EXISTS credentials_version SMALLINT,
    ADD COLUMN IF NOT EXISTS credentials_encrypted_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS credentials_legacy_compatible BOOLEAN
        NOT NULL DEFAULT TRUE;

DO $migration$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'direct_publish_accounts'::regclass
          AND conname = 'direct_publish_accounts_encrypted_credentials_check'
    ) THEN
        ALTER TABLE direct_publish_accounts
            ADD CONSTRAINT direct_publish_accounts_encrypted_credentials_check
            CHECK (
                (
                    credentials_ciphertext IS NULL
                    AND credentials_key_id IS NULL
                    AND credentials_version IS NULL
                    AND credentials_encrypted_at IS NULL
                )
                OR
                (
                    credentials_ciphertext IS NOT NULL
                    AND length(credentials_ciphertext) >= 40
                    AND credentials_key_id IS NOT NULL
                    AND credentials_key_id ~
                        '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$'
                    AND credentials_version = 1
                    AND credentials_encrypted_at IS NOT NULL
                )
            );
    END IF;
END
$migration$;

CREATE INDEX IF NOT EXISTS
    idx_direct_publish_accounts_credentials_key
    ON direct_publish_accounts (credentials_key_id)
    WHERE credentials_ciphertext IS NOT NULL;

COMMENT ON COLUMN direct_publish_accounts.credentials_ciphertext IS
    'URL-safe base64 AES-256-GCM envelope; secret material, never expose';
COMMENT ON COLUMN direct_publish_accounts.credentials_key_id IS
    'Server-side keyring ID used to decrypt and rotate the envelope';
COMMENT ON COLUMN direct_publish_accounts.credentials_version IS
    'Application credential-envelope version; currently 1';
COMMENT ON COLUMN direct_publish_accounts.credentials_legacy_compatible IS
    'True only while plaintext legacy columns contain a rollback-compatible copy';

COMMIT;
