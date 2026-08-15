# Media Operations Read Model — design-only baseline

Status: `DESIGN-ONLY — IMPLEMENTATION NOT STARTED`

This document is the narrow contract baseline for a future Content & Calendar
UI. It deliberately does not add a route, migration, provider adapter, worker,
fixture, or Dashboard code.

## Repository reconciliation

The repository does not currently contain a durable canonical registry that
records media operations end to end.

- `deploy/17_server_tasks_durable_jobs.sql` defines generic `jobs` and
  `job_attempts`, but the canonical media HTTP handlers do not enqueue media
  operations into those tables and no media job type/lineage projection exists.
- `ContentProductionPipeline.jobs` in `content_production_core.py` is an
  in-process dictionary used by Core tests and adapters; it is not durable,
  queryable through the API, or safe as Dashboard evidence.
- `content_v3` persists content lineage (`content_blueprints`,
  `master_creatives`, `creative_revisions`, `platform_variants`,
  `account_editions`) and `content_cost_events`, but these are artifacts and
  cost events, not an operation-attempt/status registry.
- The media HTTP routes currently dispatch to provider-neutral ports and return
  `provider_unavailable` when no adapter is registered. They do not create a
  durable job record.

Therefore a read endpoint must not synthesize a list from fixtures, in-memory
jobs, legacy `videos`, or unrelated generic jobs. Until the registry exists,
the UI contract is `unavailable` rather than an empty successful list.

## Proposed minimal durable schema (future implementation)

The schema is additive and must be introduced by a separately reviewed,
guarded migration with a matching rollback. Names are provisional until the
migration is approved.

### `media_operations`

| Field | Required semantics |
| --- | --- |
| `id` | UUID primary key; stable operation identifier |
| `workspace_id`, `project_id`, `subproject_id` | non-null scope; composite FK/RLS boundary |
| `operation_type` | closed registry: `caption`, `tts`, `video_stock`, `video_uniqualize`, `video_delete`, `video_cleanup_expired` |
| `idempotency_key` | caller key, unique within workspace and operation scope |
| `request_fingerprint` | hash of canonical typed request; replay mismatch is a conflict |
| `status` | `queued`, `running`, `retry_wait`, `succeeded`, `failed`, `cancelled`, `unavailable` |
| `provider_key` | nullable provider-neutral adapter key; never a free-form credential or vendor secret |
| `provider_job_id` | nullable opaque external job id; unavailable in repository-only mode |
| `result` | nullable structured JSON result, redacted and bounded |
| `error_code`, `error_summary` | nullable normalized error; no provider response body or secret |
| `created_at`, `updated_at`, `completed_at` | timezone-aware lifecycle timestamps |
| `created_by_type`, `created_by_id` | actor/audit provenance |

### `media_operation_attempts`

Immutable attempts reference one operation and contain `attempt_no`, worker
identity, lease/status timestamps, normalized error and retry metadata. The
operation row remains the current projection; attempts preserve history.

### Lineage and audit links

Store typed references, not duplicated artifacts:

- `source_artifact_id` and `result_artifact_ids` reference existing content
  lineage rows;
- `account_id`/edition references are only present when an existing
  `account_editions` row exists;
- audit events reference operation id, actor, occurred_at and scope.

No field may imply that a provider ran when the operation is `unavailable`.

## Lifecycle

1. Validate auth, workspace/project/subproject ownership and typed request.
2. Reserve `(workspace_id, operation_type, idempotency_key)` and fingerprint
   under a transaction/row lock.
3. Append an audit `requested` event and create `queued` operation.
4. A future worker may transition `queued -> running -> succeeded` or
   `retry_wait/failed/unavailable`; this design does not authorize a worker or
   provider call.
5. Each retry appends one immutable attempt; duplicate/replay requests return
   the original operation or a deterministic conflict.
6. Result/error and audit events are append-safe; `updated_at` changes on every
   valid transition.
7. Cleanup archives/retains records according to an owner-approved policy and
   never deletes audit evidence before its retention deadline.

## Future read-only contract

`GET /api/v1/workspaces/{workspace_id}/projects/{project_id}/media-operations`

The eventual response is typed and project-scoped:

```json
{
  "status": "ready|empty|partial|unavailable",
  "workspace_id": "...",
  "project_id": "...",
  "items": [
    {
      "operation_id": "...",
      "operation_type": "caption|tts|video_stock|video_uniqualize|video_delete|video_cleanup_expired",
      "status": "queued|running|retry_wait|succeeded|failed|cancelled|unavailable",
      "scope": {"workspace_id": "...", "project_id": "...", "subproject_id": "..."},
      "created_at": "...",
      "updated_at": "...",
      "completed_at": "...",
      "provider": {"key": "...", "job_id": "..."},
      "result": {"kind": "...", "artifact_ids": ["..."]},
      "error": {"code": "...", "summary": "...", "retryable": true},
      "lineage": {"source_artifact_id": "...", "account_edition_ids": ["..."]},
      "audit": {"actor_id": "...", "occurred_at": "..."}
    }
  ],
  "unavailable_reason": null,
  "freshness": {"observed_at": "...", "complete": true}
}
```

`empty` means a verified registry query returned no rows. `unavailable` means
the registry/read dependency is absent or failed closed. `partial` is allowed
only when completeness and the missing source are explicitly reported. The
contract must never return fabricated rows, provider success, currency totals,
or lineage that is not persisted.

The endpoint must require the existing dashboard session, workspace role and
project-scope check. Missing scope verification, RLS, registry, or audit
provenance is a fail-closed error. No write method is part of this contract.

## Retention and cleanup

Retention duration, archival medium, and deletion authority require owner
approval and a later runtime decision. Cleanup must be idempotent, bounded,
audited, and preserve the operation/attempt identity needed for replay and
incident review. Provider files are outside this repository-only contract.

## Verification plan before implementation acceptance

- schema migration and guarded rollback on PostgreSQL 16;
- RLS negative tests for workspace, project and subproject crossing;
- typed response tests for every lifecycle state and empty/unavailable/partial;
- idempotency exact replay and fingerprint-conflict tests;
- attempt ordering, retry and terminal-error tests;
- lineage/account-edition references only when durable rows exist;
- audit actor/occurred_at and provider-neutral error redaction;
- no-provider/no-external-side-effect tests;
- pagination, bounded query and retention cleanup tests;
- Dashboard contract tests only after the backend contract is implemented.

Until those checks and a real durable registry exist, Media Operations remains
unavailable to the Dashboard and no E2/E3/E4 evidence is claimed.
