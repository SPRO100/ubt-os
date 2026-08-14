# CI bootstrap integration exception — PR #182

Status: **OWNER-AUTHORIZED INFRASTRUCTURE EXCEPTION / NOT A CI PASS**

PR #182 introduces the repository-scoped, unprivileged `ubt-ci` execution
path required to remove the private repository's dependency on paid
GitHub-hosted minutes. Before this workflow exists on
`codex/repository-first-core`, a separate baseline-recovery branch cannot run
its own exact HEAD on that runner: its inherited workflow still selects
`ubuntu-latest`, whose jobs are rejected before their first step by the
account billing/spending-limit gate.

The first real self-hosted run of #182 proved the runner isolation and local
PostgreSQL preparation, then exposed three pre-existing integration-baseline
failures: eleven mypy errors, one committed-secret-scan false positive for the
canonical `token_expiring` account status label, and one timezone-dependent
Dashboard Vitest assertion. Those bounded corrections are isolated in Draft
PR #183 and passed the complete requested local verification matrix.

The owner authorized integrating #182 solely to make honest exact-head CI for
#183 possible. This exception does not reclassify any failed #182 run as
green, waive any check, authorize a merge to `main`, or provide E2/E3/E4
runtime evidence. PR #183 must produce real successful `test`, `security`, and
`dashboard` jobs on its exact HEAD before it may be integrated.
