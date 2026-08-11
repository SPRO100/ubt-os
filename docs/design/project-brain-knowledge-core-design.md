# Project Brain Knowledge Core — Design

Status: **DESIGN-ONLY — NO PRODUCTION IMPLEMENTATION**
Base: `codex/repository-first-core` at `86a577a17c5eca2076d20bedb64157d09396242d`

This document defines the canonical, project-isolated memory boundary for
Project Brain. It adds no tables, routes, migrations, workers, schedulers,
Dashboard behavior, web search, LLM/provider call, credential, or feature-flag
change. Existing legacy knowledge consumers remain untouched.

## 1. Existing Core sources

The design is limited to sources that already exist in the repository:

| Source | Facts available to Brain | Boundary |
| --- | --- | --- |
| `projects`, `subprojects` (`deploy/27_r1_contract_foundation.sql`) | workspace/project/subproject identity, policy and GEO/language inputs | a project scope is not evidence of a research result |
| `action_proposals`, `approvals`, `audit_events` (`deploy/18_orchestrator_control_plane.sql`, `deploy/32_project_action_decision.sql`) | typed Strategy/Recommendation intent, policy decision, actor, outcome and server timestamps | a proposal or decision is not proof that an external action succeeded |
| `ProjectBrainStore`, `knowledge_sources`, `knowledge_items`, relations, conflicts and snapshots (`ubt_os/services/project_brain.py`, `deploy/19_project_brain.sql`) | scoped, source-backed items, confidence, status, freshness/review dates, supersession, contradictions and niche passports | retrieval is unavailable when the durable source is unavailable |
| `StrategyLabCore` (`ubt_os/core/strategy_lab_core.py`) | project context, retrieval identifiers, confidence, data gaps and uncertainty | the responder cannot promote its own text to knowledge or approval |
| KPI/Evidence contracts (`docs/architecture/project-kpi-evidence-read-model-design.md`) | period metrics, per-currency values, source completeness/freshness and evidence provenance when available | KPI/Evidence remains partial/unavailable without its canonical sources |
| `alerts_core.py`, account health, media operations and Publication Calendar Core | typed risk alerts, account/content/media/calendar events and statuses | alerts and operations are signals, never invented lessons or publication proof |

`brain_documents`, `brain_candidates`, `brain_data_gaps` and `brain_runs` from
the existing R2 reconciliation are treated as evidence/ingestion records, not
as a second retrieval authority. A future implementation must reconcile them
with `ProjectBrainStore` rather than create a parallel Brain.

## 2. Canonical knowledge vocabulary

No new production enum is introduced by this design. Existing
`KnowledgeType` values are the storage vocabulary:

| Product term | Existing typed representation | Rule |
| --- | --- | --- |
| knowledge item | `knowledge_items` + `KnowledgeItemResponse` | must have `source_id`, scope, language/GEO, captured time, confidence and status |
| finding | `OBSERVATION`, `FACT` or `FAILURE` | describes an observed result; it cannot be presented as a rule without verification |
| hypothesis | `HYPOTHESIS` | remains testable and unverified until supported by later evidence |
| lesson | `PATTERN`, `PLAYBOOK` or `DECISION` | a derived reusable statement; must retain supporting item IDs and confidence |
| experiment result | `experiment_learning_events` linked to a knowledge item | remains `PROJECT` scoped; one result cannot become a global rule automatically |

`CANDIDATE`, `ACTIVE`, `VERIFIED` and `REJECTED` remain the status vocabulary.
Policy-critical items remain candidates until the existing owner/admin
verification path records an approval. Stale, rejected, superseded,
conflicting or unapproved critical items are excluded from normal retrieval.

## 3. Scope, privacy and safe generalization

Every item, source, relation, conflict, snapshot, run and event carries
`workspace_id` and, whenever it describes a project, `project_id`. The
canonical retrieval key is `(workspace_id, project_id, query, language, geo)`.

- `PROJECT`, `MARKET`, `CAMPAIGN`, `SOURCE` and `ACCOUNT` items are private to
  their project and must never be returned for another project.
- `WORKSPACE` items may be shared only inside the workspace after the normal
  verification policy.
- `NICHE` or `GLOBAL` lessons are safe to reuse only after an explicit
  generalization step removes project names, account identifiers, private
  payloads, costs, credentials and raw evidence. The generalized item retains
  provenance references and a confidence/verification state; it is not created
  by an automatic cross-project copy.
- A project-private source may support a generalized lesson only through a
  reviewable derived relation. Retrieval must not expose the private source
  content to another project.
- `language` and `geo` are independent filters. A missing language/GEO match
  is an honest `partial`/`unavailable` result, not a fallback to another
  locale. GEO is never inferred from a provider or browser default.

RLS and the existing workspace/project checks run before retrieval. Scope
mismatch, missing identity, missing membership or a cross-project relation
fails closed with the same not-found/unauthorized shape and reveals no data
existence.

## 4. Strategy Lab retrieval contract

The existing `ProjectBrainStore.search()` is the only canonical retrieval
boundary for Strategy Lab. A future typed context projection may be shaped as:

```text
ProjectBrainContext {
  status: ready | empty | partial | unavailable
  workspace_id: UUID
  project_id: UUID
  language: string
  geo: string | null
  query: string
  items: [
    {
      id, knowledge_type, scope, title, normalized_content,
      source_id, source_type, source_reference,
      captured_at, freshness, confidence, status,
      language, geo, supporting_item_ids, data_gaps
    }
  ]
  uncertainty: [knowledge_unavailable | stale_knowledge |
                mixed_language_or_geo | open_conflict | incomplete_source]
}
```

Only `ACTIVE`/`VERIFIED` and non-stale items are normal recommendations.
Strategy Lab receives item IDs, confidence and data gaps with the response;
the responder may cite them but cannot manufacture a fact, approval, action
result or missing KPI. If retrieval is empty or unavailable, the response
must say so and continue with an explicit uncertainty rather than imply that
the niche is understood. An optional typed action proposal still goes through
the existing closed registry, policy check, approval and audit lifecycle.

## 5. Bounded daily learning window

The existing `workspace_learning_settings` and `learning_runs` provide the
repository contract for bounded learning:

- owner-configured local time is normally `03:00` in `Europe/Moscow`;
- the design target is a 30–60 minute window (`1,800–3,600` seconds), with a
  hard cap and a separate monetary cap in one declared currency;
- `run_kind=nightly`, local-date uniqueness and durable job/run state prevent
  duplicate runs;
- research queue items are deduplicated, individually budget-checked and end
  as `succeeded`, `skipped` or `failed`; a digest is emitted only for recorded
  significant changes;
- no scheduler or worker is enabled by this document. Until a runtime worker
  exists, the window is a stored policy and a repository-testable contract,
  not evidence that learning ran.

Registering a new research source, permitting external spend, changing the
window outside the configured project/workspace policy, or taking an action
outside the agreed scope requires explicit owner approval. No external
research adapter is assumed or selected here.

## 6. Provenance, invalidation and retention

Each item must retain the existing source reference/content hash, source type,
captured/valid/review/expiry timestamps, creator, confidence, status and
supporting relations. Audit events record actor, scope, operation, reason and
server `created_at`; missing actor or timestamp is an unavailable field, never
a synthesized value.

- New evidence creates a new immutable item or candidate; history is not
  rewritten in place.
- `supersedes_id`, contradiction groups and `knowledge_conflicts` express
  invalidation. Expiry/review makes an item stale; it does not erase history.
- Normal retention is append-only for evidence-bearing records. Cleanup may
  remove only empty, owner-approved operational queues under a future guarded
  policy; it may not delete knowledge, provenance, audit, experiment results
  or learning history implicitly.
- A stale or rejected item can be retained for audit but is excluded by
  default. Reinstatement requires a new reviewable decision and provenance.

## 7. Honest availability boundary

Repository-only Core can validate typed scopes, provenance, ranking,
freshness, language/GEO filters, conflict handling, budget arithmetic and
fail-closed mappings with deterministic test doubles. It cannot prove a new
external research source, an LLM conclusion, a real nightly worker run, live
provider metrics, or a business result.

Therefore the read model must return `empty`, `partial` or `unavailable` with
machine-readable reasons for missing research, KPI/Evidence, worker, source,
freshness or authorization. Fixtures, mocks, snapshots and manually inserted
rows are not E2/E3/E4 evidence.

## 8. Targeted test plan for a future implementation

1. Project/workspace/subproject isolation and RLS 401/403/404 fail-closed paths.
2. Item/source provenance, content hash, actor, timestamps and immutable history.
3. Finding, hypothesis, lesson and experiment mappings to existing types.
4. Language/GEO filtering with no cross-locale fallback.
5. Stale, expired, rejected, superseded, conflicting and unverified exclusion.
6. Safe generalized lesson review without private-field leakage.
7. Strategy Lab retrieval IDs, confidence, data gaps and honest unavailable state.
8. 03:00 Europe/Moscow local-date dedupe and 1,800–3,600 second budget bounds.
9. Research-source owner approval, external-cost denial and out-of-scope action denial.
10. KPI/Evidence provenance, currency separation and partial-source mapping.
11. Audit append-only behavior, retention guards and invalidation/review flows.
12. No scheduler, provider, web, LLM, credential, Dashboard or external side effect.

## 9. Deferred runtime work

External research/LLM adapters, real source credentials, worker/scheduler
execution, fresh KPI/Evidence ingestion, production-scale retrieval,
PostgreSQL/RLS runtime evidence and any cross-project generalization pilot
remain deferred until an owner-approved isolated runtime exists. This design
does not close E2/E3/E4 and does not change production readiness (`NO-GO`).
