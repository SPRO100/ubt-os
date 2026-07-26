# Phase 3 orchestrator control-plane rollout

## Preconditions

- Phase 1 repository and external security gates are green;
- migrations 16 and 17 are applied and their canaries pass;
- `DOMAIN_V2=true` and `ORCHESTRATOR_V3=false`;
- an encrypted off-host database backup and checksum manifest exist;
- no publication or spending handler is registered in the Phase 3 worker.

## Apply

```bash
export DATABASE_URL='postgresql://...'
export PHASE3_BACKUP_MANIFEST='/secure/path/backup.sha256'
bash scripts/apply-phase3-orchestrator-migration.sh
```

Deploy the API and `orchestrator-worker` with `ORCHESTRATOR_V3=false`, then run
the repository test suite and inspect the protected OpenAPI schema.

## Canary

Use a disposable workspace/project and active policy:

1. Create a Strategy Lab and confirm it cannot propose an executable action.
2. Create a Project Thread and append user/assistant messages.
3. Propose a prohibited action and confirm `blocked` plus a policy reason.
4. Propose an `L1_APPROVED_RUNBOOK` action and confirm no job is claimable.
5. Approve it and confirm one idempotent `orchestrator.action` job exists.
6. Set emergency pause and confirm the Phase 3 claim RPC returns no job.
7. Resume as owner/admin, restart the worker, and execute
   `runbook.checklist`.
8. Confirm action/job success, execution record, attempt record, approval, and
   ordered audit events.
9. Force an unknown handler and confirm retry/DLQ uses a sanitized error.
10. Verify an authenticated member of another workspace sees no rows.

## Enable

```bash
export ORCHESTRATOR_V3=true
docker compose up -d api orchestrator-worker
```

Monitor queued/running/dead-letter jobs, action status, audit lag, worker
restarts, and unexpected pause transitions.

## Runtime rollback

```bash
export ORCHESTRATOR_V3=false
docker compose up -d --force-recreate api orchestrator-worker
```

This stops new Phase 3 claims and hides the control API. Do not delete queued
jobs, approvals, executions, or audit events. Reconciliation must classify
each queued/running action before re-enabling.

## Empty-only schema compensation

Only before any canary history exists:

```bash
export ORCHESTRATOR_V3=false
export CONFIRM_PHASE3_ROLLBACK=drop-empty-phase3-control-plane
bash scripts/rollback-phase3-orchestrator-migration.sh
```

The SQL guard refuses compensation as soon as any Phase 3 table has rows.
