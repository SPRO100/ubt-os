# Phase 2 server tasks and durable jobs rollout

This runbook installs the operational Phase 2 schema without modifying or
deleting legacy task, project, workflow, or publication data. Record operator,
reviewer, UTC timestamps, commit SHA, database target, encrypted backup
artifacts, feature flags, disposable IDs, and sanitized probe outcomes.

## Preconditions

- Migration 16 and its domain preflight are green.
- `DOMAIN_V2=false`.
- Phase 1 repository security gate is green.
- Environment-specific Phase 1 external checks are green before a public
  production pilot.
- `pg_dump`, `pg_restore`, `psql`, `openssl`, and `sha256sum` are installed.

## 1. Backup

```bash
export DATABASE_URL='postgresql://...'
export BACKUP_ENCRYPTION_PASSPHRASE='...'
export BACKUP_DIR='/secure/ubt-os-backups/phase2-operations-2026-07-26'
bash scripts/backup-before-migration.sh
```

Copy the encrypted dump, encrypted schema snapshot, and checksum manifest to
off-host storage. Verify the copied checksums and run `pg_restore --list`
against the decrypted stream before continuing.

## 2. Apply migration

```bash
export PHASE2_OPERATIONS_BACKUP_MANIFEST='/secure/ubt-os-backups/phase2-operations-2026-07-26/ubt-os-....sha256'
bash scripts/apply-phase2-operations-migration.sh
```

Migration 17 is additive and transactional. Apply it twice in a disposable
clone to confirm idempotency before production.

## 3. Schema preflight

Load server-only Supabase environment and run:

```bash
export DOMAIN_V2=true
python -m ubt_os.cli.domain_foundation
python -m ubt_os.cli.phase2_operations
```

Expected operational output:

```json
{"operational_schema":"ok","operational_tables":4}
```

Confirm `anon` cannot read the tables, active members see only their workspace,
and authenticated browser roles cannot insert, update, or delete.

## 4. Dark deploy

```bash
export DOMAIN_V2=false
unset REQUIRE_DOMAIN_V2
bash scripts/domain-foundation-preflight.sh
docker compose up -d --force-recreate api nginx
```

Canonical task routes must return `404`; legacy behavior remains available.

## 5. Canary

Enable the canonical API only for the controlled deployment:

```bash
export DOMAIN_V2=true
export REQUIRE_DOMAIN_V2=true
bash scripts/domain-foundation-preflight.sh
docker compose up -d --force-recreate api nginx
```

With disposable owner/editor/viewer/outsider identities:

1. Create a task and replay the same request/key.
2. Confirm one row, version `1`, and two audit outcomes.
3. Confirm viewer mutation and outsider read are denied.
4. Reject and soft-archive one disposable task.
5. Approve another task and confirm the task update plus job insert are atomic.
6. Close the worker process/connection.
7. Start a new worker instance and claim the same job.
8. Verify a wrong/expired lease cannot heartbeat, complete, or fail the job.
9. Verify heartbeat extension and successful completion.
10. Force a disposable timeout/retry and confirm exponential delay.
11. Exhaust a one-attempt disposable job and confirm its DLQ snapshot.
12. Cancel a running disposable task and confirm the worker lease is invalid.
13. Confirm dashboard task/job polling shows queue and attempt state.

Do not attach a real publication handler during this Phase 2 canary.

## 6. Runtime rollback

```bash
export DOMAIN_V2=false
unset REQUIRE_DOMAIN_V2
bash scripts/domain-foundation-preflight.sh
docker compose up -d --force-recreate api nginx
```

Retain all task/job history for analysis. Do not truncate operational data.

## 7. Empty-schema compensation

Only before any task or job exists:

```bash
export DOMAIN_V2=false
export CONFIRM_PHASE2_OPERATIONS_ROLLBACK='drop-empty-phase2-operations'
bash scripts/rollback-phase2-operations-migration.sh
unset CONFIRM_PHASE2_OPERATIONS_ROLLBACK
```

The wrapper refuses compensation while the domain flag is enabled, and SQL
refuses to drop any table once operational data exists.
