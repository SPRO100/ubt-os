# Account Fleet Canonical Core — Design

Status: `DESIGN-ONLY — DRAFT`; no production implementation in this PR.

Base: `codex/repository-first-core` at
`88609446ee7c06fd6443abc5356bbad93c0ef9b7`.

This design is derived from the repository sources and the findings recorded in
Claude's Account Fleet review (PR #161). It does not treat fixtures, the legacy
UI, or an in-memory projection as runtime evidence.

## 1. Current-state reconciliation

There are three account data paths today:

1. `fleet_accounts` and `account_health_events` in
   `deploy/21_publication_fleet.sql` are the durable publication records. They
   are workspace/project scoped, carry platform-neutral account metadata,
   status, risk class, health score, version, caps, errors and timestamps.
   The publication router currently writes accounts and health events but has
   no project-scoped account list/detail read route.
2. `AccountFleet`/`FleetProjection` in `ubt_os/core/publication_core.py` and
   `ubt_os/core/control_surfaces_core.py` are the provider-neutral repository
   contracts. They enforce immutable workspace/project/subproject boundaries,
   pagination, batching and derived summary counts, but the projection is not
   a durable database source of truth and its production resolver is not wired.
3. Legacy `accounts`/`Accounts.jsx` remains a compatibility surface with a
   bare status and no canonical health/safety/risk model. It must not become a
   second authority and is not silently deleted or rewritten here.

`ubt_os/core/account_health.py` is the authoritative decision vocabulary and
pure assessment rule set. It returns `HealthVerdict` with `health`, `safety`,
reasons, preservation of deliberate pauses, and `publishable`; it is not itself
a Fleet read model and performs no I/O.

`account_editions` in `deploy/20_content_v3.sql` is content lineage. It has an
`account_reference` and is linked to publication through publication jobs and
edition identifiers, but it is not currently a foreign-key account registry.
The canonical design must preserve this fact and must not invent a
`subproject_id` or account-edition FK on `fleet_accounts` until a separate
reconciled migration proves it is required.

## 2. Canonical source and coexistence

The canonical Account Fleet read authority will be a provider-neutral
projection over durable `fleet_accounts` plus the latest applicable
`account_health_events`, joined only through existing workspace/project keys
and existing publication/account-edition relationships. The projection is
read-only in the first implementation.

Coexistence rules:

- `fleet_accounts` remains the write authority for publication account
  identity; health events remain append-only evidence.
- `AccountFleet`/`FleetProjection` remains the deterministic Core port and
  test double boundary. It may back repository-only tests, but it cannot be
  presented as production data.
- legacy `accounts` is read-only compatibility data. A bridge may use
  `legacy_account_id` for reconciliation, never overwrite a canonical row by
  guesswork, and must expose `legacy_unreconciled` when identity matching is
  incomplete.
- no destructive rename, deletion or backfill is part of this design. Cutover
  requires an explicit migration, row-level reconciliation report, rollback,
  and owner approval.

## 3. Typed project-scoped read model

Canonical routes to implement in a later Core PR:

```text
GET /api/v1/workspaces/{workspace_id}/projects/{project_id}/accounts
GET /api/v1/workspaces/{workspace_id}/projects/{project_id}/accounts/{account_id}
```

The list route accepts bounded `cursor` and `limit` and returns:

```text
AccountFleetRead {
  status: ready | empty | partial | unavailable
  workspace_id, project_id
  items: AccountFleetItem[]
  next_cursor, total
  summary: { total, publishable, needs_attention, warming }
  freshness: { observed_at, complete, stale_after }
  uncertainty: string[]
}
```

`AccountFleetItem` contains only existing or derivable fields:

- `account_id`, `workspace_id`, `project_id`, `platform`, display/external
  identity redacted according to the existing public-data rules;
- `account_mode`, `risk_class`, persisted publication `status`, `version`,
  caps, `last_publication_at`, error code/time, created/updated timestamps;
- canonical `health` (`healthy|degraded|paused|blocked`), `safety`
  (`normal|warmup|rate_limited|manual_review|paused`), `publishable`, and
  reason codes derived by `account_health.assess` only when the evidence is
  sufficient;
- latest health evidence: event type, reason summary, observed/created time,
  provenance and `evidence_complete`;
- existing Account Edition references when an existing publication/content
  join provides them; otherwise `account_editions: unavailable`, never an
  invented empty relationship.

The detail route uses the same item contract plus bounded latest health-event
history and existing edition/publication references. It never returns tokens,
credentials, provider payloads or secret-shaped external identifiers.

## 4. Health, safety, risk and honest states

`health` and `safety` are separate dimensions. A degraded account may remain
publishable only when the canonical verdict says so; paused, blocked,
manual-review, warmup and rate-limited states are not collapsed into a green
status. Every non-normal verdict carries reasons; unknown signals lower
confidence and never improve health.

The read model MUST distinguish:

- `empty`: authorized durable read succeeded and found no accounts;
- `partial`: accounts exist but health history, edition linkage, or freshness
  is incomplete, with a named uncertainty;
- `unavailable`: the scoped source/read path is not configured or cannot be
  trusted; it must not be rendered as an empty fleet;
- `ready`: required fields and freshness/provenance checks passed.

No production account health is inferred from the presence of a row, a fixture,
an in-memory fleet, or a missing error. Platform integration is the only source
for real authentication, standing, proxy, rate-limit and engagement signals.

## 5. Scope, authorization and audit

Every read and future mutation must validate the authenticated workspace,
project and optional existing subproject boundary. Cross-workspace/project
account IDs return fail-closed `404`/`403` according to the established API
policy; they must not leak existence through counts, timing, or error detail.

Database RLS must remain forced on all new projection tables/views. Existing
composite `(id, workspace_id)` and `(project_id, workspace_id)` relationships
are required. Any future health write uses the existing audited/idempotent
mutation wrapper and append-only `account_health_events`; no direct client
update may rewrite a verdict without an actor, reason, expected version and
audit event.

## 6. Lifecycle and migration strategy

The lifecycle is represented by existing persisted account statuses and
health-event transitions: registration, warming/active, degraded or limited,
auth failure/restricted, deliberate pause/quarantine, recovery, and archive.
The read model is not allowed to reinterpret `scheduled` publication or an
account row as a successful platform connection.

Implementation order:

1. Add typed contracts and a read-only adapter over existing tables/functions;
2. add guarded list/detail RPCs with composite scope checks, deterministic
   pagination and bounded event history;
3. add RLS/contract tests and reconciliation checks against legacy identifiers;
4. only then consider an additive migration for missing durable projection
   metadata. Rollback must be empty-only or refuse while projection evidence
   exists; legacy tables are never dropped.

No worker, scheduler, provider call, platform login, credential, publication,
or external side effect is part of this design.

## 7. Platform-dependent boundary

Repository-only Core can validate schemas, scope, lifecycle transitions,
health decision rules, pagination, redaction, provenance and unavailable-state
mapping. Staging/platform integration is required to prove real account
authentication, platform standing, token expiry, proxy/device telemetry,
rate-limit signals, publication throughput, real Account Edition linkage, and
runtime capacity. Those are E2/E3/E4 evidence and remain blocked/deferred.

## 8. Targeted test plan

The future implementation PR must cover:

- owner/admin/editor/viewer authorization and cross-workspace/project fail
  closed behavior;
- list/detail scope, cursor pagination, bounded totals and empty fleet;
- deterministic health/safety/risk mapping, unknown signals, deliberate pause
  preservation, freshness and provenance;
- partial/unavailable responses when health events or edition linkage are not
  available, with no false success;
- legacy-account reconciliation and no accidental overwrite;
- Account Edition relationship only from existing canonical joins;
- RLS policies, append-only audit, idempotency and expected-version behavior
  for any later mutation;
- no credentials, provider calls, worker execution, publication or staging
  side effects.
