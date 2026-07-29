# Codex repository rules

Before planning, editing, or reviewing any work in this repository, read:

- `docs/governance/repository-first-governing-spec.md`;
- `docs/governance/repository-first-roadmap.md`;
- `docs/governance/deferred-infrastructure-register.md`.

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

The governing specification and roadmap remain proposals until the owner
explicitly accepts them. Do not start R1 or another milestone merely because
these instructions exist.
