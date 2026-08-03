# R1 Domain and Contract Foundation — Completion Report

## Status

- implementation SHA: `a33d834c3fe57d192dc6e74d4dd23b3912eefcbe`;
- branch: `codex/r01-domain-contract-foundation`;
- Draft PR: [#66](https://github.com/SPRO100/ubt-os/pull/66), base
  `codex/repository-first-core`;
- E1: pending exact-head CI and independent review/attestations;
- E2/E3/E4: not claimed; real runtime remains deferred;
- production readiness: **NO-GO**.

## Scope delivered

- canonical v3 Market-as-Subproject contract and API alias with existing
  composite workspace/project PostgreSQL isolation;
- one shared extensible `CurrencyCode` accepting `USDT`, `USD`, `RUB`;
- immutable `Money(amount, scale, currency)` and confirmed exchange snapshot
  contract with honest mixed-currency comparison;
- typed versioned monetization registry for CPL, CPA, CPS, revenue share, CPC,
  CPM, fixed reward, direct lead, margin, subscription and custom models;
- provider-neutral Artifact, Capability, normalized error, Source Adapter and
  closed registry ports with deterministic ingestion fallback;
- additive migration 27 with explicit budget/action scales and guarded rollback;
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
- full backend/PostgreSQL, Dashboard and security CI: pending exact PR head.

## Rollback

Revert the feature commit before integration, or run the guarded
`deploy/27_r1_contract_foundation.rollback.sql` after a verified backup. No
runtime or external rollback is applicable.
