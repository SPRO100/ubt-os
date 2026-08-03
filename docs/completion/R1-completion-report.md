# R1 Domain and Contract Foundation — Completion Report

## Status

- implementation SHA: `6e3cc84d31555f175633d51f2991e17323b5d791`;
- branch: `codex/r01-domain-contract-foundation`;
- Draft PR: [#66](https://github.com/SPRO100/ubt-os/pull/66), base
  `codex/repository-first-core`;
- E1: pending independent exact-head attestations;
- E2/E3/E4: not claimed; real runtime remains deferred;
- production readiness: **NO-GO**.

## Scope delivered

- canonical v3 Market-as-Subproject contract with first-class subprojects,
  composite project/workspace FKs, source-scope trigger and RLS;
- one shared extensible `CurrencyCode` accepting `USDT`, `USD`, `RUB`;
- immutable `Money(amount, scale, currency)` and confirmed exchange snapshot
  contract with honest mixed-currency comparison;
- typed versioned monetization registry with model-specific calculation and
  attribution semantics for all eleven mandatory models;
- provider-neutral Artifact, provenance, moderation, audit, capability,
  normalized error, Source Adapter and closed registry ports with deterministic
  S2S/Webhook/API/Scheduled/CSV/Manual fallback;
- additive migration 27 with explicit budget/action scales, immutable
  subproject policy refs and ownership-guarded rollback;
- repository contract tests for all eight locked R1 criteria.

## Evidence and boundaries

Evidence is repository-only E1. Fixtures and fakes prove contract behavior only;
they are not E2/E3/E4 runtime evidence. No external provider, credential,
server, feature flag, deploy, publication or paid resource was used. R2 and
all Runtime work are out of scope for this PR. C1 E2 remains `DEFERRED BY
OWNER`, mandatory and unpassed; E3/E4 remain pending.

## Checks

- `python -m compileall -q ubt_os tests`: PASS;
- targeted Ruff checks: PASS;
- `git diff --check`: PASS;
- targeted pytest is pending the repository CI Python runtime because this
  local Python 3.15 beta environment cannot install the required Pydantic
  wheel; no local test result is overstated;
- full backend/PostgreSQL, Dashboard and security CI: PASS on [push run](https://github.com/SPRO100/ubt-os/actions/runs/30843839463) and [PR run](https://github.com/SPRO100/ubt-os/actions/runs/30843845614).

## Rollback

Revert the feature commit before integration, or run the guarded
`deploy/27_r1_contract_foundation.rollback.sql` after a verified backup. No
runtime or external rollback is applicable.
