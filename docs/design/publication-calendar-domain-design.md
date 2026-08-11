# Publication Calendar Domain Design

Status: **DESIGN-ONLY — NO PRODUCTION IMPLEMENTATION**  
Base: `codex/repository-first-core` at `240c9c481a6a92d84443c119fb9b61a059c456f7`

This document defines the provider-neutral, project-scoped publication-calendar
contract for a future Core/API/UI block. It deliberately adds no runtime code,
migrations, Dashboard behavior, worker, platform posting, credentials, or
external side effect.

## 1. Existing Core sources (verified)

The design is grounded in existing contracts; it does not treat mocks or UI
fixtures as a source of truth.

| Source | What is already real | Boundary/limitation |
|---|---|---|
| `ubt_os/core/publication_core.py` | `PublicationRequest`, `PublicationRecord`, `PublicationState`, `CalendarPolicy`, `CalendarSlot`, `CalendarCore`, `PublicationObservation`, `CorePublicationPort`; deterministic caps, intervals, stagger, conflict search, pause/reschedule, snapshots and project scope | in-memory Core state is not durable runtime evidence; the adapter is provider-neutral |
| `ubt_os/core/control_surfaces_core.py` | `calendar_view()` joins `CalendarSlot` + `PublicationRecord` + `ContentArtifact` and enforces authenticated project scope | read projection only; it must fail closed when a source/join is unavailable |
| `ubt_os/api/routers/publication.py` / `publication_contracts.py` | project-scoped draft, calendar-reservation, version/retry/cancel routes with idempotency keys and auth dependency | route/storage capability is not proof of a real platform post |
| `ubt_os/services/publication.py` | typed service/RPC bridge for project-scoped publication operations and `reserve_calendar_slot_v6` | staging/provider execution remains deferred |
| `ubt_os/core/content_production_core.py` | immutable `ContentArtifact` lineage through `MASTER`, `REVISION`, `PLATFORM_VARIANT`, `ACCOUNT_EDITION`, with workspace/project/subproject/account fields | lineage must be referenced, never reconstructed from labels |
| PR #151 registry (`media_operations`, list/detail) | durable media operation/attempt status and provider-neutral errors, project scoped | an operation is evidence of a media operation, not evidence of publication |
| audit/event stores and publication service | actor/trace/idempotency fields where persisted by the existing mutation path | no calendar event may invent actor or occurred-at when absent |

## 2. Canonical domain shape

### 2.1 Master schedule and account editions

The project owns a **master schedule entry**. It references one approved
content-lineage node (normally a `PLATFORM_VARIANT` or `MASTER`) and a target
project/subproject. For each account edition, the system derives an immutable
**Account Edition Copy** from the lineage and may add an explicit override:

```text
MasterScheduleEntry
  project/workspace/subproject scope
  content_lineage_ref
  desired_local_datetime + IANA timezone
  policy_version + approval_ref
  account_edition_overrides[]

AccountEditionSchedule
  master_entry_id + account_id + account_edition_ref
  effective_local_datetime + timezone
  effective_policy_version
```

An override is a new version, not an in-place mutation of the master. Missing
edition or lineage data produces `partial`/`unavailable`; it never creates a
placeholder publication row.

### 2.2 Time and owner display

- Persist an absolute UTC instant plus the original IANA zone name and local
  wall-clock intent. Never persist a bare local timestamp.
- Validate nonexistent/ambiguous DST local times using the IANA tz database;
  require an explicit fold/disambiguation policy for an ambiguous time and
  reject a nonexistent time. Do not silently shift it.
- API responses return `scheduled_at_utc`, `timezone`, `local_datetime`, and
  `dst_resolution` (`not_applicable`, `fold_0`, `fold_1`, or `rejected`).
- Owner-facing read models additionally return `owner_moscow_datetime` using
  `Europe/Moscow`. This is a display projection only; it never changes the
  canonical schedule instant.

### 2.3 Publication state machine

The calendar read model exposes the normalized states:

`planned → approved → scheduled → published`

with side branches:

`planned|approved|scheduled → paused`, `scheduled → failed`, and
`paused → approved|scheduled` only through an owner-authorized resume/review.

The existing `PublicationState` remains the implementation vocabulary. A
future mapper must be explicit (for example `DRAFT → planned`,
`SCHEDULED → scheduled`, `CONFIRMED → published`, `FAILED → failed`);
`published` is never emitted without a confirmed normalized platform post ID.
`queued`, `processing`, and `pending_confirmation` remain provider/runtime
substates and must not be presented as published.

Approval is a durable decision reference (`approval_id`, actor, occurred_at,
policy version). Scheduling or a worker may not advance a `planned` item to
`scheduled` without that approval. A paused item is not eligible for posting.

## 3. Project-scoped read/API contract (design)

Canonical future endpoint:

```http
GET /api/v1/workspaces/{workspace_id}/projects/{project_id}/publication-calendar
```

Query: `from`, `to` (UTC instants), optional `subproject_id`, optional
`account_id`, and bounded `limit` (maximum 500). The response is one typed
envelope:

```json
{
  "status": "ready|empty|partial|unavailable",
  "workspace_id": "...",
  "project_id": "...",
  "items": [
    {
      "entry_id": "...",
      "master_entry_id": "...",
      "account_id": "...",
      "account_edition_ref": "...",
      "content_lineage": {"artifact_id": "...", "stage": "account_edition", "parent_id": "..."},
      "state": "planned|approved|scheduled|paused|published|failed",
      "scheduled_at_utc": "...",
      "timezone": "Europe/Moscow",
      "local_datetime": "...",
      "owner_moscow_datetime": "...",
      "dst_resolution": "not_applicable|fold_0|fold_1|rejected",
      "approval": {"approval_id": "...", "actor": "...", "occurred_at": "...", "policy_version": "..."},
      "media_operation": {"operation_id": "...", "status": "...", "updated_at": "..."},
      "publication": {"remote_request_id": "...", "platform_post_id": "...", "post_url": "..."},
      "audit": {"created_at": "...", "updated_at": "...", "last_actor": "..."}
    }
  ],
  "freshness": {"as_of": "...", "complete": true},
  "unavailable": null
}
```

`empty` means an authorized project has no entries in the requested window;
`partial` means a bounded page or a missing optional join and must include a
machine-readable reason; `unavailable` includes authorization, source, or
runtime-unavailable reasons and contains no fabricated items. Cross-workspace
or cross-project IDs return the same fail-closed not-found/unauthorized shape.

Future mutations (separate design/implementation gate) are project-scoped and
idempotent: `create-master`, `set-edition-override`, `approve`, `pause`,
`resume`, `reschedule`, and `cancel`. They require an `Idempotency-Key`, actor,
expected version, and append-only audit event. This document does not authorize
implementing them.

## 4. Invariants and safety

- Every row and join carries `(workspace_id, project_id)`; subproject and
  account filters are additional restrictions, never substitutes for project
  scope.
- Auth/RLS is checked before any source read. Missing identity, workspace
  membership, project membership, or a scope mismatch fails closed.
- Slot uniqueness is `(project, account, effective instant)`; conflicts are
  returned as typed `calendar_conflict` with the conflicting entry reference,
  never silently overwritten. Daily caps, interval and stagger come from a
  versioned policy snapshot.
- Idempotency is scoped to workspace/project/operation and request fingerprint;
  a replay returns the original decision/result, while a key reused with a
  different payload is rejected.
- Audit is append-only and records actor, occurred_at, scope, action, previous
  state, next state, policy version, idempotency key and trace ID. No actor or
  timestamp may be synthesized for a missing event.
- `published` requires a provider-confirmed normalized post ID. A remote
  request ID, local success response, fixture, or mock cannot satisfy it.
- Calendar reads do not call providers, workers, queues, or platform APIs.

## 5. Honest availability boundary

Repository-only Core can validate timezone/DST rules, policy caps, conflict and
idempotency algorithms, lineage joins, state transitions, RLS predicates and
typed read-model mapping with deterministic data. It cannot prove a real post,
platform capability, worker delivery, remote retry, provider rate limit,
platform post ID, or real-time freshness.

Until an isolated runtime exists, the read model must report
`unavailable`/`partial` for missing durable storage, worker, platform adapter,
or provider confirmation. No calendar UI may turn that into a green published
state.

## 6. Targeted E1 test plan

The future implementation gate must add tests for:

1. master schedule plus account-edition override and immutable lineage;
2. workspace/project/subproject/account isolation and fail-closed 401/403/404;
3. IANA timezone conversion, Europe/Moscow display, DST gap and fold policy;
4. planned → approved → scheduled → published transition guards;
5. pause/resume authorization and no publication while paused;
6. same-account slot conflict, daily caps, interval/stagger and deterministic reschedule;
7. idempotent create/approve/reschedule replay and payload-mismatch rejection;
8. append-only audit actor/occurred_at/policy/trace fields;
9. media-operation/content-lineage joins, missing-source `partial`, and empty project;
10. provider-unavailable, worker-unavailable and no-post-ID false-success cases;
11. bounded pagination, freshness/completeness and deterministic ordering;
12. no provider calls, no platform posting, no credentials and no file side effects.

Runtime E2/E3/E4 additionally require an owner-approved release candidate,
isolated PostgreSQL/Redis/worker, one real provider/account at a time, confirmed
post IDs, retry/rollback observation and the required canary/load evidence.

## 7. Explicit non-scope

This PR does not add routes, schemas, migrations, Dashboard components, CSS,
workers, cron, platform adapters, provider SDKs, credentials, feature flags,
publishing, or staging infrastructure. It is a design gate for a later,
separately approved implementation milestone.
