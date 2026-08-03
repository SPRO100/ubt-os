# Autonomous Repository-First Ralph Loop Protocol

**Status:** CONDITIONALLY OWNER-AUTHORIZED — ACTIVATES ONLY AFTER EXACT-HEAD
INDEPENDENT PASS AND INTEGRATION

**Owner authorization date:** 2026-07-29

**Applies to:** repository-only Core milestones R1–R9 after R0.1 PASS and
integration

This protocol records the owner's limited advance authorization for continuous
repository-first Core development. It supersedes earlier requirements for a
new owner confirmation after each ordinary repository-only milestone, but only
inside the boundary below.

It does not authorize R11, Runtime work, E2/E3/E4 acceptance, external side
effects, deployment or production readiness.

## 1. Activation gate

The protocol becomes active only when all conditions are true:

1. R0.1 contains the immutable canonical v3/v4 baseline.
2. Requirement IDs are 91/91 unique.
3. Runtime gates RG-01 through RG-22 remain complete and mandatory.
4. Deferred Infrastructure Register entries DIR-001 through DIR-031 remain
   complete and are not falsely closed.
5. All five roadmap gaps are `RESOLVED BY OWNER AMENDMENT`.
6. Dashboard V4 inventory metadata and source-package checksums are
   independently verified.
7. R0.1 and this protocol pass independent specification, architecture/security
   and testing/evidence audits on the exact PR HEAD.
8. Push and PR CI are green on that exact HEAD.
9. R0.1 is merged only into `codex/repository-first-core`.
10. The owner-approved repository platform-control mode in section 8 is
    recorded truthfully and the fail-closed exact-head gate passes in that
    mode.

Until all ten conditions pass, R1 must not start.

## 2. Authorized scope

After activation, the owner pre-authorizes:

- repository-only implementation of R1 through R9 in roadmap order;
- one feature branch and one Draft PR per milestone;
- local commits and pushes to those milestone branches;
- repository tests and CI remediation;
- independent audit by separate subagents;
- E1 acceptance when every protocol gate passes;
- merge of an E1-accepted milestone only into
  `codex/repository-first-core`;
- immediate transition to the next repository-only milestone.

This authorization does not apply to:

- merges into `main`;
- R11 SaaS Productization;
- staging or production deployment;
- servers, DNS, HTTPS, Supabase, Redis, Telegram or external accounts;
- credentials or secret values;
- paid resources or spending;
- real publication, canary or provider side effects;
- feature-flag activation;
- E2, E3 or E4 closure;
- legacy deletion;
- irreversible migrations;
- canonical v3/v4 changes;
- weakening RG-01…RG-22 or DIR-001…DIR-031.

## 3. Source lock and requirement lock

Before every milestone:

1. Read `AGENTS.md`, this protocol, execution state/log, canonical v3/v4,
   governing specification, roadmap, traceability matrix, Deferred
   Infrastructure Register and applicable completion evidence.
2. Verify canonical v3/v4 SHA-256 against
   `spec-baseline-readme.md`.
3. Resolve the current integration HEAD and prove milestone ancestry.
4. Enumerate all applicable requirement IDs, roadmap sections, runtime gates
   and DIR entries.
5. Write a testable acceptance checklist and explicit E1 exclusions.
6. Update traceability without removing or narrowing a requirement.
7. Record the locked scope in `autonomous-execution-state.json`.

No implementation starts while the requirement lock is incomplete.

## 4. Mandatory loop

Every milestone follows the same closed loop:

`Requirements → Plan → Implementation → Self-review → Tests → Independent
Audit → Remediation → Revalidation → PASS → Next milestone`

### A. Requirements and plan

- map every acceptance criterion to source requirements and evidence;
- identify migrations, rollback, authorization, RLS, isolation, money,
  idempotency and compatibility impacts;
- separate E1 repository evidence from deferred Runtime evidence;
- prevent silent scope reduction.

### B. Implementation

- branch from the current remote `codex/repository-first-core`;
- implement the complete repository-only scope;
- use typed contracts, validation, normalized errors, audit and guarded
  rollback where applicable;
- keep Core provider-neutral through ports, adapters and dependency injection;
- keep fakes in test-only registries;
- do not leave `NotImplementedError`, unconditional success, silent `None` or
  TODO/FIXME in place of required behavior;
- preserve legacy until its runtime replacement gates pass.

### C. Self-review

Review the entire diff line by line for:

- every acceptance criterion;
- architecture and dependency boundaries;
- workspace/project/subproject isolation;
- owner/admin/editor/viewer authorization and RLS;
- error, unavailable, partial and stale states;
- retry, restart, replay, idempotency and DLQ behavior;
- explicit amount/scale and USDT/USD/RUB separation;
- backward compatibility;
- migration clean install, upgrade, idempotency and guarded rollback;
- absence of secrets, credential values, live endpoints and external side
  effects;
- absence of legacy deletion and false success.

Self-review is never independent evidence.

### D. Tests

- add all necessary unit, integration, contract, PostgreSQL 16, RLS,
  migration, Dashboard, security and regression tests;
- run targeted checks first, then the complete required local suite;
- run full push and PR CI;
- treat every failed required test as a return to implementation/remediation;
- allow skips only with a documented reason; a skip cannot satisfy a mandatory
  E1 criterion;
- never represent a fixture, mock, local database row or document as
  E2/E3/E4.

### E. Independent audit

After local checks are green, delegate three independent reviews:

1. **Specification Auditor**
   - reads canonical requirements independently;
   - checks completeness, roadmap mapping and traceability;
   - searches for omitted, weakened or misinterpreted requirements.
2. **Architecture and Security Auditor**
   - reviews the exact diff and dependency boundaries;
   - checks isolation, authorization/RLS, migrations, rollback, privacy,
     secrets and hidden side effects.
3. **Testing and Evidence Auditor**
   - checks coverage and edge cases;
   - checks Completion Report and Evidence Manifest against actual code and
     CI;
   - rejects any runtime evidence overclaim.

Auditors receive requirements, the exact base/head SHAs, diff and verifiable
facts. They must not be told that PASS is expected. All three reports are
recorded and must name the audited SHA.

### F. Remediation and revalidation

- classify findings as critical, high, medium or low;
- fix every critical/high finding and every acceptance violation;
- add regression coverage;
- rerun self-review, tests and all affected independent audits;
- close a finding only with an actual fix or verifiable evidence;
- if one mandatory criterion still fails, try at least three materially
  different root-cause approaches before declaring a blocker.

### G. E1 PASS and integration

PASS requires all of the following simultaneously:

- every acceptance criterion passes;
- traceability is complete;
- targeted and full tests pass;
- push and PR CI pass on the exact head SHA;
- all three independent audits pass on that SHA;
- no unresolved critical/high or specification finding remains;
- Completion Report matches implementation;
- Evidence Manifest contains only truthful evidence;
- worktree is clean and local HEAD equals remote;
- production readiness remains honestly `NO-GO`.

Then:

1. record the component implementation SHA;
2. finalize Completion Report, Evidence Manifest and audit records;
3. update execution state and append the execution log;
4. push the evidence commit and rerun exact-head CI;
5. obtain the three exact-head audit attestations described in
   section 8 without changing the audited Git tree;
6. move the Draft PR to ready-for-review only after all gates pass;
7. run the trusted gate against the exact PR head: R0.1 uses its independently
   audited bootstrap copy; R1-R9 must extract and execute
   `scripts/verify_autonomous_gate.py` from the exact integration `baseSha`,
   never from the mutable feature tree;
8. merge only into `codex/repository-first-core`;
9. record merge SHA and new integration HEAD in the next milestone's initial
   state/log entry;
10. start the next repository-only milestone from that exact integration HEAD.

The evidence commit is the final in-tree commit before independent
attestation. An audit result is stored as a GitHub status on that exact SHA,
not by editing the audited tree. GitHub statuses are appendable and therefore
not intrinsically immutable: the gate evaluates the latest status per context,
its trusted transport publisher and durable evidence target. Auditor
independence is established by the three separate auditor sessions and their
reports, not by pretending that one repository operator is three identities.
This removes the self-referential cycle in which recording an audit would
create a new, unaudited HEAD.

## 5. State continuity

`autonomous-execution-state.json` is the machine-readable restart point.
`autonomous-execution-log.md` is append-only human-readable history.

SHA fields have distinct meanings:

- `baseSha`: integration HEAD from which the milestone branch was created;
- `implementationSha`: commit containing the implemented milestone behavior;
- `lastVerifiedSha`: exact commit most recently covered by the recorded tests
  and audits;
- `integrationSha`: merge commit or fast-forward integration HEAD after PASS.

The state file may honestly contain `null` while a SHA has not yet been
created or verified. It must never predict a future SHA. The pull-request
lifecycle is an enum (`draft`, `ready`, `merged`, `closed`), not a permanent
boolean invariant. After compaction or a new session, work resumes only after
state is reconciled with local Git, remote GitHub, PR, CI, the selected
repository platform-control mode and exact-head audit statuses.

Every state change records:

- milestone and Ralph phase;
- branch, base, implementation, verified and integration SHAs;
- PR;
- iteration;
- locked requirements and E1 exclusions;
- test and independent-audit status;
- findings;
- deferred tasks;
- next step;
- blockers;
- production-readiness status.

Each milestone state also locks:

- its validated milestone ID (`R0.1` or `R1` through `R9`);
- the milestone-specific Completion Report path;
- the milestone-specific Evidence Manifest path;
- the complete unique acceptance-criterion ID set.

The authoritative sets live in
`docs/governance/autonomous-milestone-evidence-registry.json`. R0.1 bootstraps
R0.1 and R1. Before creating each later branch, the preceding accepted
milestone must add the next milestone's complete `LOCKED` entry and pass
independent specification audit before it is merged into the integration
baseline. R1 through R9 load the registry from their exact `baseSha`, never
from their mutable feature-branch tree.

The merge validator derives safe repository-relative evidence paths from the
milestone ID, requires `manifest.phase` to match, binds the exact
milestone-specific criterion prefix and rejects path traversal, a descriptor
mismatch, a missing/duplicate/truncated criterion set, an unregistered
milestone or reuse of R0.1 evidence for a later milestone. A milestone branch
cannot make its own smaller set authoritative.

Every locked criterion also defines allowed evidence types and criterion-bound
artifact patterns in the integration-baseline registry. Repository evidence
must be a regular tracked Git blob present at the exact audited SHA. Ignored,
untracked, local-only, `.git` or generic unrelated files cannot satisfy a
criterion. Documentation remains ineligible as Runtime evidence.

The state committed into the evidence tree ends at
`awaiting_external_attestations`. The authoritative terminal result is the
combination of:

1. that immutable tree;
2. exact-head GitHub CI/check runs;
3. the latest trusted-transport exact-head independent audit statuses and
   their distinct, dereferenceable GitHub PR-comment evidence targets with
   machine-verifiable auditor-session envelopes;
4. the owner-approved repository platform-control mode;
5. PR state and merge metadata.

An external attestation does not rewrite repository history. The next
milestone records the prior merge SHA and links back to these immutable
external facts.

## 6. Fail-closed gate validation

The repository provides `scripts/verify_autonomous_gate.py`. Before any Core
milestone merge it must prove all of the following against GitHub:

- the requested SHA is a full 40-character object and equals local HEAD,
  remote branch HEAD and PR head;
- the milestone base is `codex/repository-first-core`;
- the PR is no longer Draft and is not closed;
- the integration base, implementation SHA and last verified SHA are valid
  ancestors of the exact PR head;
- the worktree is clean;
- required CI contexts are successful on the exact head;
- separate push and pull-request CI suites are successful on the exact head
  and originate from the allowlisted GitHub Actions app;
- the exact base-to-head `git diff --check` passes under the narrow canonical
  v3 whitespace attribute; canonical hashes still prohibit any byte change;
- after R0.1, the validator and `.github/workflows/ci.yml` Git blobs are
  byte-identical to the trusted integration `baseSha` versions;
- the latest value of all three independent audit contexts is successful on
  the exact head, has a unique durable HTTPS evidence target and comes from
  the allowlisted transport publisher for that audit class;
- each evidence target is one canonical GitHub PR comment with no query or
  alias, can be dereferenced through the GitHub API and contains exactly one
  envelope binding audit class, unique auditor-session ID, exact head/base
  SHAs, PASS verdict and zero unresolved critical/high/specification findings;
  the comment must be unedited and its complete UTF-8 body SHA-256 must equal
  the digest in the corresponding commit-status description;
- the selected repository platform-control mode is explicitly
  owner-authorized and truthfully represented;
- in `server_enforced` mode, `main` and `codex/repository-first-core` have
  strict required checks, enforced administrator protection,
  pull-request-only changes, no force pushes, no deletion, no bypass
  allowances and required conversation resolution; every required context is
  app-bound;
- in `procedural_fail_closed` mode, the repository is pinned to
  `SPRO100/ubt-os`, PR head/base/fork point and remote heads match, exact-head
  push and PR CI pass, three separate auditor-session reports are published,
  the gate command passes immediately before merge and the operator merges
  only the audited PR into `codex/repository-first-core`;
- the selected platform-control authorization commit/source is in the audited
  ancestry; after R0.1, every feature branch must exactly inherit that control
  from its integration `baseSha` and cannot self-declare a mode change;
- repository identity, origin, PR number/URL/base/head and remote head match
  the pinned `SPRO100/ubt-os` trust domain;
- `baseSha` belongs to remote integration history and equals the exact
  `git merge-base`/fork point between the PR head and GitHub `PR.base.sha`;
- state is at `awaiting_external_attestations`, has no open findings or
  blockers, and records the selected platform-control mode truthfully;
- the Completion Report and Evidence Manifest exist, identify the
  implementation SHA and evidence boundary, and contain no unresolved blocker
  other than the exact-head external attestation dispositions;
- production readiness is `NO-GO`.

Missing, stale, ambiguous, unreachable or mismatched data fails the command.
Documentation, a local state edit or a prior-SHA status cannot override it.

For R1-R9 the operator first resolves the exact GitHub PR base SHA, confirms it
equals the state/fork point, extracts the gate with
`git show <baseSha>:scripts/verify_autonomous_gate.py` into a temporary file,
and executes that extracted trusted copy from the repository root. Executing a
feature-tree copy is prohibited. R0.1 is the one-time bootstrap exception and
requires three independent exact-head audits of the gate and workflow before
integration.

## 7. Error and stop behavior

Ordinary test failure, red CI or an audit finding is not a stop condition.
Diagnose, remediate, add regression coverage and repeat the loop.

Stop only when:

- spending is required;
- credentials are required;
- production or an external account must be changed;
- no independent repository-only work remains without server/staging;
- canonical requirements have an unresolved contradiction;
- a new product decision is required;
- an action could lose real data;
- three materially different remediation approaches fail a mandatory
  criterion;
- a critical security risk cannot be safely resolved in repository scope.

A stop report records completed work, milestone/phase, SHA/PR, CI, audits,
exact blocker, attempts, one owner question and the safest default.

## 8. Exact-head independent attestation and repository platform control

The authoritative independent audit contexts are:

- `independent-audit/specification`;
- `independent-audit/architecture-security`;
- `independent-audit/testing-evidence`.

Each auditor independently receives the canonical sources, exact base/head
SHAs, full diff, test evidence and source package path where local artifact
verification is required. Each result must be posted to the audited commit as
`success`, `failure` or `error`, with a durable target URL or PR evidence
reference. A status on any other SHA is irrelevant. Auditors may not share
their conclusions before independently finishing.

Each audit context records a trusted transport publisher in the execution
state. The gate uses the latest status ID for each context, rejects a later
failure/error and accepts only a canonical comment target of the form
`https://github.com/SPRO100/ubt-os/pull/<PR>#issuecomment-<ID>`. It
dereferences the comment and validates exactly one `UBT-OS-AUDIT-ATTESTATION`
JSON envelope containing the audit class, unique auditor-session ID, exact
audited and base SHAs, PASS verdict, zero unresolved
critical/high/specification findings and a non-empty summary. Query aliases,
arbitrary fragments, duplicate IDs, unreachable comments, publisher mismatch
or malformed/contradictory envelopes fail closed. The comment must have equal
creation/update timestamps, and the status description must be
`ubt-os-audit-sha256:<lowercase SHA-256 of the complete UTF-8 comment body>`.
The three audit reports must
identify three separate auditor sessions and independently state the exact
audited SHA.
The repository operator may publish all three reports and statuses: transport
identity is not auditor identity and must not be presented as such.

Two platform-control modes are defined:

1. `server_enforced` is preferred when the GitHub plan supports it. The
   required CI contexts are `test`, `security` and `dashboard`; both `main`
   and `codex/repository-first-core` must require those contexts plus all three
   audit contexts with strict branch freshness, enforced administrator
   protection, pull-request-only changes, conversation resolution and force
   push/deletion disabled. Bypass allowances must be empty and all required
   contexts must be bound to trusted GitHub Apps.
2. `procedural_fail_closed` is the owner-authorized mode for the current
   private GitHub Free repository. It does not claim server-side branch
   protection. The operator must keep the PR Draft until the immutable
   evidence tree, exact-head push/PR CI and three independent auditor-session
   reports pass; publish distinct durable report targets; move the PR to ready;
   run the validator immediately before merge; merge only that exact PR head
   into `codex/repository-first-core`; and verify the resulting integration
   ancestry. Direct/force pushes and merging any other SHA are forbidden by
   this governance protocol.

The R0.1 authorization commit and amendment path are pinned in execution
state. Every R1–R9 feature branch loads platform control from its trusted
integration `baseSha`; a feature-tree change to the mode or authorization is
rejected. Changing modes, buying a plan, making the repository public or creating
publisher apps remains an external owner decision. Lack of paid branch
protection does not by itself block repository-only work in the explicitly
authorized `procedural_fail_closed` mode. Neither mode authorizes `main`
merge, deploy, Runtime work, external resources, credentials, flags or an
E2/E3/E4 claim.

The PR begins as Draft. It may become ready only after the immutable evidence
tree, exact-head CI and all three audit statuses pass. The ready transition
does not alter the Git tree. A gate-approved procedural or server-enforced
merge into the integration branch activates the next repository-only
milestone; it does not authorize a merge to `main`, Runtime work or any
E2/E3/E4 claim.

## 9. Evidence boundary

- E1 PASS never changes E2/E3/E4.
- `DEFERRED BY OWNER` is not evidence and cannot become PASS automatically.
- All 22 initial runtime gates remain mandatory for initial production
  readiness.
- All 31 DIR items retain their real closure criteria.
- R11 remains future/post-private-launch and separately owner-authorized.
- Production readiness remains `NO-GO` until all applicable Runtime evidence
  and final owner E4 acceptance pass.
