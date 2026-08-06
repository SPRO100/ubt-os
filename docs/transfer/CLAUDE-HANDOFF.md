# UBT-OS Claude Handoff

This file is a safe repository-only handoff for Claude Code. It contains no
credentials, tokens, private keys, production data, or live endpoints.

## Current snapshot

- Repository: `SPRO100/ubt-os`
- Branch: `codex/r06-control-surfaces-core`
- Current branch HEAD: `1a2abcfde36cecd334bd929b86bd9b40abdfb723`
- R6 component implementation SHA: `b92f188a86abe6f7bcbbbe0db452d44b4a9cf3a2`
- Base integration SHA: `cf348f2956c1057c65e9353457454cd5a862e572`
- Draft PR: [#76](https://github.com/SPRO100/ubt-os/pull/76)
- Final push CI: [30933139789](https://github.com/SPRO100/ubt-os/actions/runs/30933139789)
- Final PR CI: [30933142754](https://github.com/SPRO100/ubt-os/actions/runs/30933142754)

## Status

R6 Control Surfaces Core is **E1 PARTIAL / BLOCKED**, not fully accepted.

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

- `R6-AC-08`, `R6-AC-09`, `R6-AC-10`, `R6-AC-15`: Dashboard V4 requires
  explicit owner approval of concrete visual sources from the checksummed
  inventory before implementation.
- `R6-AC-14`: durable server-owned persistence and runtime resolver are not
  available; in-memory state is not runtime evidence.

E2 remains `DEFERRED BY OWNER`, E3/E4 remain `PENDING`, and production
readiness is `NO-GO`. Do not start R7.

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

Canonical v3/v4 specifications are immutable. Their SHA-256 values must not
change.

## Hard prohibitions

Do not merge to `main`, deploy, create servers/DNS/Supabase/Redis resources,
use credentials, contact real providers, enable feature flags, publish real
content, create paid resources, or claim E2/E3/E4 from mocks, fixtures,
documentation or local evidence. Do not remove legacy behavior. Keep Core
provider-neutral.

## Safe continuation

If the owner authorizes further repository work, use a separate milestone
branch and Draft PR from `codex/repository-first-core`. Keep one milestone per
PR. For R6, first resolve the two blockers above; otherwise stop and report
the blocker. Any runtime work requires a separate owner-approved release
candidate and real staging evidence.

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
