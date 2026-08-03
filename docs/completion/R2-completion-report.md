# R2 Project Brain Core — Completion Report

## Status

- component implementation SHA: `8e2a132103bc20b77e785d55b86a7ec9d5422c67`;
- current evidence/CI HEAD: `8cfa411b57895af987b885db398c06c53ad041bf`;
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
  ledger, composite foreign keys and guarded rollback;
- restart-safe nightly run key state machine and explicit policy approval boundary;
- repository contract tests only. No real research provider, scheduler, worker,
  external account, credential, feature flag, deploy or paid resource was used.

## Acceptance and evidence

The seven locked R2 criteria are represented in
`docs/governance/autonomous-milestone-evidence-registry.json` and covered by
`tests/test_r2_project_brain_core.py`. Fixtures/fakes and CI are E1 repository
evidence only; they cannot satisfy E2/E3/E4. PostgreSQL 16 execution against an
owner-approved runtime remains deferred.

## Checks

- local `ruff`, `py_compile`, smoke contract checks and `git diff --check`: PASS;
- push CI [30858134096](https://github.com/SPRO100/ubt-os/actions/runs/30858134096): PASS;
- PR CI [30858137982](https://github.com/SPRO100/ubt-os/actions/runs/30858137982): PASS;
- independent specification, architecture/security and testing/evidence audits:
  pending publication on exact final head.

## Rollback

Revert the R2 feature commits before integration, or run the guarded
`deploy/28_project_brain_core.rollback.sql` only after a verified backup and an
empty R2-owned data set. No runtime rollback or external side effect is claimed.
