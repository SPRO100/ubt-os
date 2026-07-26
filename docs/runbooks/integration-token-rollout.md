# Integration token encryption rollout and rollback

This runbook migrates `direct_publish_accounts` without deleting the legacy
columns or interrupting the existing publisher.

## Preconditions

- Run from the repository root on the application host.
- Load `DATABASE_URL`, `SUPABASE_URL`, and `SUPABASE_SERVICE_KEY` from the host
  secret store.
- Keep `ENCRYPTED_TOKENS_V2=false` during schema migration and backfill.
- Confirm publisher and analytics queues can be paused for the short flag
  cutover window.
- Never paste platform tokens or the keyring into command-line arguments.

## 1. Create the keyring

Generate 32 random bytes with the host secret-management tooling. One
portable option is:

```bash
openssl rand -base64 32 | tr '+/' '-_'
```

Store the result as a URL-safe base64 value in a JSON keyring, for example
under key ID `2026-07-a`. Put both variables only in the host secret store:

```text
INTEGRATION_TOKEN_KEYRING_JSON={"2026-07-a":"<base64-32-byte-key>"}
INTEGRATION_TOKEN_ACTIVE_KEY_ID=2026-07-a
```

Back up the keyring separately from the database. Restrict it to the service
account. Do not commit, log, message, or include it in a dashboard bundle.

## 2. Encrypted database backup

```bash
export BACKUP_DIR=/var/backups/ubt-os
bash scripts/backup-before-migration.sh
```

Copy the printed manifest path into:

```bash
export INTEGRATION_TOKENS_BACKUP_MANIFEST=/var/backups/ubt-os/<manifest>.sha256
```

## 3. Apply additive schema

```bash
bash scripts/apply-integration-token-migration.sh
```

The migration is idempotent and adds only envelope metadata. It leaves every
legacy credential column untouched.

## 4. Backfill

First inspect counts:

```bash
python -m ubt_os.cli.integration_tokens status
python -m ubt_os.cli.integration_tokens backfill
```

Pause publication and analytics consumers, then apply:

```bash
python -m ubt_os.cli.integration_tokens backfill --apply
python -m ubt_os.cli.integration_tokens verify
```

`verify` must exit zero with `missing=0`, `decrypt_failed=0`, and
`legacy_mismatch=0`. Its JSON output contains counts only.

## 5. Encrypted-read canary

On one consumer instance:

```bash
export ENCRYPTED_TOKENS_V2=true
bash scripts/integration-token-preflight.sh
```

Run one low-risk direct-publish canary and one analytics sync. Confirm:

- the expected platform account was used;
- no credential error appears;
- no token or decrypted `extra_data` appears in logs;
- the publisher's real status is unchanged by this migration.

Then enable `ENCRYPTED_TOKENS_V2=true` for all `agents` instances and restart
them. Resume queues and observe errors through at least one normal scheduling
cycle.

## 6. Add or replace a credential

During the parity window, include `--keep-legacy-copy` so flag rollback remains
safe:

```bash
secret_file="$(mktemp)"
chmod 600 "${secret_file}"
editor "${secret_file}"
python -m ubt_os.cli.integration_tokens put \
  --account-id account-1 \
  --platform instagram \
  --keep-legacy-copy <"${secret_file}"
rm -f -- "${secret_file}"
```

The stdin JSON shape is:

```json
{
  "access_token": "<secret>",
  "refresh_token": "<optional-secret>",
  "platform_user_id": "<optional-id>",
  "extra_data": {"ig_user_id": "<id>"},
  "platform_username": "<optional-display-name>",
  "token_expires_at": "<optional-ISO-8601>"
}
```

After the parity window, omitting `--keep-legacy-copy` creates an
encrypted-only row and clears its legacy credential fields. That step is not
part of the initial Phase 1 rollout.

## 7. Rotate the encryption key

1. Add the new key to the keyring without removing the old one.
2. Point `INTEGRATION_TOKEN_ACTIVE_KEY_ID` at the new key ID.
3. Run:

```bash
python -m ubt_os.cli.integration_tokens rotate
python -m ubt_os.cli.integration_tokens rotate --apply
python -m ubt_os.cli.integration_tokens verify
```

4. Restart consumers with the updated keyring.
5. Verify status and normal canaries.
6. Remove the old key only when no envelope references it and the observation
   window is complete.

All rotation operations are resumable: rows already on the active key are
skipped.

## Immediate code-path rollback

Pause consumers, verify that affected rows retain compatible legacy copies,
then:

```bash
export ENCRYPTED_TOKENS_V2=false
docker compose up -d --force-recreate agents
```

Do not use this rollback after an encrypted-only credential replacement until
that credential is reconciled into the legacy columns.

## Schema rollback

Schema rollback is normally unnecessary. If it is required:

```bash
export ENCRYPTED_TOKENS_V2=false
export CONFIRM_INTEGRATION_TOKEN_ROLLBACK=drop-encrypted-token-columns
bash scripts/rollback-integration-token-migration.sh
```

The SQL aborts if any row is marked encrypted-only. Restore/reconcile those
rows first; never bypass the guard and never delete credential history merely
to force a rollback.
