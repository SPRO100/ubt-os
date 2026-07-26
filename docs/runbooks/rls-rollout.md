# RLS rollout and rollback runbook

This runbook applies the Phase 1 deny-by-default database boundary. It is not
a production deployment record. Record the operator, UTC timestamps, commit
SHA, database project, backup paths, and probe results in the change ticket.

## Preconditions

- Gateway commit includes PR 32 or later.
- Production dashboard was built with
  `VITE_DASHBOARD_BFF_ENABLED=true`.
- `SUPABASE_SERVICE_KEY` exists only in the gateway environment.
- `DASHBOARD_ALLOWED_USER_IDS` contains only approved immutable user IDs.
- TLS is active and `SESSION_COOKIE_SECURE=true`.
- No JavaScript asset from `npm run check:bff-bundle` contains a forbidden
  direct-access marker.
- `pg_dump`, `pg_restore`, `psql`, `openssl`, and `sha256sum` are available.
- Backup storage is separate from the database host.

Do not proceed if a dashboard screen still needs the rollback artifact or if
the service-role BFF smoke test is not green.

## 1. Preflight inventory

Use an owner/migration connection, not a browser key:

```bash
export DATABASE_URL='postgresql://...'
psql "$DATABASE_URL" --set=ON_ERROR_STOP=1 <<'SQL'
SELECT current_database(), current_user, version();

SELECT c.relkind, n.nspname, c.relname, c.relrowsecurity, c.relforcerowsecurity
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relkind IN ('r', 'p', 'v', 'm', 'S')
ORDER BY c.relkind, c.relname;

SELECT schemaname, tablename, policyname, roles, cmd, permissive
FROM pg_policies
WHERE schemaname = 'public'
ORDER BY tablename, policyname;

SELECT grantee, table_name, privilege_type
FROM information_schema.role_table_grants
WHERE table_schema = 'public'
  AND grantee IN ('anon', 'authenticated', 'service_role')
ORDER BY grantee, table_name, privilege_type;
SQL
```

Save the output with the change record. Unexpected policies are not deleted by
the migration, but they must be reviewed before later re-granting any browser
role.

## 2. Encrypted backup

Use a new high-entropy passphrase from the secret manager:

```bash
export BACKUP_ENCRYPTION_PASSPHRASE='...'
export BACKUP_DIR='/secure/ubt-os-backups/rls-2026-07-26'
bash scripts/backup-before-migration.sh
```

The script writes no plaintext dump. It creates:

- an encrypted custom-format full dump;
- an encrypted schema-only snapshot;
- a SHA-256 manifest;
- an automatic `pg_restore --list` verification.

Copy all three files to encrypted off-host storage. From that copy, verify:

```bash
cd /path/to/off-host-copy
sha256sum --check ubt-os-*.sha256
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 \
  -pass env:BACKUP_ENCRYPTION_PASSPHRASE \
  -in ubt-os-*.dump.enc | pg_restore --list >/dev/null
```

Do not continue until both commands succeed.

## 3. BFF smoke test before RLS

With an allowlisted operator:

- sign in and refresh the session;
- load counts, projects, accounts, videos, metrics, and knowledge;
- create a disposable account and assign/unassign it;
- create, rename, and delete a disposable project;
- confirm provider errors expose only sanitized API errors;
- confirm the audit log contains trace ID, user ID, operation, and count.

Use unique idempotency keys and remove only the disposable records through the
BFF.

## 4. Apply

Point `RLS_BACKUP_MANIFEST` at the locally verified manifest:

```bash
export RLS_BACKUP_MANIFEST='/secure/ubt-os-backups/rls-2026-07-26/ubt-os-....sha256'
bash scripts/apply-rls-migration.sh
```

The wrapper refuses to run without a manifest and verifies both encrypted
artifacts before invoking `psql` with `ON_ERROR_STOP=1`.

## 5. Post-migration probes

Run the BFF smoke test again. Then verify the catalog:

```bash
psql "$DATABASE_URL" --set=ON_ERROR_STOP=1 <<'SQL'
SELECT count(*) AS tables_without_rls
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relkind IN ('r', 'p')
  AND NOT EXISTS (
      SELECT 1
      FROM pg_depend d
      WHERE d.classid = 'pg_class'::regclass
        AND d.objid = c.oid
        AND d.deptype = 'e'
  )
  AND NOT c.relrowsecurity;

SELECT grantee, count(*) AS remaining_grants
FROM information_schema.role_table_grants
WHERE table_schema = 'public'
  AND grantee IN ('anon', 'authenticated')
GROUP BY grantee;

SELECT grantee, count(*) AS service_grants
FROM information_schema.role_table_grants
WHERE table_schema = 'public'
  AND grantee = 'service_role'
GROUP BY grantee;
SQL
```

Expected:

- `tables_without_rls = 0` for application-owned tables;
- no `anon` or `authenticated` table grants;
- `service_role` grants exist;
- every dashboard BFF read/write probe remains green.

Observe API errors, mutation conflicts, latency, and Supabase logs for at least
one full operator cycle.

## 6. Emergency rollback

Stop new mutations first. Do not repurpose an in-flight idempotency key.

```bash
export CONFIRM_RLS_ROLLBACK='restore-legacy-browser-access'
bash scripts/rollback-rls-migration.sh
```

Verify direct legacy reads and writes with a disposable record, then publish
the retained default dashboard artifact if the BFF itself must be rolled back.
Record that anonymous/authenticated database access is open again.

Unset the confirmation immediately:

```bash
unset CONFIRM_RLS_ROLLBACK
```

## 7. Restore drill

Restore into a separate empty database, never over production:

```bash
export RESTORE_DATABASE_URL='postgresql://.../ubt_restore_drill'
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 \
  -pass env:BACKUP_ENCRYPTION_PASSPHRASE \
  -in ubt-os-....dump.enc \
  | pg_restore --exit-on-error --no-owner --no-privileges \
      --dbname="$RESTORE_DATABASE_URL"
```

Run row counts and representative BFF queries against the restored database.
Record recovery time and delete the drill database only after verification.
