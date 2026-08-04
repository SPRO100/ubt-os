# R4 Account Fleet, Calendar and Publication Core — Completion Report

## Status

- implementation SHA: `c808b0d19e973673f196d1df54058a87cad7ae1e`;
- branch: `codex/r04-account-fleet-core`;
- PR: [#72](https://github.com/SPRO100/ubt-os/pull/72), ready for review, base `codex/repository-first-core`;
- E1: PASS at repository level after targeted tests and exact-head CI; terminal audit attestations remain tracked as pending until the exact-head merge gate;
- E2/E3/E4: not claimed; real accounts, providers, publication, workers and runtime remain deferred;
- production readiness: **NO-GO**.

## Scope delivered

- provider-neutral Account Fleet with immutable workspace/project/subproject boundaries, health and safety states, quotas, pagination and batching;
- deterministic Calendar Core with caps, intervals, stagger, conflicts, pause, resume and reschedule;
- typed publication lifecycle: draft, scheduled, queued, processing, pending confirmation, confirmed, canceled and failed;
- canonical async `PublicationAdapter` bridge with deterministic repository fake, normalized errors and no credential propagation;
- remote request IDs remain distinct from confirmed platform post IDs; uniqueness, replay and idempotency are enforced;
- bounded retry attempts, restart-safe JSON snapshot/restore, and no external side effects;
- deterministic fleet evidence for 1, 10, 100 and 1,000 logical accounts.

## Checks and evidence

- targeted R4 tests: PASS (`22 passed` on Python 3.11);
- Ruff, mypy, compileall and `git diff --check`: PASS;
- exact implementation-head push CI [30896646140](https://github.com/SPRO100/ubt-os/actions/runs/30896646140): PASS (backend/PostgreSQL, Dashboard, security);
- exact implementation-head PR CI [30896649845](https://github.com/SPRO100/ubt-os/actions/runs/30896649845): PASS (backend/PostgreSQL, Dashboard, security);
- no real provider, account, credential, publication, deploy, feature flag or external side effect was used;
- fakes, snapshots and documentation are E1 repository evidence only and do not satisfy E2/E3/E4.

## Rollback and boundaries

Revert the R4 implementation commit before integration. No runtime migration, external resource, provider credential or production rollback is claimed. R5 is not started.
