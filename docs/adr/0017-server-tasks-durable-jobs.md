# ADR 0017: Server tasks and Postgres durable jobs

- Status: Accepted
- Date: 2026-07-26
- Phase: 2 — Domain Foundation

## Context

The dashboard stored `ubt_tasks` in browser `localStorage` and executed the
approval pipeline from React. The state disappeared with the browser profile,
was not tenant-scoped, could not survive a process restart, and could not
provide a trustworthy audit or retry history.

Redis remains appropriate for cache, locks, replay protection, and ephemeral
coordination. It is not the source of truth for business task or job state.
Phase 3 will add policy-aware orchestration handlers, but Phase 2 first needs
a durable execution boundary that those handlers can safely consume.

## Decision

Migration 17 adds four tenant-scoped tables beside all legacy data:

- `tasks` for operator-visible intent, status, optimistic version, and soft
  archive;
- `jobs` for persistent scheduling, priority, timeout, idempotency,
  concurrency key, lease, heartbeat, retry budget, and sanitized outcome;
- `job_attempts` for immutable execution-attempt history;
- `dead_letter_jobs` for terminal failure visibility.

Every project relationship uses a composite `(resource_id, workspace_id)`
foreign key. Authenticated members receive RLS-protected read access only;
browser writes are denied. Mutations and worker lifecycle operations use
service-role-only transactional functions.

Approving a pending task atomically changes it to `queued` and inserts one
idempotent `task.pipeline` job. A worker claims one due job with
`FOR UPDATE SKIP LOCKED`, a unique lease token, expiration, and a
workspace-scoped concurrency key. Heartbeats extend only a valid active lease.
Completion or failure requires that token. Failures use bounded exponential
backoff; the final attempt creates a DLQ snapshot. Expired leases are reaped
to retry or DLQ, providing at-least-once delivery with a stable handler
idempotency key.

The dashboard obtains workspace, task, and job pages through cookie-authenticated
`/api/v1` routes. All pages use opaque cursors. Task create/approve/reject/
cancel/archive operations require trusted Origin, `Idempotency-Key`, workspace
write role, optimistic `expected_version`, and durable audit.

## Compatibility

`vertical_configs` and all legacy task-producing screens remain present.
When the BFF/domain rollout is active, task state is server-owned and React
does not read or write `localStorage`. The former dry-run pipeline is retained
in an isolated legacy module and is loaded only when the BFF is disabled.
It is not a Phase 3 durable handler and is not used by the canonical path.

No autonomous worker handler is enabled in this change. A queued job is
intentionally inert until a versioned Phase 3 handler is deployed. This
prevents the migration from silently changing publication behavior.

## Rollout

1. Verify the Phase 1 security gate and its environment-specific production
   checks before any public pilot.
2. Create and verify an encrypted off-host database backup.
3. Apply migration 17 while `DOMAIN_V2=false`.
4. Deploy API/dashboard with `DOMAIN_V2=false`.
5. Run the combined Phase 2 schema preflight.
6. Enable `DOMAIN_V2=true` for a canary workspace.
7. Create, reject, archive, approve, claim, heartbeat, retry, complete, cancel,
   lease-expire, and DLQ disposable jobs.
8. Restart the worker between enqueue and claim and verify the same database
   job is claimed exactly through its lease protocol.

See `docs/runbooks/phase2-operations-rollout.md`.

## Rollback

Set `DOMAIN_V2=false` and recreate API/dashboard processes. This immediately
hides canonical Tasks while retaining every task, job, attempt, and DLQ row.
Legacy screens and data remain available.

Schema compensation is permitted only if all four new tables are empty. The
rollback script fails closed otherwise. Operational history is never deleted
to make rollback pass.

## Consequences

- Phase 2's Tasks and restart-survival gates have a testable server boundary.
- Job execution is durable and observable without making n8n a source of truth.
- Phase 3 can add policy/action handlers without redesigning delivery.
- Until the Phase 3 worker is deployed, approved canonical tasks remain queued
  by design.
