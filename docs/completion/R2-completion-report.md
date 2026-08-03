# R2 Project Brain Core — Completion Report

## Status

- component implementation SHAs: `8e2a132103bc20b77e785d55b86a7ec9d5422c67`, `0e5dd0222b88f96fac636fea24ac9279161640ee`, `a884aac3b9bf89daa87a2c02090102a68f0c3ed4`, `ccfa699ca0b112aff22176af8ea3fa9fb2c7ef47`, `94ea527da47c5df0839c2384b7625cc63cadf4d0`, `f3dc935f6987103a38afcb76632429df5519d509`, `0b749b3cd43d0680b10281fe481827ee78be437a`, `b7146e2e44979a06155af9949b96c89f58cbd55a`, `a689cb719fe202ea506b054fabffaea59cbf4d14`, `7a9051d6211a9906b36eaf0596fa96617e7ff000`;
- current evidence/CI HEAD: `7a9051d6211a9906b36eaf0596fa96617e7ff000`;
- branch: `codex/r02-project-brain-core`;
- Draft PR: [#67](https://github.com/SPRO100/ubt-os/pull/67), base `codex/repository-first-core`;
- E1: PASS at repository level; final exact-head independent attestations remain required by the autonomous merge gate;
- E2/E3/E4: not claimed; real research, workers and runtime remain deferred;
- production readiness: **NO-GO**.

## Scope delivered

- provider-neutral `ResearchProvider`, `DocumentExtractor`, `EmbeddingProvider` and
  `KnowledgeIndex` ports with normalized typed errors;
- immutable document, candidate, provenance, confidence and data-gap contracts;
- deterministic FTS fallback and closed test-only research source;
- explicit changed/duplicate/stale/conflicting/malicious/unavailable/rate-limited
  outcomes, with no implicit provider success;
- project/workspace-isolated additive migration 28 with RLS, idempotent ownership
  ledger, object ownership markers, composite foreign keys and guarded rollback;
- normalized content, deterministic supersession/conflict/metrics contracts,
  restart-safe nightly run key state machine with Europe/Moscow scheduling,
  time/cost caps and retry transitions, plus an explicit durable approval boundary;
- repository contract tests only. No real research provider, scheduler, worker,
  external account, credential, feature flag, deploy or paid resource was used.

## Acceptance and evidence

The seven locked R2 criteria are represented in
`docs/governance/autonomous-milestone-evidence-registry.json` and covered by
`tests/test_r2_project_brain_core.py`. Fixtures/fakes and CI are E1 repository
evidence only; they cannot satisfy E2/E3/E4. PostgreSQL 16 repository CI execution
passes on `postgres:16-alpine`; staging/runtime E2 and external research remain deferred.

## Checks

- local `ruff`, `py_compile`, smoke contract checks and `git diff --check`: PASS;
- push CI [30862541888](https://github.com/SPRO100/ubt-os/actions/runs/30862541888): PASS;
- PR CI [30862543786](https://github.com/SPRO100/ubt-os/actions/runs/30862543786): PASS;
- independent specification, architecture/security and testing/evidence audits:
  pending publication on exact final head.

## Rollback

Revert the R2 feature commits before integration, or run the guarded
`deploy/28_project_brain_core.rollback.sql` only after a verified backup and an
empty R2-owned data set. No runtime rollback or external side effect is claimed.
