# R5 Attribution and Economics Core — Completion Report

## Status

- implementation SHA: `06980cd47889ab9e1e6b8ad7488e87ceaa37d71b`;
- branch: `codex/r05-attribution-economics-core`;
- PR: [#74](https://github.com/SPRO100/ubt-os/pull/74), Draft, base `codex/repository-first-core`;
- E1: pending final exact-head CI and independent attestations;
- E2/E3/E4: not claimed; real capture, sources, rates, payouts and runtime remain deferred;
- production readiness: **NO-GO**.

## Scope delivered

- provider-neutral append-only attribution ledger with workspace/project/market/subproject lineage, configurable windows, qualified/direct/unknown dispositions and replay-safe paid/reversal events;
- bounded allowlisted redirect contract with signed HMAC input, nonce replay protection, rate limits, target status, query/PII minimization and explicit 307/no-store/no-referrer response metadata;
- typed Tourism `INBOUND_MESSAGE_RECEIVED` and Korea Auto `APPLICATION_RECEIVED` lead captures with honest accepted/unknown/unavailable states;
- closed Source Adapter catalog, all canonical source kinds, complete capability fallback and deterministic fake adapter with immutable snapshots;
- append-only economics ledger with provider-neutral monetization registry, USDT/USD/RUB amount-scale handling, corrections/reversals, OPEX categories, owner-time exclusion and separated per-currency profit totals;
- no real source, capture endpoint, exchange rate, payout, payment, credential, deploy or feature flag.

## Checks and evidence

- targeted R5 plus source-adapter regression tests: 26 passed on Python 3.11; R5 plus source-adapter plus governance checks: 59 passed;
- Ruff, compileall and `git diff --check`: PASS; CI is authoritative for mypy and full backend/PostgreSQL, Dashboard and security checks;
- exact-head push CI: [30908980850](https://github.com/SPRO100/ubt-os/actions/runs/30908980850) PASS; exact-head PR CI: [30908983956](https://github.com/SPRO100/ubt-os/actions/runs/30908983956) PASS;
- deterministic fakes and local tests are E1 repository evidence only and do not satisfy E2/E3/E4;
- R5-AC-01…11 are locked in the milestone evidence registry.

## Rollback and boundaries

Revert the R5 implementation commits before integration. No runtime migration, external resource, provider credential or production rollback is claimed. R6 and all Runtime-track work remain unstarted.
