# Security audit and Telegram identity rollout

This runbook installs the Phase 1 durable audit and Telegram identity
foundation. It does not expose a Telegram webhook or enable bot commands.
Record the operator, UTC timestamps, commit SHA, Supabase project, backup
paths, flag values, and probe results in the change ticket.

## Preconditions

- TLS, the dashboard BFF, the immutable dashboard user allowlist, and
  deny-by-default RLS are already verified.
- `SUPABASE_SERVICE_KEY` exists only in the API environment.
- `SECURITY_AUDIT_V2=false`.
- `pg_dump`, `pg_restore`, `psql`, `openssl`, and `sha256sum` are available.
- Backup storage is encrypted, off-host, and access controlled.
- No public Telegram route or command handler is enabled.

## 1. Encrypted backup

Use a new passphrase from the secret manager:

```bash
export DATABASE_URL='postgresql://...'
export BACKUP_ENCRYPTION_PASSPHRASE='...'
export BACKUP_DIR='/secure/ubt-os-backups/security-foundation-2026-07-26'
bash scripts/backup-before-migration.sh
```

Copy the encrypted dump, encrypted schema snapshot, and SHA-256 manifest to
off-host storage. Verify the copied manifest and confirm that the dump can be
listed:

```bash
cd /path/to/off-host-copy
sha256sum --check ubt-os-*.sha256
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 \
  -pass env:BACKUP_ENCRYPTION_PASSPHRASE \
  -in ubt-os-*.dump.enc | pg_restore --list >/dev/null
```

Do not continue until both checks pass.

## 2. Apply the additive schema

Point the wrapper at the verified local manifest:

```bash
export SECURITY_FOUNDATION_BACKUP_MANIFEST='/secure/ubt-os-backups/security-foundation-2026-07-26/ubt-os-....sha256'
bash scripts/apply-security-foundation-migration.sh
```

The script verifies every artifact in the manifest and applies migration 15
transactionally with `ON_ERROR_STOP=1`. Re-running it is safe.

## 3. Catalog and access probes

Use the owner connection to verify the catalog:

```bash
psql "$DATABASE_URL" --set=ON_ERROR_STOP=1 <<'SQL'
SELECT relname, relrowsecurity, relforcerowsecurity
FROM pg_class
WHERE relname IN (
  'security_audit_events',
  'telegram_identity_bindings'
)
ORDER BY relname;

SELECT grantee, table_name, privilege_type
FROM information_schema.role_table_grants
WHERE table_schema = 'public'
  AND table_name IN (
    'security_audit_events',
    'telegram_identity_bindings'
  )
ORDER BY grantee, table_name, privilege_type;
SQL
```

Expected:

- both tables have RLS enabled and forced;
- `anon` and `authenticated` have no privileges;
- `service_role` has only the grants documented in ADR 0015;
- an `anon` query is rejected;
- an attempted audit `UPDATE` or `DELETE` is rejected by the append-only
  trigger.

With the API environment loaded, also run:

```bash
export SECURITY_AUDIT_V2=true
python -m ubt_os.cli.security_foundation
```

The command prints status only and never table rows.

## 4. Staged API rollout

Deploy first with the durable flag disabled:

```bash
export SECURITY_AUDIT_V2=false
unset REQUIRE_SECURITY_AUDIT_V2
bash scripts/security-foundation-preflight.sh
docker compose up -d --force-recreate api
```

Confirm liveness, an authenticated dashboard read, and one disposable
idempotent mutation. Then enable the durable sink:

```bash
export SECURITY_AUDIT_V2=true
export REQUIRE_SECURITY_AUDIT_V2=true
bash scripts/security-foundation-preflight.sh
docker compose up -d --force-recreate api
```

Using a new idempotency key, create one disposable account or project through
the BFF. Verify two rows with the same operation and actor:

- `requested` precedes the side effect;
- `succeeded` follows it;
- the trace ID matches the API request;
- `resource_id` starts with `sha256:`;
- neither the raw idempotency key nor an email-shaped account ID occurs in the
  row or metadata.

Replay the same request with the same idempotency key. Confirm that the
business side effect is not repeated and no duplicate audit row is created.
Remove the disposable business record through the BFF and verify its own
audit events.

Run `npm run check:bff-bundle` and confirm the bundle contains no audit table,
identity table, service key, or direct PostgREST marker.

## 5. Telegram identity safety

Do not populate bindings until the human identity and future workspace
membership have both been verified. Never authorize by Telegram username,
chat title, phone number, or message text.

Before a future bot rollout, its handler must:

1. verify the Telegram webhook secret;
2. use the numeric `from.id`, not a username;
3. resolve an active `telegram_identity_bindings` row server-side;
4. require active workspace membership and policy permission;
5. write an audit intent before any state change;
6. reject unbound, revoked, malformed, or ambiguous identities.

No Telegram command is accepted by this Phase 1 rollout.

## 6. Emergency application rollback

Stop new BFF mutations, then:

```bash
export SECURITY_AUDIT_V2=false
unset REQUIRE_SECURITY_AUDIT_V2
bash scripts/security-foundation-preflight.sh
docker compose up -d --force-recreate api
```

The API returns to the structured-log sink. Leave both tables in place so
history is preserved and forward recovery remains possible.

## 7. Empty-schema compensation

Use this only before any event or binding exists:

```bash
export SECURITY_AUDIT_V2=false
export CONFIRM_SECURITY_FOUNDATION_ROLLBACK='drop-empty-security-foundation'
bash scripts/rollback-security-foundation-migration.sh
unset CONFIRM_SECURITY_FOUNDATION_ROLLBACK
```

The rollback refuses to drop either table when either contains a row. Never
truncate production audit or identity history to make this command pass.
