# ADR 0010: Phase 1 deny-by-default RLS boundary

- Status: proposed for staged rollout
- Date: 2026-07-26
- Base commit: `309a73a`
- Scope: all application-owned PostgreSQL objects in `public`

## Context

The dashboard now has authenticated BFF parity for every current Supabase read
and account/project write. The production BFF bundle contains no direct
PostgREST endpoint or credential marker, so browser database access can be
revoked without silently breaking a remaining UI call.

The repository defines 40 current business tables across independent SQL
files, seven distinct views, sequences, and application functions. Production
may contain additional application-owned objects because the legacy patches
were not managed by one migration tool. An explicit list alone could therefore
leave an untracked table exposed.

The full workspace/member model belongs to Phase 2. Creating permissive
authenticated policies before that ownership model exists would fabricate
tenant isolation. Phase 1 still requires that anonymous users cannot read
business data.

## Decision

`deploy/13_enable_rls.sql` dynamically discovers application-owned objects in
the `public` schema and excludes extension-owned objects through `pg_depend`.
In one transaction it:

- enables and forces RLS on ordinary and partitioned tables;
- creates no permissive policies;
- revokes all table/view, sequence, and routine privileges from `PUBLIC`,
  `anon`, and `authenticated`;
- explicitly grants the same application objects to `service_role`;
- applies equivalent default privileges for future objects created by the
  migration owner.

Views are closed explicitly because an owner-rights view can otherwise bypass
underlying table RLS. Public routines are closed because RPC and
`SECURITY DEFINER` functions are separate data-exposure paths. Sequences are
closed because inserts can depend on them.

The migration is idempotent. It protects newly discovered application objects
on a repeat run and never drops a table, row, policy, view, function, or
sequence.

`deploy/13_enable_rls.rollback.sql` is a separate emergency rollback. It
disables `FORCE/ENABLE RLS` and restores the broad `anon`/`authenticated`
legacy grants required by the retained non-BFF dashboard. Running it is a
security regression and is intentionally gated by the wrapper script.

## Verification

CI starts PostgreSQL 16 and applies the migration twice to a fixture that
mimics Supabase grants. It proves:

- RLS and FORCE RLS are enabled;
- `anon` cannot select, insert, execute an RPC, or read a view;
- `authenticated` has the same deny-by-default behavior;
- `service_role` can read, insert, use sequences, and execute the server
  function;
- the rollback disables RLS and restores legacy browser access.

Static tests also keep the repository schema inventory, extension exclusion,
encrypted backup gate, checksum verification, and explicit rollback in scope.

## Phase boundary

This decision satisfies the immediate Phase 1 gate that `anon` cannot read
business data. It does not claim that owner/member/outsider workspace policies
exist. Those policies require Phase 2 `workspaces`, `workspace_members`, roles,
and ownership foreign keys. Until that migration is complete, even an
authenticated Supabase browser role is denied and must use the allowlisted
BFF.

The current `service_role` remains intentionally broad and server-only. Later
worker-specific roles may narrow it after canonical jobs and ownership exist;
that change must not weaken this browser boundary.

## Rollout

Follow `docs/runbooks/rls-rollout.md`. The mandatory order is:

1. create and validate encrypted full/schema backups;
2. copy them off-host;
3. deploy and smoke-test the gateway plus BFF;
4. apply RLS with the verified backup manifest;
5. run denial and service-continuity probes;
6. monitor before considering the legacy artifact obsolete.

## Rollback

If the BFF is unavailable, first stop mutations and inspect in-flight
idempotency records. Run the explicit rollback migration, verify legacy
browser access, and only then publish the retained non-BFF artifact.

Restore the encrypted database dump only for independently diagnosed data
damage. This migration changes privileges and RLS flags, not data, so ordinary
rollback does not require a data restore.
