# UBT-OS Claude Handoff

This file is a safe repository-only handoff for Claude Code. It contains no
credentials, tokens, private keys, production data, or live endpoints.

## Current snapshot

- Repository: `SPRO100/ubt-os`
- Integration branch: `codex/repository-first-core`
- Current integration HEAD: `23a3b6decd01978c44dacc2ce481121736224afa`
- Current reconciliation branch: `codex/reconciliation-evidence`
- Reconciliation base: `23a3b6decd01978c44dacc2ce481121736224afa`
- R6 component implementation SHA: `b92f188a86abe6f7bcbbbe0db452d44b4a9cf3a2`
- Base integration SHA: `cf348f2956c1057c65e9353457454cd5a862e572`
- Historical R6 PR: [#76](https://github.com/SPRO100/ubt-os/pull/76), merged into the integration branch.
- Owner-opened integration-to-main PR: [#118](https://github.com/SPRO100/ubt-os/pull/118); it is not Draft and must not be merged.
- Current push CI: [31249296617](https://github.com/SPRO100/ubt-os/actions/runs/31249296617), failure without steps.
- Current PR CI: [31249297842](https://github.com/SPRO100/ubt-os/actions/runs/31249297842), failure without steps.

## Status

R6 Control Surfaces Core is **E1 PARTIAL / BLOCKED**, not fully accepted.

Lean Core blocks C7, C10 and C11 have repository-only implementations and
local verification records, but they are not formal milestone PASS evidence:
they have no dedicated locked registry entries/manifests, and current CI is
not green. Historical component SHAs must not be presented as evidence for
the current integration HEAD.

Implemented repository scope:

- provider-neutral browser/fake-Telegram lifecycle;
- typed identity, workspace/project/subproject context, proposals and responses;
- owner/admin/editor/viewer authorization boundaries;
- high-risk owner-only approval and fail-closed feature-flag routing;
- context-switch confirmation and project-scoped replay protection;
- deterministic daily/weekly/on-demand reporting with USDT/USD/RUB separation;
- honest unavailable, retryable, DLQ, partial and mixed-currency states;
- typed API boundary and bounded cursor pagination.

Blocked criteria:

- `R6-AC-08`, `R6-AC-09`, `R6-AC-10`, `R6-AC-15`: visual acceptance against
  the inventoried raster sources is still not complete; the sources are not
  committed and pixel-level owner acceptance is pending.
- `R6-AC-14`: durable server-owned persistence and runtime resolver are not
  available; in-memory state is not runtime evidence.

E2 remains `DEFERRED BY OWNER`, E3/E4 remain `PENDING`, and production
readiness is `NO-GO`. Do not merge to `main` or start Runtime work.

## Required reading before any work

Read completely:

1. `AGENTS.md`;
2. `CLAUDE.md`;
3. `UBT-OS-Codex-Spec-v3.0-2026-07-25.md`;
4. `UBT-OS-Codex-Completion-Spec-v4.0-2026-07-27.md`;
5. `docs/governance/repository-first-governing-spec.md`;
6. `docs/governance/repository-first-roadmap.md`;
7. `docs/governance/deferred-infrastructure-register.md`;
8. `docs/governance/autonomous-ralph-loop-protocol.md`;
9. `docs/governance/autonomous-execution-state.json`;
10. `docs/completion/R6-completion-report.md`;
11. `docs/completion/evidence/R6/manifest.json`.
12. `docs/runbooks/operator.md`.
13. `tests/test_reconciliation_evidence.py`.

Canonical v3/v4 specifications are immutable. Their SHA-256 values must not
change.

## Hard prohibitions

Do not merge to `main`, deploy, create servers/DNS/Supabase/Redis resources,
use credentials, contact real providers, enable feature flags, publish real
content, create paid resources, or claim E2/E3/E4 from mocks, fixtures,
documentation or local evidence. Do not remove legacy behavior. Keep Core
provider-neutral.

## Safe continuation

The current bounded Claude task is repository-only environment/secret
inventory coverage. Allowed files are `ubt_os/core/env_inventory.py`,
`tests/test_env_inventory.py`, `docs/runbooks/operator.md` and the dedicated
reconciliation tests. Acceptance: discover names from Python, Compose,
deployment scripts and GitHub `vars`/`secrets` without reading values; keep
staging names separate from production `.env.template`; add regression tests;
run targeted tests, lint/type checks and `git diff --check`. Do not modify
canonical specs, migrations, workflows, feature flags, credentials, runtime
settings or production behavior. Return the exact diff and test results; final
acceptance remains with Codex/owner.

## Verification commands

```bash
git status --short --branch
git rev-parse HEAD
git diff --check
ruff check ubt_os/
mypy ubt_os/ --ignore-missing-imports
pytest tests/ -v --tb=short
```

The authoritative CI runs are the linked GitHub Actions checks above. A local
Python environment missing project dependencies is not a failure of the
repository; use CI as the authoritative clean-runner result.

## Handoff rule

Claude is an implementation assistant, not the final acceptance authority.
Before changing code, state the exact allowed files, acceptance criteria,
prohibited scope and tests. Final acceptance remains with the owner and the
repository governance gate.
