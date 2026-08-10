# R6 Completion Report — Control Surfaces Core

Status: **E1 PARTIAL / BLOCKED (repository-only)**
Base integration SHA: `cf348f2956c1057c65e9353457454cd5a862e572`
Branch: `codex/r06-control-surfaces-core`
PR: #76

## Reconciliation note

This is the historical R6 component report for PR #76, not a current release
candidate report. The accompanying manifest is authoritative for criterion
disposition: `R6-AC-08`, `R6-AC-09`, `R6-AC-10`, `R6-AC-14` and `R6-AC-15`
remain blocked pending visual-source acceptance and durable server-owned
persistence. The historical CI result on `1b80ee9` cannot be reused as CI
evidence for the current integration HEAD `23a3b6decd01978c44dacc2ce481121736224afa`.
Current push and PR CI are failing because GitHub Actions jobs terminate
without steps while the repository quota is exhausted. E2/E3/E4 remain
unpassed and production readiness remains `NO-GO`.

Component implementation SHAs:

- control-surface and reporting core: `b92f188a86abe6f7bcbbbe0db452d44b4a9cf3a2`
- server-owned persistence port: `78ab657`, hardened in `f867707`
- Dashboard V4 Core: `12b537f`, hardened in `a36834a`

Mode: **Lean Core Mode** (owner-authorized). The compact loop applies —
self-review plus one independent review for non-trivial changes, rather than
three standing audits and a completion report per block.

## Scope delivered

One canonical browser/fake-Telegram lifecycle with project-scoped context
fencing, typed action proposals, role checks, replay/idempotency handling,
honest responder outage states, deterministic daily/weekly reports and
explicit USDT/USD/RUB mixed-currency uncertainty. Server-owned mutation and
bounded cursor contracts are included.

All control-surface state now lives behind a provider-neutral
`ControlSurfaceStateStore`. The engine holds no state of its own, so a durable
server-owned adapter is a drop-in replacement rather than an engine rewrite.
Both repository adapters report `durable = False`; runtime durability remains
deferred to Runtime integration and is not claimed here.

Dashboard V4 Core ships three canonical screens against the versioned gateway
only: Orchestrator First, Profit Center and Personal Cabinet, each rendering
loading, empty, partial, stale, unavailable and error states explicitly. The
capability and maturity view is derived from provider-neutral snapshots and
distinguishes a disabled capability from one waiting on an external
connection. V4 is opt-in behind `VITE_DASHBOARD_V4` and defaults to false; V3
remains the rollback path, unchanged.

## Acceptance

`R6-AC-01` through `R6-AC-15` are repository-tested.

`R6-AC-08` opened when the owner authorized Dashboard V4 work on 2026-08-06.
The inventory records `OWNER_APPROVED` with both sources `APPROVED` and their
SHA-256 values unchanged, so a later substitution stays detectable. The
inventoried raster sources are **not present in this repository**
(`binaryFilesCommitted: false`) and were not available to the implementation:
the screens follow each source's recorded purpose, not a pixel reference. That
limit is recorded in `ownerApproval.note` rather than left implicit, and a
visual acceptance against the actual files remains an owner step.

`R6-AC-14` is satisfied at the repository contract level — port, adapters,
resolver, project-scoped entities, serializable state and a lifecycle that
survives an engine restart against the same store. Durable runtime persistence
itself remains deferred; in-memory state is not runtime evidence and is not
presented as such.

## Verification

Exact-head push and PR CI pass on `1b80ee9` (`test`, `security`, `dashboard`).
Full local suite: 724 passed, 16 skipped, and one pre-existing
environment-only failure in `tests/test_dashboard_data_mutations.py`, which
asserts the compact JSON separators produced by the pinned `httpx2`. Ruff,
mypy across 144 source files, `git diff --check` from the integration base,
eslint, the dashboard build and the BFF bundle guard all pass.

One independent review covered the persistence port: PASS with no critical or
high findings, corroborated by a differential fuzz of the pre-change engine
against both adapters over roughly eighteen thousand dispatches with zero
behavioral divergence. Its medium and low findings were remediated in
`f867707`.

## Boundary

E2 remains `DEFERRED BY OWNER`. E3 and E4 remain pending. Production readiness
remains **NO-GO**. No real Telegram, server, external provider, credential,
staging environment, deployment, paid resource or feature flag was touched,
and no legacy behavior was removed.
