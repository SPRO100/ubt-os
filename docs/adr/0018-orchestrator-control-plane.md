# ADR 0018: Policy-aware orchestrator control plane

- Status: Accepted
- Date: 2026-07-26
- Phase: 3 — Orchestrator Control Plane

## Context

Phase 2 made tasks and jobs durable but intentionally left `task.pipeline`
without an autonomous handler. The legacy orchestrator can produce plans, but
it does not bind execution to an immutable project policy, explicit autonomy
level, approval record, emergency stop, or an explainable action audit trail.

## Decision

Migration 18 adds tenant-scoped Strategy Lab and Project Threads, action
proposals, approvals, executions, a canonical append-only audit stream, and a
workspace emergency-pause state. Every action snapshots the active immutable
`policy_versions` row and stores the deterministic policy decision.

Policy evaluation is default-deny:

- Strategy Lab cannot create executable actions;
- missing autonomy resolves to `L0_ADVISORY` and blocks execution;
- prohibited actions and budget overflow are blocked;
- `L1_APPROVED_RUNBOOK`, high-risk, and expensive actions require approval;
- `L2_BOUNDED_AUTONOMY` queues only work inside policy limits;
- `L3_EMERGENCY_CONTROL` is automatic only in the `emergency` domain.

Approval or bounded autonomy inserts an `orchestrator.action` durable job.
The Phase 3 claim RPC joins the action and control state in the same database
transaction and returns no work while the workspace is paused. The worker
dispatches through a closed handler registry; unknown handlers and
secret-shaped results fail closed. The initial production handler is a
bounded, record-only `runbook.checklist`.

## Compatibility

`ORCHESTRATOR_V3=false` hides the API and keeps the worker inert. The legacy
orchestrator, Phase 2 tasks, and `task.pipeline` jobs remain unchanged. No
legacy table or handler is removed, and no publication action is registered.

## Rollout

1. Complete the Phase 1 external security gate and Phase 2 canary.
2. Create and verify an encrypted off-host database backup.
3. Apply migration 18 while `ORCHESTRATOR_V3=false`.
4. Deploy API and worker with the flag disabled.
5. Run policy, approval, pause, isolation, restart, retry, and audit canaries.
6. Enable `ORCHESTRATOR_V3=true` for the API and worker.
7. Start with `runbook.checklist`; register external side-effect handlers only
   in separate reviewed changes.

## Rollback

Set `ORCHESTRATOR_V3=false` and recreate API/worker processes. Queued actions
and their append-only history remain in Postgres. Schema compensation is
empty-only and fails closed when any Phase 3 row exists. Audit and approval
history must never be deleted to force a rollback.

## Consequences

- unapproved execution is blocked by policy and queue boundaries;
- approved runbooks have durable execution and retry history;
- emergency pause prevents new claims without deleting jobs;
- each action is explainable through policy version, decision, approval,
  execution, and audit records.
