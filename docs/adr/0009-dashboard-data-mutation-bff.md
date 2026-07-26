# ADR 0009: Typed dashboard data mutations through BFF

- Status: proposed for staged rollout
- Date: 2026-07-26
- Base commit: `793dc93`
- Scope: account and project writes used by the current dashboard

## Context

ADR 0008 moved every current dashboard data read behind closed BFF contracts.
The remaining browser-to-PostgREST writes were:

- create one account;
- import accounts from CSV or the file parser;
- assign a bounded account set to a project;
- delete one account;
- create, rename, and delete a project.

Keeping any of those calls in the BFF artifact would still expose the
publishable Supabase credential and prevent a deny-by-default RLS rollout.
A generic table, filter, or JSON mutation proxy would preserve the same
authority under a different URL and is therefore not acceptable.

The legacy project-create call also omitted `vertical_configs.id`, although
the source-of-truth schema defines it as a required text primary key.

## Decision

Add seven typed, cookie-authenticated mutation routes under
`/api/v1/dashboard/data`:

- `POST /accounts`;
- `POST /accounts/import`;
- `PATCH /accounts/assignment`;
- `DELETE /accounts/{account_id}`;
- `POST /projects`;
- `PATCH /projects/{project_id}`;
- `DELETE /projects/{project_id}`.

Every route requires:

- `DASHBOARD_BFF_ENABLED=true`;
- a verified session whose immutable user ID is allowlisted;
- an exact trusted `Origin`;
- an `Idempotency-Key` scoped to the user and operation.

Requests use `extra=forbid` Pydantic models. The import and assignment limits
are 500 records; IDs, strings, platforms, account types, and categories are
bounded. The server chooses the table, filter operator, columns, and inserted
shape. Browser-supplied table names, arbitrary PostgREST filters, RPCs, and
provider headers are impossible.

The gateway uses `SUPABASE_SERVICE_KEY` on its internal PostgREST hop. It
returns only `{status, submitted, resource_id}` and maps provider failures to
sanitized API errors. Audit logs record the operation, user ID, trace ID, and
submitted count, never request secrets or provider response bodies.

Project create derives `project_<20 hex chars>` from the authenticated user ID
and idempotency key. The deterministic ID plus
`resolution=ignore-duplicates` makes a retry safe even if an upstream success
was followed by an ambiguous network timeout.

The BFF client uses explicit domain helpers instead of generic writes. The
production bundle guard rejects:

- Supabase environment/key markers;
- the known legacy project hostname/key prefix;
- `apikey`;
- `/rest/v1`;
- the existing Agents and n8n credential/control-plane markers.

The default non-BFF build still contains the legacy paths as a time-bounded
rollback artifact. Component-level direct Supabase calls have been removed.

## Explicit non-goals

This increment does not:

- enable or alter RLS;
- add tenant/workspace ownership columns;
- delete generic legacy helpers or the non-BFF build;
- change account/project foreign keys;
- deploy either dashboard artifact;
- delete legacy HTTP routes.

RLS is the next isolated SQL increment after read/write parity.

## Rollout

1. Confirm a database backup and schema snapshot exist; this increment itself
   runs no migration.
2. Build both artifacts:
   `npm run build` for rollback and `npm run check:bff-bundle` for staging.
3. Deploy the gateway with BFF disabled and verify its health.
4. Enable BFF only for an allowlisted operator behind TLS.
5. Compare account create/import/assignment/delete and project
   create/rename/delete with the legacy behavior.
6. Verify duplicate idempotency keys replay the same result, conflicting
   payloads return `409`, and missing session/origin/key fail closed.
7. Verify provider errors expose no row data or credentials and review audit
   events by trace ID.
8. Observe mutation error, conflict, and latency rates for a full operator
   cycle before applying RLS.

## Rollback

Before rollout, retain the default artifact built with
`VITE_DASHBOARD_BFF_ENABLED=false`. If the mutation BFF fails:

1. stop new operator mutations;
2. inspect the trace ID and idempotency record before retrying any ambiguous
   request;
3. publish the retained default artifact;
4. keep RLS disabled and leave the server routes in place.

No SQL is changed by this increment, so database restoration is not part of
this rollback. Do not retry a pending idempotency key with a different body.

## Follow-up gate

The RLS PR must provide:

- a pre-migration backup and schema snapshot command;
- an additive, idempotent SQL migration;
- explicit policies for every browser-reachable table;
- anonymous and publishable-role denial tests;
- service-role continuity tests for reads and all seven mutations;
- staged enforcement and a tested SQL rollback;
- evidence that the BFF artifact passes the direct-access bundle guard.
