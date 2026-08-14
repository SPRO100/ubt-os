# Codex repository rules

Before planning, editing, or reviewing any work in this repository, read:

- `docs/governance/repository-first-governing-spec.md`;
- `docs/governance/repository-first-roadmap.md`;
- `docs/governance/deferred-infrastructure-register.md`.
- `docs/governance/autonomous-ralph-loop-protocol.md`;
- `docs/governance/autonomous-execution-state.json`.

These rules are mandatory:

- E1 repository evidence does not close or replace E2, E3, or E4.
- Production readiness remains `NO-GO` until every mandatory runtime gate and
  owner acceptance pass.
- Do not deploy, create external resources, use credentials, call real
  providers, or enable feature flags without separate owner authorization.
- Use one branch and one Draft PR per Core milestone. Do not mix milestones.
- Mocks, fixtures, local tests, and documentation are not runtime evidence.
- Core contracts, entities, states, and business rules must remain
  provider-neutral.
- Concrete services may appear only in adapters, ADRs, or configuration, never
  as mandatory Core dependencies.
- Stop and obtain owner confirmation before any action outside the currently
  authorized scope.
- After R0.1 and the autonomous protocol pass independent audit and are merged
  into `codex/repository-first-core`, run each repository-only R1–R9 milestone
  through the mandatory Ralph Loop. R11 and all Runtime work remain separately
  owner-authorized.
- Never merge a milestone unless `scripts/verify_autonomous_gate.py` passes
  against the exact PR HEAD and the owner-approved repository platform-control
  mode.

The detailed loop, merge gates, stop conditions and restart rules live in the
protocol. Keep this file compact. Never start R1 from an unmerged or unaudited
R0.1 baseline.
