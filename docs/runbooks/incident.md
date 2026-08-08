# Incident runbook

Status: repository evidence only (E1). Production is `NO-GO`; this documents
the mechanisms that exist in the repository, not a rehearsed incident
response against a live deployment.

## Scope

Stopping the system from doing further harm during an incident. This
runbook deliberately does not cover diagnosis playbooks per failure type —
those depend on which provider or dependency is involved, which is Runtime
scope.

## Two pause mechanisms exist. They are not the same, and neither substitutes for the other

The parity-matrix audit (`ubt_os/core/parity_matrix.py`, `/system/
emergency-pause`) found this distinction explicitly rather than assuming
the two paths are interchangeable:

- **Legacy `POST /system/emergency-pause`** sets every active account's
  `accounts.status` to `'paused'` directly in the database. Every legacy
  publishing pipeline checks this column before acting, so this stops
  *legacy* publishing.
- **Canonical `control.pause` / `control.stop`** (via `POST
  /api/v1/workspaces/{id}/control-surfaces/mutations`) sets a
  workspace-wide flag (`Partition.WORKSPACE_PAUSE`) that blocks new
  orchestrator-action approval and execution in the R6 control-surface
  engine. It touches no `accounts` row and does not stop a legacy pipeline
  already running.

During an incident, decide which system's activity needs to stop and use
the matching mechanism — during the parity window before cutover, an
operator may need both.

## Automated stop mechanisms already in the repository

- **Circuit breaker** (`ubt_os/core/circuit_breaker.py`): after 5
  consecutive failures on a named breaker, it opens (blocks calls for
  120s) and fires a Telegram alert automatically — no operator action
  needed to trip it.
- **Dead Letter Queue** (`ubt_os/pipelines/blotato_dlq.py`): a publication
  that exhausts its retries lands here instead of being silently dropped;
  `/run/daily-report` summarizes it.
- **Alert core** (`ubt_os/core/alerts_core.py`): `AUTO_PAUSE`,
  `AUTH_FAILURE`, `BACKUP_FAILURE`, and `POLICY_CONFLICT` alert kinds are
  always immediate delivery (`_ALWAYS_IMMEDIATE`), regardless of the
  severity a caller passes.

## Procedure

1. Identify which system (legacy pipelines, canonical control-plane
   actions, or both) needs to stop.
2. Legacy: `POST /system/emergency-pause` with a `reason` (n8n
   health-monitor's own trigger; an operator may call it directly with the
   same auth as any other webhook route).
3. Canonical: send `control.pause` (workspace-wide) or `control.stop`
   (a specific proposal) through the mutation route, with the workspace's
   own identity and idempotency key.
4. Confirm: for legacy, query `accounts.status`; for canonical,
   `GET /api/v1/workspaces/{id}/control-surfaces/projection` reports
   `paused: true`.

## Rollback (resuming)

- Legacy: no dedicated "resume" route exists in the parity matrix; an
  operator must update `accounts.status` back to its prior value
  per-account (the legacy route only ever pauses, never records what an
  account's status was before the pause, so the prior value must come from
  elsewhere — an audit log or operator memory).
- Canonical: `orchestrator.resume` is the only action type the engine
  accepts while paused (`_RESUME_ACTION`), and it is subject to the same
  propose/confirm approval flow as any other action — resuming is never a
  single unilateral call.
