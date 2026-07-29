# UBT OS Repository-First Roadmap

Status: **APPROVED — OWNER ACCEPTED**

Owner acceptance date: 2026-07-29
Audited governance SHA:
`4ff87037a7b4cb7d516eb3dc2eeedc8ba524fa36`

Autonomous execution amendment status:
**CONDITIONALLY OWNER-AUTHORIZED — ACTIVATES ONLY AFTER EXACT-HEAD INDEPENDENT
PASS AND R0.1 INTEGRATION**

This approval authorizes the repository-first order of work. The later owner
authorization recorded in
`docs/governance/autonomous-ralph-loop-protocol.md` pre-authorizes continuous
repository-only R1–R9 execution only after the R0.1/protocol activation gate
passes. R11 and Runtime work remain separately owner-authorized.

This roadmap applies
`docs/governance/repository-first-governing-spec.md` to Completion Phases
C1–C11. “Core complete” below means E1 repository evidence only. It never
means that the Completion Phase has passed its required E2/E3/E4 gate.

## 1. Development sequence

| Core milestone | Completion phases | Repository outcome | Deferred outcome |
|---|---|---|---|
| R0 Governance freeze | C1/all | two-track rules, deferred register, provider ports | all infrastructure |
| R1 Domain and contract foundation | C2–C6 | shared money, artifact, adapter, event, error, capability, and subproject contracts | real providers |
| R2 Project Brain Core | C2 | ingestion/retrieval/provenance/conflict/nightly state machines with deterministic sources | real research, embeddings, scheduler, digest delivery |
| R3 Content Production Core | C3 | canonical lineage, handlers, media ports, experiments, policy/compliance | real LLM/image/video/TTS/storage |
| R4 Calendar and Publication Core | C4 | calendar, PublicationAdapter, durable publication lifecycle, fake platform | real platform account and post |
| R5 Attribution and Economics Core | C5 | click/lead/conversion lineage, source adapters, costs/revenue/profit by currency | DNS, real capture/source/rates/payouts |
| R6 Control Surfaces Core | C6/C10 | browser/Telegram parity contract, reports, Dashboard V4 against canonical fake API only after hash-verified inventory and owner source approval | webhook, real delivery, real pilot data |
| R7 Repository Security and Operations | C7 | CI, migrations, RLS, secret scans, failure models, observability contracts | external probes, restore, load and runtime failure injection |
| R8 Pilot Definitions | C8/C9 | typed pilot policies, fixtures, evidence schemas, stop rules | both real pilots |
| R9 Cutover Preparation | C11 | parity matrix, reconciliation queries, runbooks, flag dependency graph | staging/production cutover and 72-hour observation |
| R10 Runtime integration | C1–C11 | no new domain design | all deferred E2/E3/E4 work in dependency order |
| R11 SaaS Productization | Future/post-private-launch | tenant/workspace provisioning, plans, entitlements, quotas, metering, subscription lifecycle, billing port and SaaS authorization | real payments, billing credentials, legal documents, pricing and production SaaS |

R1 must precede provider-facing work so later adapters cannot force a provider
shape into the core.

R11 is a future milestone. It may start only after the initial private-first
launch, acceptance of both real pilots and explicit owner confirmation of
profitability. R11 is not a gate for that initial personal launch and is not
part of initial runtime gates RG-01 through RG-22.

## 2. Cross-phase Core foundation

Before C2/C3 implementation, R1 establishes:

- projects and subprojects as first-class isolated Core entities;
- canonical `Workspace → Project → Subproject → Market/Campaign` ownership and
  composite isolation boundaries;
- immutable policy/version references for project and subproject work;
- shared extensible `CurrencyCode`, money, cost, revenue, and
  exchange-snapshot contracts with mandatory base currencies `USDT`, `USD`,
  and `RUB`;
- explicit amount/scale money representation with no implicit assumption of
  two decimal places, no invented USDT precision, and no cross-currency
  aggregation without a confirmed exchange-rate snapshot;
- a versioned typed monetization registry covering CPL, CPA, CPS, revenue
  share, CPC, CPM, fixed reward, direct lead, margin, subscription, and custom
  models without an affiliate-provider dependency;
- shared artifact, provenance, capability, moderation, audit, and normalized
  error contracts;
- durable job/outbox/idempotency ports independent of Redis, cron, or a worker
  vendor;
- provider-neutral research, LLM, media, storage, publication, source,
  exchange-rate, and messaging ports;
- a provider-neutral Source Adapter contract for campaign/offer import and
  synchronization, immutable terms snapshots, assets, allowed GEO/platform
  mapping, monetization mapping, link/sub-ID rules, conversion/payout
  ingestion, status/currency mapping, correction/reversal and connection
  health;
- typed Source Adapter capability metadata for API, webhook, S2S postback,
  CSV and manual support, authentication type, refresh support, rate limits,
  last successful synchronization, last normalized error and schema version;
- a versioned typed source-kind registry covering affiliate network, direct
  advertiser, own business, marketplace, content rewards, social
  monetization, manual source and custom source;
- deterministic capability fallback:
  `S2S/Webhook → API → Scheduled import → CSV → Manual`;
- closed production registries and separate test-only fake registries;
- a legacy adapter inventory, including provider-shaped queue/service names
  that must not become new canonical names.
- tenant-ready workspace and isolation boundaries plus extension points for
  future provisioning, entitlements, quotas, metering, subscription lifecycle,
  and provider-neutral billing, without implementing SaaS behavior in R1.

R1 E1 acceptance requires:

1. Project/subproject cross-boundary rejection at API and PostgreSQL/RLS
   levels, contract versioning, fake conformance suites, and no provider SDK
   imported by a domain package.
2. `CurrencyCode` accepts `USDT`, `USD`, and `RUB`, remains extensible and is
   used consistently by shared money contracts.
3. Money uses explicit amount and scale; tests prove that neither two decimal
   places nor unconfirmed USDT precision is assumed.
4. Mixed currencies remain separate without a confirmed exchange-rate
   snapshot, and Dashboard-facing formatting remains honest.
5. The versioned typed monetization registry covers CPL, CPA, CPS, revenue
   share, CPC, CPM, fixed reward, direct lead, margin, subscription, and
   custom. Contract tests cover calculation, currency, attribution
   requirements, revenue/cost behavior, unknown/partial states and
   corrections/reversals for every model.
6. Tenant-ready boundaries and extension points are tested without user
   registration, tenant provisioning, subscription or billing implementation.
7. R1 contains no real affiliate adapter, payment integration, credential or
   external payment.
8. Source Adapter conformance tests cover every required capability, metadata
   field, source kind, mapping, unavailable/partial state, correction/reversal,
   health state and deterministic fallback without calling an external
   provider.

### What can be implemented without a server

| Completion phase | Repository/Core E1 without server | Full Completion Phase without runtime |
|---|---|---|
| C1 | Already `PASS` | No — E2 deferred |
| C2 | Yes: all domain, ingestion, retrieval, provenance, scheduling logic and fakes | No — real sources/digest require E3 |
| C3 | Yes: canonical content lineage, handlers, provider ports, fakes and tests | No — real provider/storage evidence requires E2/E3 |
| C4 | Yes: calendar/publication lifecycle, adapter contract and fake platform | No — real post ID and owner canary require E3/E4 |
| C5 | Yes: attribution/economics/source contracts and deterministic integration tests | No — HTTPS/capture/source evidence requires E3 |
| C6 | Yes: control-plane logic, fake transport and report generation | No — real Telegram delivery requires E3/E4 |
| C7 | Partly: all repository CI/security/runbook/contract work | No — perimeter, restore, load and runtime evidence require E4 |
| C8/C9 | Partly: pilot policies, isolation, stop rules and evidence schemas | No — the pilots themselves are external E4 |
| C10 | Yes: Dashboard implementation and deterministic visual/accessibility tests | No — real data and owner acceptance require E2/E4 |
| C11 | Partly: parity/reconciliation/runbooks and dry-run tooling | No — cutover and observation require E4 |
| Future R11 | Yes when separately authorized after private launch: provider-neutral SaaS Core | No — real payments, legal/commercial setup and production SaaS require separate future runtime acceptance |

No phase after C1 may be described simply as “complete” on repository evidence.
Use “Core E1 complete; runtime evidence pending/deferred.”

## 3. Phase-by-phase split

### C1 — Orchestrator Integration Spine

Core status: `E1 PASS`.

Deferred:

- integrated staging scenarios;
- real browser/Telegram runtime parity;
- credentials, deploy, flags, and runtime restart observation.

Runtime status: `E2 DEFERRED BY OWNER`, `E3 PENDING`, `E4 PENDING`,
production `NO-GO`.

### C2 — Project Brain and Nightly Learning

Repository/Core scope:

- provider-neutral `ResearchProvider`, document source, extractor, embedding,
  and index ports;
- immutable source/candidate/item/conflict/provenance models;
- malicious content, size/type, normalization, chunk, dedupe, freshness, and
  supersession rules;
- FTS fallback and optional embedding capability;
- niche passport and knowledge-gap model;
- nightly run scheduler state machine, time/cost caps, restart/dedupe;
- project/global boundaries and cross-tenant sharing disabled;
- deterministic document, search, and metrics fakes.

Deferred:

- owner selection of a real research/embedding provider;
- real web/search/official-source ingestion;
- real scheduler/worker execution;
- staging digest delivery and E3 source evidence.

E1 acceptance:

1. All ports and normalized errors are typed and provider-neutral.
2. PostgreSQL migration passes clean install, upgrade, idempotency, RLS, and
   guarded rollback on PostgreSQL 16.
3. Deterministic fakes cover changed, duplicate, stale, conflicting,
   malicious, unavailable, and rate-limited sources.
4. Every answer exposes knowledge IDs, provenance, confidence, and data gaps.
5. Restart and repeat do not duplicate a nightly run or unchanged knowledge.
6. Policy-critical knowledge cannot activate policy without approval.
7. No external source or fake is claimed as E3.

### C3 — Canonical Content Production

Repository/Core scope:

- Blueprint → Master → Revision → Platform Variant → Account Edition lineage;
- closed typed handlers and policy/compliance gates;
- provider-neutral text, image, video, TTS, caption, and storage ports;
- `VideoGenerationProvider` contract and conformance suite;
- cost/currency, model/version, prompt hash, moderation, retry, and audit;
- deterministic media artifacts and failure-capable fakes;
- experiments and shared-cost allocation.

Deferred:

- real AI/LLM/image/video/TTS calls;
- server-owned object storage;
- runtime workers and measured quality/speed/cost;
- E2/E3 real content evidence.

E1 acceptance:

1. One deterministic Blueprint produces immutable traceable variants and
   editions without direct database fixtures.
2. Unsupported/policy-prohibited claims fail closed.
3. Duplicate jobs do not duplicate assets or cost events.
4. Partial provider failure is durable, retryable, and visible.
5. All providers pass the same contract suite; no provider is selected by
   free text.
6. Video quality, speed, and cost observations use normalized fields.
7. No fake artifact is presented as externally generated.

### C4 — Publication and Calendar Core

Repository/Core scope:

- platform-neutral connection, account, capability, calendar, and publication
  models;
- configurable Account Fleet with no hardcoded account-count limit;
- `PublicationAdapter` contract and deterministic fake adapter;
- draft/schedule/queue/process/confirm/cancel/fail lifecycle;
- remote request ID separated from confirmed platform post ID;
- daily caps, intervals, stagger, pause, retry, dedupe, and alerts;
- Dashboard calendar and lifecycle states using canonical API.

Deferred:

- selection and credentials for the first real platform adapter;
- real scheduling/publication/status/metrics;
- real platform post ID and E3/E4 canary.
- real throughput, server capacity and the maximum number of simultaneously
  active accounts, measured only in R10 on an owner-approved server.

E1 acceptance:

1. Contract suite covers synchronous and asynchronous providers.
2. `published` is impossible without a confirmed normalized post ID.
3. Retry/replay cannot create a second canonical publication.
4. Account/project/capability mismatch fails closed.
5. Calendar caps and pause prevent claims deterministically.
6. Provider errors are normalized and contain no credentials.
7. Fleet size is configurable and no domain/API/query path imposes a hardcoded
   account-count limit.
8. Deterministic/property tests cover at minimum 1, 10, 100 and 1,000 logical
   accounts.
9. Pagination, batching, quotas, caps and account health/safety states remain
   deterministic at every tested size.
10. Project/subproject isolation, duplicate/replay protection and bounded
    memory/query behavior are verified at every tested size.
11. The 1,000-account tests create no external accounts and perform no real
    publication.

The 1,000 logical-account test is E1 repository evidence only. It does not
prove runtime capacity, throughput or a safe simultaneous-account maximum.
Those limits are measured during R10 Runtime Integration on the
owner-approved server.

### C5 — Attribution, Leads, Costs, Revenue, and Profit Core

Repository/Core scope:

- tracking link, click, lead, conversion, payout, reversal, and source
  contracts;
- generic `CaptureAdapter`, `AffiliateSourceAdapter`,
  `ExchangeRateProvider`, and cost provider ports;
- Source Adapter campaign/offer import and synchronization, terms snapshots,
  assets, allowed GEO/platform mapping, monetization mapping, link/sub-ID
  rules, conversion/payout ingestion, status/currency mapping,
  correction/reversal and connection-health behavior;
- Source Adapter capability metadata for API, webhook, S2S postback, CSV and
  manual support, auth type, refresh support, rate limits, last successful
  synchronization, last normalized error and schema version;
- versioned source kinds: affiliate network, direct advertiser, own business,
  marketplace, content rewards, social monetization, manual source and custom;
- deterministic capability fallback:
  `S2S/Webhook → API → Scheduled import → CSV → Manual`;
- Last Qualified Click, direct, explicit unknown, dedupe, replay, and HMAC
  rules;
- immutable cost/revenue events and allocations;
- mandatory base currencies `USDT`, `USD`, and `RUB` through an extensible
  `CurrencyCode`;
- explicit amount/scale representation without an implicit two-decimal or
  USDT-precision assumption;
- profit/CPL/CPA/ROI views that never mix currencies without a confirmed
  exchange-rate snapshot and return separate currency totals otherwise;
- versioned typed monetization registry behavior for CPL, CPA, CPS, revenue
  share, CPC, CPM, fixed reward, direct lead, margin, subscription, and custom;
- project/campaign/source/offer/publication lineage;
- deterministic source, rate, form, bot, postback, and CSV fakes.

Deferred:

- DNS/HTTPS tracking domain;
- real browser redirect and form/bot/webhook;
- affiliate/source credentials and postbacks;
- confirmed exchange-rate snapshots, invoices, payouts, and actual costs;
- E3 external capture evidence.

E1 acceptance:

1. Duplicate or replayed events cannot duplicate conversion, payout, or cost.
2. Unknown attribution remains explicit.
3. Paid/reversed transitions are append-only.
4. Currency totals remain separated without a confirmed snapshot.
5. Source/provider unavailability cannot block a bounded redirect contract or
   create false attribution.
6. Core naming and behavior are not Whop-, Keitaro-, or network-specific.
7. `USDT`, `USD`, and `RUB` pass calculation, storage, API and honest
   Dashboard-formatting tests without invented precision.
8. Every monetization model passes contract tests for calculation, currency,
   attribution requirements, revenue/cost behavior, unknown/partial states and
   corrections/reversals.
9. The monetization registry is versioned, typed and provider-neutral; no real
   affiliate adapter or payment is implemented as part of R1 or this Core
   acceptance.
10. Source Adapter conformance tests cover import/sync, immutable snapshots,
    assets, GEO/platform and money/status mappings, link/sub-ID rules,
    conversion/payout/reversal ingestion, health, capability metadata, all
    source kinds and each deterministic fallback transition.
11. Source Adapter tests use only deterministic fakes; no real affiliate
    adapter, account, credential, postback or provider sync is invoked.

### C6 — Telegram Control Plane and Reports Core

Repository/Core scope:

- transport-neutral message, identity, context, confirmation, delivery, and
  pagination contracts;
- one canonical conversation/action/approval/report lifecycle shared with the
  browser;
- deterministic Telegram transport fake;
- daily/weekly report generation from canonical repository data;
- delivery retry/dedupe, honest no-data, mixed-currency, and outage behavior;
- links into Dashboard without storing secrets in the client.

Deferred:

- real bot, webhook, secret token, linked identity, and delivery;
- real cron/report worker;
- E3/E4 Telegram acceptance.

E1 acceptance:

1. Browser and fake Telegram surface produce identical canonical state.
2. Context changes are atomic and cannot carry a destructive confirmation.
3. Duplicate updates and stale confirmation tokens are rejected.
4. Outage produces retry, never false `delivered`.
5. Reports expose confidence, missing data, and currency boundaries.
6. No Telegram-specific identifier grants authorization by itself.

### C7 — Security and Operations

Repository/Core scope:

- complete CI gates for Python, PostgreSQL 16, RLS, migrations, Dashboard,
  API contracts, dependencies, images/config where locally buildable, secret
  scanning, and forbidden frontend markers;
- observability event/metric/alert contracts;
- failure-injection fakes for DB, queue, storage, providers, Telegram, and
  partial batches;
- backup, restore, incident, rollback, and reconciliation scripts/runbooks
  that are safe-by-default and dry-run/guarded where applicable.

Deferred:

- perimeter/TLS/port probes;
- off-host encrypted backup and real restore rehearsal;
- real container/image environment scan if it requires a runtime registry;
- real observability backend;
- server performance/load baseline and runtime failure injection;
- E4 owner gate.

E1 acceptance:

1. Every required repository check is reproducible in CI.
2. High/critical repository findings are zero or explicitly owner-blocked.
3. Failure tests never create false success or lose append-only history.
4. Rollback and restore tools refuse ambiguous/destructive targets.
5. Runtime-only checks are present in the Deferred Infrastructure Register and
   are not reported as passed.

### C8/C9 — White Pilot Definitions

Repository/Core scope:

- typed Tourism and Korea Auto pilot policies;
- independent project isolation;
- conversion definitions, calendars, budgets, stop rules, test marking, and
  observation windows;
- controlled-lead/application event contracts;
- evidence manifest schema and deterministic rehearsal fixtures;
- honest reports that separate test and business outcomes.

Deferred:

- real accounts, content, posts, forms/messages/applications;
- observation windows, real costs/CPL, daily/weekly delivery;
- backup freshness and owner E4 acceptance.

E1 acceptance:

1. Both pilot definitions compile against the same provider-neutral core.
2. Cross-project data, identities, and economics are rejected.
3. Test events are excluded from business KPI.
4. No fixture can set a real-canary gate.
5. Stop/pause and evidence requirements are machine-tested.

### C10 — Dashboard V4

Dashboard V4 implementation must not start until
`docs/design/dashboard-v4-reference-inventory.json` has been hash-verified and
the owner has explicitly approved the specific visual sources to use. Presence
in the package or inventory is not design approval. Replacing an inventoried
asset or changing its hash requires explicit owner approval and an updated
inventory.

Repository/Core scope:

- approved reference inventory and isolated `dashboard/src/v4/`;
- strict typed canonical API client;
- Orchestrator First, Profit Center, and Personal Cabinet;
- deterministic seeded visual route explicitly labeled test-only;
- empty/loading/error/partial/stale/unavailable states;
- responsive, accessibility, reduced-motion, and visual regression tests;
- provider capability/maturity views without provider lock-in.

Deferred:

- live canonical staging data;
- runtime Auth/cookies/network behavior;
- real pilot Profit Center;
- E2 visual acceptance and final owner E4 acceptance.

E1 acceptance:

1. Unit, accessibility, bundle, build, and deterministic screenshot tests pass.
2. No direct Supabase, provider credential, control marker, or business
   localStorage appears in the bundle.
3. No seeded/demo value is presented as live.
4. Every action displays reason, cost/currency, risk, evidence, state, result,
   error, and rollback where applicable.
5. V3 rollback path remains intact and disabled flags stay disabled.

### C11 — Cutover and Handover

Repository/Core scope:

- complete legacy-to-canonical route/data/flag/rollback/parity matrix;
- reconciliation queries and dry-run reports;
- deployment, backup/restore, incident, adapter, project, market, cost, and
  operator runbooks;
- environment/secret name inventory without values;
- dependency-ordered flag plan with explicit stop conditions.

Deferred:

- migrations and flag changes in staging/production;
- real reconciliation, canary rollout, 72-hour observation, and handover;
- legacy disable/removal;
- final E4.

E1 acceptance:

1. Every legacy scenario has an owner and canonical replacement or explicit
   retained status.
2. No disable/removal command runs without E2/E3 evidence and owner approval.
3. Reconciliation queries are read-only by default and tested on fixtures.
4. Runbooks contain rollback and no secret values.

### Future R11 — SaaS Productization

Eligibility:

- the initial private-first UBT-OS launch is complete;
- both real pilots have been accepted;
- the owner has explicitly confirmed profitability;
- the owner separately authorizes R11 scope.

Repository/Core scope:

- user registration contracts;
- tenant/workspace provisioning;
- versioned plans and plan versions;
- entitlements and quotas;
- usage metering;
- subscription lifecycle including trial, grace, suspension and cancellation;
- provider-neutral billing/payment port;
- tenant isolation;
- owner/admin/member authorization;
- append-only audit;
- protection against bypassing plan limits;
- migration of the personal version to SaaS without rewriting Core.

R1 supplies only tenant-ready boundaries and extension points. Implementing
registration, provisioning, plans, subscriptions, billing or other SaaS
behavior in R1 is prohibited.

Deferred future Runtime scope:

- real payments and payment-provider adapters;
- billing credentials;
- legal documents and compliance;
- pricing and commercial approval;
- production SaaS infrastructure and acceptance.

R11 has separate future Core and Runtime acceptance defined when the owner
authorizes the milestone. It is future/post-private-launch and does not add,
replace, weaken or satisfy any of the initial RG-01 through RG-22 gates.

## 4. Runtime gates before launch

All of the following remain mandatory:

1. Isolated staging host and network approved.
2. Separate PostgreSQL/Auth, Redis/queue, and object storage configured.
3. Staging DNS, HTTPS, trusted origins, secure cookies, and public-port audit.
4. Secrets stored outside Git and frontend; rotation/revocation tested.
5. Migrations applied from verified baseline with backup and rollback guards.
6. C1 ten-scenario E2 suite completed.
7. Real Project Brain research source and nightly/digest E3 completed.
8. Real content providers and server-owned artifacts validated.
9. At least one real publication adapter produces a confirmed post ID.
10. Real tracking/capture/source and attribution E3 completed.
11. Confirmed costs, payouts, and exchange-rate behavior reconciled.
12. Real Telegram bot/webhook parity and report delivery completed.
13. External security checks green with no unresolved high/critical issue.
14. Encrypted off-host backup and isolated restore rehearsal completed.
15. Runtime observability, alert ownership, and incident routes operating.
16. Failure injection and rollback rehearsal completed in staging.
17. Server performance baseline measured and SLO approved.
18. Dashboard V4 accepted on real canonical data.
19. Tourism and Korea Auto pilots accepted with immutable evidence.
20. Cutover reconciliation and 72-hour observation completed.
21. Legacy retained until replacement evidence is sufficient.
22. Owner grants final E4 production acceptance.

All 22 gates above are mandatory before production readiness. Until every one
passes, production readiness is `NO-GO`; no phase-specific interpretation may
silently omit or downgrade a gate.

R11 is not part of the initial personal-launch gate set. Its future status
cannot remove, bypass or satisfy any of these 22 gates.

## 5. Avoiding core rework at server connection time

- Keep domain packages unaware of SDKs and HTTP response shapes.
- Keep real adapters in separate modules with explicit capability snapshots.
- Run one conformance suite against fake and real adapters.
- Use canonical durable IDs; store remote IDs as references.
- Normalize webhooks and polling into the same event stream.
- Validate migrations continuously against PostgreSQL 16.
- Keep runtime worker/scheduler/queue selection behind injected ports.
- Use outbox/idempotency boundaries before any external side effect.
- Store artifact ownership and checksums independently of provider URLs.
- Record cost and currency at the boundary, never infer them later.
- Fail closed when provider capability or evidence is missing.
- Keep fakes in test-only registries and dependency graphs.

## 6. Approval boundary

This roadmap is a planning artifact. R1 starts only after R0.1 and the
Autonomous Ralph Loop Protocol pass independent audit and R0.1 is merged into
`codex/repository-first-core`. After activation, R1–R9 advance under the
protocol without a new owner confirmation; every milestone still requires its
own Draft PR, full E1 evidence and independent audit. R11 and Runtime work
remain separately owner-authorized.

## 7. Branch and PR strategy

After the final governance audit and explicit owner acceptance,
`codex/c01-orchestrator-spine` and Draft PR #62 are frozen. They are not the
development branch for R1–R9.

The freeze bars product/milestone work. Only a separately owner-approved,
narrow Runtime-track preparation change, such as a preflight SHA-pin update,
may amend the frozen branch, and it requires its own review.

The repository flow is:

1. The owner authorized `codex/repository-first-core` from the final accepted
   governance freeze HEAD.
2. Each milestone R1–R9 and future R11 uses a separate feature branch and separate Draft PR
   whose base is the integration branch.
3. A milestone PR contains one milestone only.
4. Merge into the integration branch requires green E1 checks, all three
   independent audits and the Autonomous Ralph Loop PASS gate.
5. A milestone merge records repository integration only; it is not a deploy
   and does not satisfy E2, E3, E4, or production readiness.
6. Merge of the integration branch or PR #62 into `main` remains prohibited
   until applicable runtime gates pass and the owner authorizes the exact
   merge.
7. Before server connection, the combined release candidate undergoes ancestry
   verification, reconciliation, and final review.

The integration branch exists at the accepted governance freeze. R1 remains
blocked until the R0.1/protocol activation gate passes and R0.1 is integrated.

## 8. Release-candidate SHA policy

The accepted historical C1 implementation SHA remains
`8af6a8a3dec589b66f843bdecb2fada400e84dfc`. It is component evidence, not an
automatic final deployment target.

After Core integration, the owner designates one exact integration
release-candidate SHA. All runtime E2/E3/E4 execution uses that approved SHA.
Evidence records both the release-candidate SHA and all relevant component
implementation SHAs.

Ancestry and reconciliation must prove that the accepted C1 implementation is
included in the release candidate and that later Core integration has not
invalidated its behavior. A pinned preflight SHA may change only through a
separate owner-approved change before the Runtime track. If the release
candidate changes, all affected C1 scenarios are rerun against the new
integrated SHA before its evidence can be accepted.
