# ADR 0012: Encrypted integration credentials with staged cutover

- Status: Accepted
- Date: 2026-07-26
- Phase: 1 — Security P0

## Context

`direct_publish_accounts` stores per-account platform credentials used by the
native publisher and post analytics. The legacy schema stores `access_token`,
`refresh_token`, `platform_user_id`, and `extra_data` as plaintext. Direct
browser access is denied by RLS, but a database read or backup disclosure
would still expose the credential material.

The migration must not remove the legacy readers or plaintext columns before
encrypted-read parity is demonstrated. It must also support key rotation
without reissuing every platform token.

## Decision

The application encrypts the entire credential document with AES-256-GCM:

- `access_token`;
- `refresh_token`;
- `platform_user_id`;
- `extra_data`, because it can contain platform-specific secret material.

The 256-bit keys never enter PostgreSQL. They are provided to server
containers through:

- `INTEGRATION_TOKEN_KEYRING_JSON`;
- `INTEGRATION_TOKEN_ACTIVE_KEY_ID`.

The keyring is a JSON object whose values are URL-safe base64 encodings of
exactly 32 random bytes. Key IDs are non-secret version labels.

Each encryption uses a fresh 96-bit nonce. AEAD associated data contains the
table scope, envelope version, row UUID, account ID, and platform. Copying an
envelope to another account or changing its identity therefore causes
authentication failure.

PostgreSQL stores only:

- `credentials_ciphertext`;
- `credentials_key_id`;
- `credentials_version`;
- `credentials_encrypted_at`;
- `credentials_legacy_compatible`.

`ENCRYPTED_TOKENS_V2=false` selects only the legacy columns.
`ENCRYPTED_TOKENS_V2=true` selects only identity and encrypted-envelope
columns. There is deliberately no per-row plaintext fallback in encrypted
mode.

`credentials_legacy_compatible=true` means the legacy columns still match the
envelope and an immediate flag rollback is safe. The backfill sets this marker
to true. An encrypted-only `put` sets it to false and the schema rollback
refuses to drop encrypted columns while such rows exist.

## Operational interface

`python -m ubt_os.cli.integration_tokens` provides:

- `status` — count-only coverage report;
- `backfill` — dry-run by default, `--apply` to encrypt legacy rows;
- `verify` — authenticate every envelope and compare compatible legacy copies;
- `rotate` — dry-run by default, `--apply` to re-encrypt stale key IDs;
- `put` — read one credential JSON document from stdin, never command-line
  arguments.

No command prints account IDs, tokens, decrypted payloads, or ciphertexts.
Database and cryptographic failures are returned as sanitized messages.

## Rollout

1. Deploy the code with `ENCRYPTED_TOKENS_V2=false`.
2. Create and verify an encrypted database backup.
3. Apply migration 14.
4. Install the keyring and active key in the host secret store.
5. Run backfill dry-run, apply, and verify.
6. Exercise publisher and analytics canaries with encrypted reads.
7. Set `ENCRYPTED_TOKENS_V2=true`.
8. Keep compatible plaintext copies through the parity observation window.

The runtime encrypted query itself never fetches plaintext columns, so the
flag proves the encrypted path rather than silently falling back.

## Rotation

Add the new key alongside the old key, make it active, run rotate dry-run and
apply, verify zero failures, restart consumers, and only then remove the old
key. The old key stays available throughout rollback and in-flight-job
windows.

## Rollback

For a code-path rollback, set `ENCRYPTED_TOKENS_V2=false` and restart
consumers. This is safe only while every used row is
`credentials_legacy_compatible=true`.

Schema compensation is gated by an explicit confirmation and aborts when any
encrypted-only row exists. Reconcile those credentials into legacy columns
before attempting schema rollback. Never delete an old key until verification
shows that no envelope references it.

## Consequences

- A database-only disclosure no longer reveals credentials after plaintext
  copies are retired.
- Key loss is unrecoverable without platform-token reissuance, so key backup
  and rotation discipline are mandatory.
- Phase 1 retains legacy data for parity; removing plaintext copies is a
  later, separately approved cleanup after proven operation.
- OAuth refresh scheduling and broader account token-health lifecycle remain
  part of Phase 6.
