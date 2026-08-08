# Backup and restore runbook

Status: repository evidence only (E1). The scripts below are real and
verified by real execution against a live PostgreSQL 16 in CI/local gates
(`tests/test_backup_restore_scripts.py`); off-host storage and a full
production restore rehearsal remain deferred (DIR register).

## Scope

Taking an encrypted backup before a migration, and independently verifying
a backup or restore rather than trusting a script's own internal check.

## Prerequisites (names only)

- `DATABASE_URL`
- `BACKUP_ENCRYPTION_PASSPHRASE`
- `BACKUP_DIR` (defaults to a local path; off-host copy is a separate,
  deferred step — see the Deferred Infrastructure Register)

## Procedure — backup

1. Run `scripts/backup-before-migration.sh`. It produces three files: a
   `.dump.enc` (data), a `.schema.sql.enc` (schema), and a `.sha256`
   manifest, all AES-256-CBC/PBKDF2 encrypted.
2. The script's own `ERR` trap removes any partial artifact if `pg_dump`
   fails partway — a failed backup never leaves a file indistinguishable
   from a real one. Verified directly in
   `tests/test_backup_restore_scripts.py::test_backup_never_leaves_a_partial_artifact_when_pg_dump_cannot_connect`.

## Procedure — restore rehearsal

`scripts/rehearse-phase9-backup-restore.sh` performs an isolated,
non-destructive rehearsal: `pg_dump` from the source, `pg_restore
--exit-on-error` into a separately named, confirmed-empty target, then
verifies row counts and that RLS (`relrowsecurity AND relforcerowsecurity`)
survived the restore. It refuses to run if `SOURCE_DATABASE_URL` and
`RESTORE_DATABASE_URL` are the same, and never issues `DROP DATABASE` or
`createdb` itself — the target must already exist and be empty.

## Verification

Never trust a script's own internal check — re-verify independently, the
same way `test_backup_restore_scripts.py` does:

1. `sha256sum --check <manifest>.sha256` against the encrypted artifacts.
2. Decrypt: `openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass
   pass:<passphrase> -in <file>.dump.enc`.
3. `pg_restore --list` against the decrypted stream — a real dump's table of
   contents always names at least the schema-creation entries; an empty or
   corrupt archive lists nothing.

## Rollback

A backup produces no state to roll back — it is read-only against the
source database by construction (`pg_dump` never writes). If a restore
rehearsal's target database needs to be discarded, drop that specific
target database only, never the source.
