# ADR 0008: Allowlisted dashboard data reads through BFF

- Status: proposed for staged rollout
- Date: 2026-07-26
- Base commit: `82b6e1b`
- Scope: read-only Supabase/PostgREST traffic

## Context

The dashboard reads business data directly from Supabase with a publishable
key. Enabling RLS before moving those reads would break the UI; leaving broad
anonymous read policies would fail the Phase 1 data boundary.

The current UI has a finite inventory:

- 10 count variants;
- 15 row views;
- one revenue sum;
- dynamic scope only for project ID, vertical ID, and a bounded account-ID
  list.

A generic browser-supplied table/query proxy would preserve too much of the
old attack surface.

## Decision

Add three cookie-authenticated read families:

- `GET /api/v1/dashboard/data/counts/{metric}`;
- `GET /api/v1/dashboard/data/rows/{view}`;
- `GET /api/v1/dashboard/data/sums/{metric}`.

Path values are enums. The browser maps only known legacy call signatures to
those enums. The server independently selects the table/view, columns,
filters, order, and limit. It accepts only:

- `project_id` for project-scoped accounts/chat;
- `vertical` for knowledge filtering;
- repeated `account_id` for project video lookup.

Identifiers use a conservative character set, account lists are unique and
bounded to 200, extra parameters are rejected, and arbitrary tables, columns,
operators, joins, RPCs, and paths are impossible.

The gateway uses `SUPABASE_SERVICE_KEY` only on its internal PostgREST hop.
`SUPABASE_DATA_TIMEOUT_SECONDS` defaults to 15 seconds and
`SUPABASE_DATA_MAX_RESPONSE_BYTES` defaults to 2 MiB. Responses are bounded,
must be JSON row objects, and are reduced again to a per-view field allowlist
before reaching the browser. Upstream errors are sanitized.

In dashboard BFF mode, `countOf`, `fetchRows`, and `sumColumn` use this
contract and never fall back to direct Supabase after a mapping or provider
failure. The legacy direct-read branch remains compiled only in the default
rollback artifact.

## Explicit non-goals

This increment does not:

- move insert, patch, or delete operations;
- remove the browser publishable key;
- enable or change RLS;
- add workspace ownership columns;
- remove legacy direct reads;
- publish a BFF artifact to production.

Those actions are intentionally separated. Mutations move next; only after
read/write parity will a dedicated migration enable RLS and revoke direct
browser access.

## Rollout

1. Confirm a database backup and schema snapshot exist; this increment itself
   runs no migration.
2. Verify `SUPABASE_SERVICE_KEY` is present only in the API gateway secret
   environment.
3. Deploy the server with dashboard BFF still disabled.
4. Exercise every read enum with an allowlisted operator and compare counts,
   ordering, limits, null handling, and project media against the legacy UI.
5. Verify malformed IDs, unknown views, missing sessions, oversized responses,
   and provider failures are denied/sanitized.
6. Publish the BFF client only together with the previously validated auth,
   Agents, and n8n BFF dependencies.
7. Observe empty/error rates before starting the mutation migration.

## Rollback

Publish the default `VITE_DASHBOARD_BFF_ENABLED=false` artifact first. It
restores the existing direct Supabase read behavior without a database change.
Then disable server BFF if required.

Do not enable RLS during this rollback window. Because this increment has no
SQL migration, rollback does not require database restoration.

## Follow-up gate

The mutation PR must remove every direct component-level and shared
PostgREST write from the BFF bundle. The subsequent RLS PR must include a
pre-migration backup command, policy tests, anonymous-denial tests, service
continuity tests, staged enforcement, and a tested SQL rollback.
