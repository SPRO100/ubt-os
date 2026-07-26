# Phase 2 domain foundation rollout

This runbook installs and canaries the canonical workspace/project model
without switching legacy `vertical_configs` consumers. Record operator,
reviewer, UTC timestamps, commit SHA, Supabase project, backup artifacts, flag
values, test identities, and sanitized probe results.

## Preconditions

- The Phase 1 repository security gate is green.
- Production Phase 1 external checks required for a public pilot are green.
- TLS, BFF session verification, user allowlist, RLS, durable audit, and
  encrypted backups are active.
- `DOMAIN_V2=false`.
- `pg_dump`, `pg_restore`, `psql`, `openssl`, and `sha256sum` are installed.
- The canary owner, editor, viewer, and outsider are non-production test
  Supabase Auth users.

## 1. Backup

```bash
export DATABASE_URL='postgresql://...'
export BACKUP_ENCRYPTION_PASSPHRASE='...'
export BACKUP_DIR='/secure/ubt-os-backups/domain-v2-2026-07-26'
bash scripts/backup-before-migration.sh
```

Copy the encrypted dump, encrypted schema snapshot, and checksum manifest to
off-host storage. From the copy, run:

```bash
cd /path/to/off-host-copy
sha256sum --check ubt-os-*.sha256
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 \
  -pass env:BACKUP_ENCRYPTION_PASSPHRASE \
  -in ubt-os-*.dump.enc | pg_restore --list >/dev/null
```

Do not continue until both checks pass.

## 2. Apply migration

```bash
export DOMAIN_FOUNDATION_BACKUP_MANIFEST='/secure/ubt-os-backups/domain-v2-2026-07-26/ubt-os-....sha256'
bash scripts/apply-domain-foundation-migration.sh
```

The migration is additive and transactional. It does not modify
`vertical_configs` or any legacy agent table.

## 3. Schema preflight

Load the server-only Supabase environment and run:

```bash
export DOMAIN_V2=true
python -m ubt_os.cli.domain_foundation
```

Expected output contains only normalized status/counts:

```json
{"domain_schema":"ok","monetization_models":11,"required_roles":4,"tenant_tables":9}
```

Confirm the role and monetization rows exactly match ADR 0016. Confirm
`policy_versions` rejects `UPDATE` and `DELETE`.

## 4. Staged deploy

For the current release, complete
`docs/runbooks/phase2-operations-rollout.md` through its migration and schema
preflight before using the combined deploy preflight below. This preserves the
original migration-16 verification while ensuring the now-required
server-task/job schema is present before `DOMAIN_V2=true`.

First deploy with the routes hidden:

```bash
export DOMAIN_V2=false
unset REQUIRE_DOMAIN_V2
bash scripts/domain-foundation-preflight.sh
docker compose up -d --force-recreate api
```

Confirm `/api/v1/workspaces` returns `404` even to an authenticated operator.
Legacy project/dashboard behavior must be unchanged.

Then enable:

```bash
export DOMAIN_V2=true
export REQUIRE_DOMAIN_V2=true
bash scripts/domain-foundation-preflight.sh
docker compose up -d --force-recreate api
```

## 5. Domain canary

Through the BFF session and exact dashboard Origin, use a unique
`Idempotency-Key` for each operation:

1. create a disposable workspace;
2. create a project with a complete initial policy;
3. create one market with GEO, language, timezone, and local policy;
4. create one source and offer without secrets in configuration;
5. create one campaign using a seeded monetization model;
6. append policy version 2 with an author and reason.

Replay every request with its original key and payload. Confirm no duplicate
resource or policy version appears. Reuse one key with a different payload
and confirm `409`.

Confirm every mutation has `requested` then `succeeded` audit events, with
pseudonymous resource IDs and no raw key, email, cookie, provider credential,
or JSON secret.

## 6. Isolation probes

- Owner and active editor can read the workspace and create domain resources.
- Viewer can read but receives `403` on mutation.
- Outsider receives `403` from the API and no rows through authenticated RLS.
- `anon` cannot select canonical domain tables.
- A service-role attempt to attach a project from workspace A to a market,
  source, offer, campaign, or policy in workspace B fails its composite FK.
- Direct authenticated writes fail even for an owner.

Use only disposable records and store row counts/IDs, not business payloads,
in the change record.

## 7. Application rollback

Hide only the canonical API:

```bash
export DOMAIN_V2=false
unset REQUIRE_DOMAIN_V2
bash scripts/domain-foundation-preflight.sh
docker compose up -d --force-recreate api
```

Retain all canonical rows and immutable policy history. Legacy
`vertical_configs` paths continue unchanged.

## 8. Empty-schema compensation

This is permitted only before the first workspace is created:

```bash
export DOMAIN_V2=false
export CONFIRM_DOMAIN_FOUNDATION_ROLLBACK='drop-empty-domain-foundation'
bash scripts/rollback-domain-foundation-migration.sh
unset CONFIRM_DOMAIN_FOUNDATION_ROLLBACK
```

The wrapper refuses to run while `DOMAIN_V2` is enabled, and the SQL refuses
to drop the schema when any workspace exists. Never delete or truncate domain
data to make compensation pass.
