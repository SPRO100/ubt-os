# Phase 4 Project Brain rollout

## Preconditions

- Phase 1 external security gates and Phase 2/3 canaries are green;
- migrations 16, 17, and 18 are applied;
- `DOMAIN_V2=true`, `ORCHESTRATOR_V3=true`, and `PROJECT_BRAIN_V4=false`;
- an encrypted off-host database backup and checksum manifest exist;
- external researcher adapters remain unregistered for the first canary.

## Apply

```bash
export DATABASE_URL='postgresql://...'
export PHASE4_BACKUP_MANIFEST='/secure/path/backup.sha256'
export PROJECT_BRAIN_V4=false
bash scripts/apply-phase4-project-brain-migration.sh
```

Deploy the API and `project-brain-worker` with `PROJECT_BRAIN_V4=false`.

## Canary

Use a disposable workspace/project:

1. Record active knowledge with an official source and verify that retrieval
   can include and suppress provenance on request.
2. Record expired/review-due knowledge and confirm the default search excludes
   it while the explicit stale view marks it.
3. Record conflicting items in one contradiction group and confirm the open
   conflict marker is returned.
4. Record a policy-critical item and confirm it remains a candidate until an
   owner/admin creates a verified superseding item.
5. Create a niche passport and confirm project, market, source-backed
   knowledge, stale count, and open conflict count.
6. Configure `03:00`, `Europe/Moscow`, a time cap of at most 3600 seconds, and
   a non-zero monetary cap.
7. Schedule twice for one workspace/local date and confirm only one nightly
   run and job exist.
8. Restart the worker, run the internal canary queue, and confirm persisted
   item states, elapsed time, spend, job attempt, and audit events.
9. Force a slow or over-budget test researcher and confirm no next item starts,
   remaining items are skipped, and persisted values never exceed either cap.
10. Confirm a digest is absent with no significant changes.
11. Record an experiment and confirm cost, metrics, limitations, confidence,
    decision, source, and project-scoped observation/failure lineage.
12. Confirm another workspace and `anon` cannot read any Phase 4 row.

## Enable

```bash
export PROJECT_BRAIN_V4=true
docker compose up -d api project-brain-worker
```

Monitor learning duration/spend, queue age, failed/skipped research items,
dead-letter jobs, stale knowledge, conflicts, significant-change digests, and
unexpected emergency-pause transitions.

## Runtime rollback

```bash
export PROJECT_BRAIN_V4=false
docker compose up -d --force-recreate api project-brain-worker
```

This hides the Phase 4 API and stops both scheduling and claims. Do not delete
knowledge, sources, snapshots, runs, experiment lineage, jobs, or audit events.

## Empty-only schema compensation

Only before any Phase 4 row or Project Brain job exists:

```bash
export PROJECT_BRAIN_V4=false
export CONFIRM_PHASE4_ROLLBACK=drop-empty-phase4-project-brain
bash scripts/rollback-phase4-project-brain-migration.sh
```

The SQL guard refuses compensation as soon as any Phase 4 history exists.
