# Project Brain Knowledge Core — Reconciliation Amendment to PR #156

Status: design-only contract amendment; no UI or runtime integration.

Base: `codex/repository-first-core` at `b0b65bf0275f878b076415553e1ff879029fda2d`.

## Code-derived reconciliation

The authoritative durable search is the existing
`GET /api/v1/workspaces/{workspace_id}/projects/{project_id}/knowledge/search`
route backed by `ProjectBrainStore.search()` and
`search_project_knowledge_v4`. It is project/workspace scoped, status/freshness
aware, and is the only current retrieval authority. `ProjectBrain.jsx` is the
V4 presentation of the knowledge search and is not legacy; it consumes the
canonical knowledge section contract.

The current router has no list-read endpoints for knowledge gaps, conflicts, or
nightly learning runs. Those blocks therefore remain `unavailable` until a
durable read contract exists; fixtures and the existing mutation/run routes do
not count as list evidence.

There is currently no owner-approved mutation that promotes a private project
lesson into reusable `NICHE` or `GLOBAL` knowledge. The existing record and
verify mutations do not provide that promotion boundary. The search RPC also
does not accept language or GEO filter parameters; filtering cannot be claimed
as a server-side retrieval contract yet.

## Amendment contracts

### 1. Owner-approved promotion

`POST /api/v1/workspaces/{workspace_id}/knowledge/lessons/promote`

Request is typed and contains `source_project_id`, `source_item_id`, target
scope (`NICHE|GLOBAL`), language, optional GEO, sanitized lesson title/content,
confidence, reason, optional expiry, and `Idempotency-Key`. The server MUST:

- require an active workspace owner and verify source item/project/workspace;
- reject stale, rejected, conflicting, or non-project source items;
- persist a durable promotion record and append an audit event with actor and
  occurred-at;
- fail closed on cross-project scope, duplicate key with different payload, or
  missing approval; no automatic promotion is allowed;
- redact source-project identity when a reusable lesson is retrieved.

### 2. Language/GEO retrieval filters

The typed Strategy Lab context read extends the canonical search contract with
optional `language` and `geo` filters. Matching is exact plus the explicit
`und` language fallback; a different language or GEO MUST NOT be silently used.
The response carries `ready|empty|partial|unavailable`, freshness, provenance,
scope, and an uncertainty list. Filtering must remain workspace/project scoped
and fail closed.

### 3. Honest unavailable states

Until durable list-read contracts are implemented, gaps, conflicts and nightly
runs MUST return structured `unavailable` with a stable reason such as
`knowledge_gaps_read_unavailable`, `knowledge_conflicts_read_unavailable`, or
`learning_runs_read_unavailable`. Empty means a successful query with zero
records; it must never be used to hide a missing source or endpoint.

## Traceability and non-scope

This amendment refines PR #156's project-scoped provenance, reusable-lesson,
language/GEO, Strategy Lab retrieval, audit/RLS and honest-state requirements.
It does not change canonical v3/v4, add Dashboard bindings, create workers,
call web/LLM/providers, use credentials, or claim E2/E3/E4 evidence.
