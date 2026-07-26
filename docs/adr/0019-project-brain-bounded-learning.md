# ADR 0019: Project Brain and bounded nightly learning

- Status: Accepted
- Date: 2026-07-26
- Phase: 4 — Project Brain

## Context

The legacy `kb_entries` table is useful to existing agents but cannot represent
tenant/project scope, immutable provenance, freshness, contradictions,
verification, experiment lineage, or a durable learning budget. Replacing it
in place would couple Phase 4 rollout to every legacy consumer.

## Decision

Migration 19 adds a separate Project Brain model:

- immutable knowledge sources, items, relations, snapshots, and experiment
  observations;
- explicit workspace/project scope, type, confidence, review/expiry dates,
  provenance, supersession, contradiction groups, and open conflicts;
- project retrieval that excludes stale, rejected, superseded, and unapproved
  policy-critical knowledge by default;
- versioned niche passports with source references;
- workspace-local nightly schedules and durable research queues;
- mandatory time and monetary caps stored on every run;
- a closed researcher registry and digest generation only for significant
  changes.

Critical policy knowledge is always recorded as a candidate. Only an
owner/admin verification creates a new immutable verified item. Project Brain
does not update `project_policies` or `policy_versions`.

Experiment learning remains `PROJECT` scoped and creates an `OBSERVATION` or
`FAILURE`; one result can never become a global rule automatically.

## Compatibility

`PROJECT_BRAIN_V4=false` hides the API and keeps the scheduler/worker inert.
The legacy knowledge table and all legacy consumers remain untouched. Phase 4
depends on the canonical domain, durable jobs, audit stream, and emergency
pause from migrations 16–18.

## Rollout

1. Keep `PROJECT_BRAIN_V4=false`.
2. Verify an encrypted off-host backup and apply migration 19.
3. Deploy the API and `project-brain-worker` with the flag disabled.
4. Run isolation, provenance, passport, freshness, policy-candidate, schedule,
   restart, and budget canaries.
5. Enable the flag for the API and worker.
6. Register external researchers only in separately reviewed adapter changes.

## Rollback

Set `PROJECT_BRAIN_V4=false` and recreate the API/worker. Knowledge and run
history remains readable in Postgres but no new Phase 4 work is scheduled or
claimed. Schema compensation is empty-only and refuses to remove any history.

## Consequences

- retrieval is explainable and source-backed;
- stale or unapproved critical knowledge fails closed;
- learning runs have durable, observable queues and hard caps;
- external research is unavailable until an approved adapter is registered;
- migration and runtime rollback do not delete or rewrite legacy knowledge.
