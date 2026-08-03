# Lean Core Mode

Status: **OWNER-AUTHORIZED repository-only execution mode**

Lean Core Mode optimizes for a working private-first Core without changing
the canonical v3/v4 requirements, the 22 runtime gates, the 31 Deferred
Infrastructure Register tasks, or the evidence boundary. E1 repository
progress never closes E2, E3 or E4; production readiness remains `NO-GO`.

## Compact Ralph Loop

For each bounded Core block:

1. lock the functional scope and its traceability IDs;
2. implement a complete vertical slice with typed contracts, errors,
   idempotency and provider-neutral ports where relevant;
3. add or update the affected tests;
4. run targeted tests, lint/type checks and `git diff --check`;
5. self-review the complete diff line by line;
6. obtain one read-only independent review for non-trivial, security,
   isolation, migration, finance, provider-boundary or Dashboard changes;
7. fix findings and rerun the relevant full checks;
8. commit, push, wait for CI, and move to the next Core block.

Full backend/PostgreSQL, Dashboard and security CI is required after a
meaningful block, before a milestone merge, and after auth/RLS, migrations,
finance/currency, isolation, provider-boundary or Dashboard-architecture
changes. Small documentation or local changes use only targeted checks.

Keep one concise progress log instead of a report for every small block.
Create a Completion Report and Evidence Manifest only for a major milestone
or private-pilot readiness. Mocks, fixtures and documentation are never
runtime evidence.

## Boundaries

Core remains provider-neutral; concrete services belong only in adapters,
ADRs or configuration. Luna is not substituted when unavailable, and no
custom model/configuration workaround is permitted. At most one write-enabled
worker may operate in a worktree; delegated tasks must list exact files,
acceptance criteria, prohibited scope and required checks. The primary Sol
orchestrator retains final acceptance and merge authority.

No Lean Core action authorizes servers, staging, production, credentials,
external accounts, paid resources, real providers, publication, feature
flags, deployment, irreversible migrations or runtime E2/E3/E4 claims.
Stop only for a real external dependency, unresolved canonical contradiction,
data-loss risk, new product decision or an unfixable critical security risk.
