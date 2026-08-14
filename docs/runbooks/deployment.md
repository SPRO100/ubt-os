# Deployment runbook

Status: repository evidence only (E1). Production is `NO-GO`; nothing in
this runbook has been rehearsed against a real deployed host. It describes
the documented mechanism, not a completed dry run.

## Scope

Bringing the legacy runtime, the versioned `/api/v1` gateway, and the
dashboard static bundle up on a host, and applying schema migrations in the
order the flag dependency graph (`ubt_os/core/flag_graph.py`) requires.

## Prerequisites (names only, see the environment/secret inventory)

- `WEBHOOK_SECRET` or `AGENTS_API_TOKEN` (authentication)
- `SUPABASE_URL`, a Supabase service credential
- Redis connection details
- Whichever provider credentials the enabled flags require (see
  `ubt_os/core/flag_graph.py`'s `requires_env` per flag)

## Procedure

1. Apply migrations in the order `ubt_os/core/flag_graph.py`'s
   `requires_migration` fields declare, via the matching
   `scripts/apply-*-migration.sh` script for each. Run
   `scripts/backup-before-migration.sh` first every time (see
   `backup-restore.md`).
2. Bring up the stack: `docker compose up -d`.
3. Compute the target flag set and its safe order:
   `ubt_os.core.flag_graph.rollout_plan(frozenset({...}))`. Enable flags in
   that order, verifying each step's `StopCondition.check` before moving to
   the next. Do not enable a flag whose `stop_condition` you have not
   verified.
4. Deploy the dashboard: `cd dashboard && npm run build && cp -r dist/*
   ../dashboard-static/`, commit, `git pull` on the host. No rebuild step is
   needed on the host itself — `dashboard-static/` is the served artifact.
5. Confirm `GET /health/live` (public) and, once `NEW_API_ENABLED=true`,
   `GET /api/v1/health/live` both respond.

## Verification

- `python -m ubt_os.cli.phase1_security_gate` passes against the deployed
  environment's variable set.
- Every flag enabled in step 3 has its `StopCondition.check` confirmed, not
  assumed.
- `GET /health/check-all` (or `/api/v1/health/ready` once enabled) reports
  every configured dependency healthy.

## Rollback

- Flags: follow each enabled flag's `StopCondition.stop_action` from
  `ubt_os/core/flag_graph.py`, in reverse dependency order
  (`dependents_of(flag)` names what depends on it and must come off first).
- Dashboard: revert the `dashboard-static/` commit and `git pull` again; the
  V3 shell has no compile-time dependency on any V4/BFF flag and keeps
  serving.
- Database: restore from the pre-migration backup (`backup-restore.md`) only
  if a migration itself must be undone — flag rollback alone never requires
  a restore, since every migration in this repository ships its own
  `*.rollback.sql` companion.
- `docker compose down` stops the stack without touching persisted data.
