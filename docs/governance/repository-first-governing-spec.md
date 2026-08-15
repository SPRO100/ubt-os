# UBT OS Repository-First Governing Specification

Status: **APPROVED — OWNER ACCEPTED**

Decision date: 2026-07-29
Owner acceptance date: 2026-07-29
Audited governance SHA:
`4ff87037a7b4cb7d516eb3dc2eeedc8ba524fa36`

Autonomous execution amendment status:
**CONDITIONALLY OWNER-AUTHORIZED — ACTIVATES ONLY AFTER EXACT-HEAD INDEPENDENT
PASS AND R0.1 INTEGRATION**

This approval authorizes the repository-first order of work. The later owner
authorization dated 2026-07-29 and recorded in
`docs/governance/autonomous-ralph-loop-protocol.md` pre-authorizes continuous
repository-only R1–R9 execution only after R0.1 and that protocol pass
independent audit and are merged into `codex/repository-first-core`.

This document changes execution order and evidence disposition. It does not
remove any product requirement or lower any evidence requirement from:

1. the owner's explicit decisions;
2. `UBT-OS-Codex-Spec-v3.0-2026-07-25.md`;
3. `UBT-OS-Codex-Completion-Spec-v4.0-2026-07-27.md`.

When those documents require a real staging path, external canary, or owner
production acceptance, repository tests cannot replace it. This addendum only
allows later repository/core work to proceed while those runtime gates remain
honestly deferred.

## 1. Owner decision

UBT OS now uses two independent execution tracks.

### Repository/Core track

The active development track contains:

- architecture and typed domain contracts;
- backend, API/BFF, and Dashboard;
- data models, additive migrations, and guarded rollback;
- orchestrator, agents, Project Brain, projects, and subprojects;
- policy, approval, authorization, and audit;
- content production and publication calendars;
- attribution, costs, revenue, profit, and uncertainty;
- provider-neutral external service ports;
- closed adapter registries;
- deterministic fakes and contract fixtures;
- unit, PostgreSQL integration, API, Dashboard, migration, contract, and
  repository security tests.

### Infrastructure/Runtime track

The following work is deferred until a separate owner decision:

- staging or production Linux hosts;
- managed database/Auth, Redis, object storage, DNS, and HTTPS;
- deployment and feature-flag activation;
- real workers, queues, schedulers, and cron;
- Telegram webhook and real Telegram identities;
- external credentials;
- real AI, LLM, image, video, TTS, research, publication, affiliate, payment,
  analytics, or exchange-rate providers;
- E2 and E3 execution;
- canaries, load tests, performance baselines, and measured real costs.

The authoritative list is
`docs/governance/deferred-infrastructure-register.md`.

## 2. Evidence status model

The evidence levels retain their Completion Spec v4 meanings:

- `E1 PASS` means repository evidence is complete for the declared Core slice.
- `E2 DEFERRED BY OWNER` means integrated staging evidence is required but its
  execution is deliberately postponed. It is not `PASS`, closed, waived, or
  not applicable.
- `E3 PENDING` means a future real external canary is still required where the
  acceptance criterion calls for one.
- `E4 PENDING` means owner production acceptance has not occurred.
- `production readiness: NO-GO` remains mandatory until all launch gates pass.

An E1-complete Core slice may unlock the next repository-only Core slice.
It cannot unlock deployment, a real adapter, a canary, production traffic, or
an evidence claim above E1.

The deferred status itself is not evidence, cannot automatically transition
to `PASS`, and cannot satisfy any E2 acceptance criterion. Only new integrated
staging evidence reviewed under the Completion Spec can change E2. E2 remains
mandatory before launch.

If an existing evidence manifest schema only permits `pass`, `fail`, or
`blocked`, a deferred criterion remains mechanically `blocked` and must add
the explicit disposition `deferred_by_owner`. The human-readable report must
show `DEFERRED BY OWNER`.

## 3. Phase C1 status

The owner records:

| Level | Status |
|---|---|
| E1 | `PASS` |
| E2 | `DEFERRED BY OWNER` |
| E3 | `PENDING` |
| E4 | `PENDING` |
| Production readiness | `NO-GO` |

Accepted C1 repository implementation:
`8af6a8a3dec589b66f843bdecb2fada400e84dfc`.

The later documentation/preflight commit does not replace that implementation
SHA. C1 E2 remains mandatory before launch and is not represented by CI,
fixtures, local PostgreSQL, mocks, or the preparation-only staging preflight.

## 4. Repository-first phase rule

For C2–C11, every phase is split before implementation into:

1. `Core scope` — work that can be proven at E1 without credentials or live
   external side effects;
2. `Deferred runtime scope` — work requiring infrastructure or a real
   provider;
3. `E1 acceptance` — repository evidence required to advance the Core track;
4. `Runtime gates` — unchanged E2/E3/E4 evidence required before launch.

Before activation of the Autonomous Ralph Loop, starting a Core slice requires
a separate owner approval. After the protocol activation gate passes, R1–R9
repository-only slices may advance without a new owner confirmation, but every
slice still requires its own branch, Draft PR, complete E1 checks and
independent audit. R11 and Runtime work remain separately owner-authorized.

## 5. Provider neutrality

Core code must depend on capabilities and typed ports, never on a provider
brand. This applies to:

- LLM and text generation;
- research and search;
- embeddings and vector retrieval;
- image, video, TTS, captions, and media storage;
- publication and social platforms;
- affiliate/source/postback integrations;
- exchange rates, billing, and payments;
- messaging, alerts, and Telegram transport.

Provider names may appear only in:

- an adapter package;
- adapter-specific configuration;
- a capability/maturity catalog;
- an ADR evaluating that adapter;
- adapter contract tests and sanitized runtime evidence.

Higgsfield, OpenAI, Anthropic, Whop, Keitaro, Publer, Telegram, Supabase, Redis,
or any one social network must not define a core entity, state machine, queue
name, public contract, or business rule.

The canonical video port is specified in
`docs/architecture/video-generation-provider-contract.md`.

## 6. Anti-placeholder rule

Repository-first development must not accumulate non-functional stubs.

A Core slice is not E1-complete if any required path contains:

- `NotImplementedError`, unconditional placeholder success, or silent `None`;
- a TODO/FIXME without an owner, register ID, and acceptance criterion;
- a fake registered in a non-test runtime registry;
- a provider-shaped response leaking into the domain model;
- a hardcoded provider, platform, currency conversion, cost, or capability;
- direct database inserts used to simulate a completed external action;
- a UI success state not backed by canonical durable state;
- a migration without clean-install, upgrade, idempotency, and rollback-guard
  tests;
- an adapter interface without a conformance suite;
- an unavailable dependency that fails open.

Deferred behavior must return a typed `unavailable`, `unsupported`,
`pending_external`, or normalized error state. It must never claim success.

## 7. Core completion gate

Every Core slice must include, where applicable:

- typed request, response, event, money, and error contracts;
- deterministic IDs and idempotency boundaries;
- state machine and transition tests;
- authorization and RLS tests for owner, admin, editor, and viewer;
- workspace/project/subproject isolation;
- additive PostgreSQL 16 migration and guarded rollback;
- closed registry and dependency injection;
- deterministic fake implementing the same provider contract;
- timeout, retry, replay, duplicate, partial failure, and restart tests;
- append-only audit and cost events;
- honest unavailable/unknown/partial UI states;
- backend lint/type/tests, Dashboard lint/tests/build, security scans, and
  migration checks;
- documentation and a Deferred Infrastructure Register reference;
- no secrets, credentials, live endpoints, or external side effects.

## 8. Runtime boundary

Connecting a server later must be configuration and adapter work, not a domain
rewrite. Therefore:

- core services receive ports through explicit dependency injection;
- provider job IDs are stored separately from canonical job IDs;
- domain status is normalized and does not reuse provider status strings;
- webhooks and polling emit the same canonical event;
- money always includes amount representation and `CurrencyCode`;
- files cross the boundary as typed artifacts, not temporary provider URLs;
- queue/scheduler implementations sit behind durable job interfaces;
- provider capabilities are discovered and snapshotted;
- credentials are referenced by server-side secret handles, never stored in
  core entities;
- every real adapter must pass the fake-backed conformance suite;
- runtime configuration selects an allowlisted adapter; browser/LLM text
  cannot select an arbitrary module;
- disabling an adapter leaves canonical history readable and auditable.

## 9. Production No-Go

Repository-first progress does not change production readiness.

Production remains `NO-GO` while any mandatory E2, E3, E4, security,
backup/restore, real-provider, canary, performance, observability, rollback,
or owner acceptance gate is pending or deferred.

No feature flag may be enabled, no PR may be merged for deployment, and no
runtime resource may be created by authority of this document.

## 10. Branch, PR, and governance freeze policy

After the final independent governance audit and explicit owner acceptance,
the branch `codex/c01-orchestrator-spine` and Draft PR #62 are frozen. They
remain the review record for C1 and repository-first governance; R1–R9 must
not be implemented in that branch or PR.

The freeze prohibits product and milestone implementation. Its only permitted
future exception is a narrowly scoped, separately owner-approved Runtime-track
preparation change, such as updating the preflight release-candidate pin. That
exception must receive its own review and must not contain Core implementation.

The owner authorized `codex/repository-first-core` from the accepted governance
freeze SHA. R0.1 must pass its exact-head audit before merge into that branch.

Each Core milestone must:

1. use its own feature branch from the owner-approved integration baseline;
2. use its own Draft PR targeting the integration branch;
3. contain only one milestone;
4. pass its declared E1 checks and independent E1 audit;
5. satisfy the active Autonomous Ralph Loop PASS gate before merge into the
   integration branch.

Merging a milestone into the integration branch is repository integration
only. It does not authorize deploy, feature flags, runtime resources, or any
E2/E3/E4 acceptance claim.

Merging the integration branch or PR #62 into `main` is prohibited until the
applicable runtime gates pass and the owner separately authorizes that exact
merge. When a server is eventually connected, the combined release candidate
must undergo ancestry verification, reconciliation, and a final integrated
review before runtime evidence is collected.

## 11. Release-candidate SHA policy

`8af6a8a3dec589b66f843bdecb2fada400e84dfc` remains the historical C1
implementation SHA. It identifies the accepted C1 repository implementation;
it is not automatically the final deployable system.

After the authorized Core milestones are integrated, the owner must designate
one exact integration release-candidate SHA. Runtime E2, E3, and E4 evidence
must be produced against that owner-approved release-candidate SHA.

Runtime evidence must record:

- the exact release-candidate SHA;
- the relevant component implementation SHAs;
- ancestry proof that the accepted C1 implementation is present;
- reconciliation results for C1 behavior affected by later integration.

The historical C1 SHA must not be automatically deployed as the final system.
Any preflight workflow or variable pinned to a C1 SHA may be changed only by a
separate owner-approved change immediately before the Runtime track. After a
release-candidate SHA changes, all affected C1 scenarios must be repeated on
the new integrated SHA; evidence from an earlier SHA cannot be silently
carried forward.

## 12. Current execution boundary

- PR #62 remains Draft.
- R1 must not start until R0.1 and the Autonomous Ralph Loop Protocol pass
  independent audit and R0.1 is merged into `codex/repository-first-core`.
- After that activation gate, repository-only R1–R9 execution and E1
  integration are pre-authorized under the protocol.
- No external resource, credential, provider call, deployment, or flag change
  is authorized.
- R11, Runtime work and every E2/E3/E4 action remain separately
  owner-authorized.
