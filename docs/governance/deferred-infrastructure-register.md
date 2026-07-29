# Deferred Infrastructure Register

Status: **ACTIVE REGISTER — ALL ITEMS UNEXECUTED**

This is the single source of truth for infrastructure/runtime work deferred by
the owner on 2026-07-29. No row grants authority to create a resource, request
credentials, deploy, enable a flag, spend funds, or contact a real provider.

Credential names below are categories or future secret names only. Values must
never be stored in this document, Git, chat, screenshots, or CI logs.

## Setup stages

| Order | Stage |
|---:|---|
| G0 | Owner approves provider, cost ceiling, scope, and deletion policy |
| G1 | Create isolated staging project/network/host |
| G2 | Create isolated database/Auth, queue, and storage |
| G3 | Configure DNS/HTTPS and secret store |
| G4 | Deploy reviewed SHA with every feature flag disabled |
| G5 | Apply migrations, health, RLS, backup, and restore checks |
| G6 | Connect one real adapter at a time and run E2/E3 canaries |
| G7 | Connect Telegram/reporting and complete external security/operations |
| G8 | Run both white pilots and Dashboard acceptance |
| G9 | Controlled production cutover, observation, and handover |

## Register

| ID | Phase/component | Reason deferred | External resource | Credentials/reference | Setup order | Verification criteria | Rollback | Dependent functions | Mandatory before launch |
|---|---|---|---|---|---:|---|---|---|---|
| DIR-001 | C1/C7 staging compute | No isolated runtime approved | Dedicated Linux VM/network/firewall | staging SSH key and pinned host key | G1 | sentinel, supported OS, capacity, Docker, closed ports | destroy VM/project after evidence export | all E2/E3, workers, deploy | Yes |
| DIR-002 | C1 database/Auth | Repository PostgreSQL is not integrated staging | Separate PostgreSQL 16/Auth project | database URL, server key, publishable key, test identities | G2 | migrations, Auth, RLS, isolation, backup baseline | empty-db compensation or destroy staging project | domain, Dashboard, all durable data | Yes |
| DIR-003 | C1 queue/idempotency | Real restart/lease behavior needs runtime | Separate Redis-compatible queue | queue URL/password or secret reference | G2 | TLS/private network, replay, lease, retry, restart, DLQ | disable clients, export evidence, delete staging keys/resource | jobs, locks, idempotency, schedulers | Yes |
| DIR-004 | C1/C5/C7 DNS and HTTPS | No hostname or perimeter approved | Staging subdomain, DNS, certificate, reverse proxy | DNS operator access, certificate automation account if required | G3 | trusted origin, secure cookie, TLS, redirect, public-port scan | remove DNS, revoke certificate, stop edge | browser Auth, tracking, Telegram webhook | Yes |
| DIR-005 | C1 deploy and migration | Deployment explicitly deferred | Artifact/image registry or secure transfer path | deploy identity and secret-store access | G4–G5 | exact SHA, dark flags, migration checksums, health/RLS | disable flags, previous artifact, guarded schema rollback | all runtime evidence | Yes |
| DIR-006 | C1 ten-scenario E2 suite | Owner deferred integrated staging | Items DIR-001–005 plus test workspace | owner/admin/editor/viewer staging identities | G5 | all ten C1 scenarios with sanitized evidence | dark flags, delete E2-tagged data | C1 runtime confidence, later cutover | Yes |
| DIR-007 | C1/C6 Telegram staging bot | HTTPS and isolated host do not exist | Separate bot and webhook | bot token, webhook secret, bound test IDs | G7 | parity, replay, outage, delivery dedupe, owner-only resume | delete webhook, revoke token, delete bindings | Telegram control plane, reports | Yes |
| DIR-008 | C2 research provider | Owner has not selected a provider | Search/research/official-source API or connector | provider API key/OAuth secret reference | G6 | real new niche, primary source, provenance, rate-limit/failure evidence | unregister adapter, revoke key, preserve knowledge history | Project Brain external research | Yes |
| DIR-009 | C2 embeddings/vector retrieval | Only needed if measured benefit exists | Embedding API or approved vector service | provider key and index reference | G6 | relevance benchmark, fallback, isolation, deletion | disable hybrid route, retain PostgreSQL FTS | hybrid retrieval | No; FTS fallback is launch-capable |
| DIR-010 | C2 nightly scheduler/worker | Cron and real queues are runtime concerns | Scheduler/worker process and queue | runtime service identity | G6 | one run/local date, time/cost cap, restart dedupe, digest | stop schedule/worker, keep immutable history | nightly learning and digest | Yes if nightly learning is launch scope |
| DIR-011 | C3 text/LLM generation | Real model calls spend money and need credentials | Any approved LLM/text provider | adapter-specific API key/model allowlist | G6 | contract, structured output, timeout, moderation, cost, fallback | unregister adapter, revoke key, deterministic/manual fallback | strategy/content generation | Yes for AI-generated content |
| DIR-012 | C3 video generation | Provider selection and benchmark deferred | One or more video generation services or self-hosted engine | adapter-specific key/endpoint/model allowlist | G6 | `VideoGenerationProvider` conformance plus quality/speed/cost canary | disable adapter, cancel jobs where supported, preserve artifacts/history | media generation | Yes if generated video is launch scope |
| DIR-013 | C3 image/TTS/caption providers | Real media calls/resources deferred | Image/TTS APIs or self-hosted services | adapter-specific key/endpoint/voice/model | G6 | capability, retry, moderation, format, cost, artifact validation | unregister/revoke, use approved fallback | visual, voice, captions | Conditional on enabled formats |
| DIR-014 | C3 server-owned media storage | Repository fake cannot prove durable files | S3-compatible/Supabase/object storage | bucket endpoint and server-only credential | G2/G6 | upload, checksum, retention, delete, expired provider URL recovery | stop writes, preserve manifest, lifecycle cleanup | all generated artifacts | Yes |
| DIR-015 | C4 publication adapter | Real post requires platform access | Selected social platform or aggregator | account OAuth/token secret reference | G6 | validate, async status, idempotency, post ID, cancel/metrics, pause | unregister, revoke token, disable publication flag | calendar, publications, pilots | Yes |
| DIR-016 | C4 publication account | No canary account approved | One staging/canary social account | account/profile IDs as secret/inventory references | G6 | one approved creative, daily cap, confirmed post, duplicate prevention | pause account, revoke connection, remove canary post if policy permits | first real publication E3 | Yes |
| DIR-017 | C5 tracking runtime | Redirect requires public HTTPS | Tracking subdomain and edge/API path | domain/edge secret references | G6 | external redirect latency, allowlist, bot marking, no PII URL | disable route/DNS, preserve events | clicks, attribution, pilots | Yes |
| DIR-018 | C5 capture adapters | Real lead path requires external surface | Form, bot, signed webhook, or source postback | signing secret/OAuth/source key | G6 | controlled lead, replay, mismatch, direct/unknown, privacy | disable/revoke adapter, retain append-only events | conversions, CPL, pilots | Yes |
| DIR-019 | C5 affiliate/source adapter | No single source may define core | Approved affiliate/source system | source API/postback/OAuth secret reference | G6 | generic contract, payout/reversal, source unavailable, reconciliation | unregister/revoke, CSV controlled fallback | offers, payouts, revenue | Conditional on launch source |
| DIR-020 | C5 exchange-rate snapshots | Rates must not be invented | Approved rate source | API key if required | G6 | timestamped snapshot, supported pairs, stale/missing behavior | disable conversion, return separated currencies | consolidated economics | Yes if cross-currency totals are shown |
| DIR-021 | C5 real provider costs/payouts | Repository estimates are not invoices | Provider invoices/usage APIs and source payouts | read-only billing/usage credentials | G6 | reconcile estimate/final/invoice/payout by currency | disable ingestion, superseding corrections only | profit, ROI/ROAS | Yes for real profit claims |
| DIR-022 | C6 report scheduling/delivery | Real cron and delivery are runtime | Reporting worker/scheduler and transport | service identity and transport secret | G7 | daily/weekly timing, dedupe, retry, no-data, mixed currency | stop schedule, retain reports, revoke transport | owner operations | Yes |
| DIR-023 | C7 external security | Repository scans cannot test perimeter | Deployed staging perimeter and independent reviewer | temporary reviewer access if required | G7 | TLS, ports, anonymous access, replay, exact bundle, sanitized evidence | disable public access and remediate | production security gate | Yes |
| DIR-024 | C7 backup/restore | Needs isolated external storage and empty restore DB | Encrypted off-host backup store and recovery DB | backup encryption passphrase/secret reference | G5/G7 | checksum, restore, rows, RLS, duration, RPO/RTO | delete recovery DB safely; retain approved encrypted backup | disaster recovery | Yes |
| DIR-025 | C7 observability/alerts | Real metrics require running services | Metrics/log/alert backend | ingestion and alert-delivery secret references | G7 | queue/worker/provider/tracking/cost/backup signals and owned alerts | disable exporter, revoke key, retain sanitized incident evidence | operations and incidents | Yes |
| DIR-026 | C7 load/performance/failure injection | Requires representative server and isolation | Staging load runner and runtime services | test-only runner identity | G7 | p50/p95/p99, throughput, resource baseline, injected failures, recovery | stop load, dark flags, restore baseline | SLO and capacity | Yes |
| DIR-027 | C8 Tourism pilot | Real account/content/lead window deferred | Approved project, platform account, source/offer, tracking and capture | pilot adapter credentials | G8 | real post, controlled inquiry, honest attribution/cost/reports, owner E4 | stop rules, pause, revoke adapters, retain evidence | first end-to-end canary | Yes |
| DIR-028 | C9 Korea Auto pilot | Independent real application path deferred | Separate project, account, form/bot/webhook and offer | pilot-specific adapter credentials | G8 | real post/application, isolation, replay, economics/reports, owner E4 | stop rules, pause, revoke adapters, retain evidence | second end-to-end canary | Yes |
| DIR-029 | C10 Dashboard V4 runtime acceptance | Repository visuals use deterministic data | Staging canonical API with pilot data and Auth | staging user sessions created outside Git | G8 | desktop/mobile visual and UX acceptance on real data | keep V4 flag off, return to V3 | operator UI | Yes |
| DIR-030 | C11 cutover | No runtime is approved and prerequisite evidence is pending | Private production environment | production secret references and operator access | G9 | dependency-ordered flags, reconciliation, rollback, no false success | disable flags in reverse order, restore prior artifacts, keep legacy | production operation | Yes |
| DIR-031 | C11 observation/handover | Requires completed cutover | 72-hour monitoring window and owner review | no new credential class beyond approved runtime | G9 | no leakage/duplicates/queue growth/critical events; runbooks accepted | rollback cutover and continue legacy | final E4 | Yes |

## Register rules

1. A row may move from deferred only by an explicit owner decision.
2. Before execution, add provider choice, price/cap, data retention, region,
   owner, target date, and deletion policy.
3. No deferred task may be closed by a mock, fixture, documentation statement,
   CI-only artifact, manually inserted database row, or manually written
   evidence line. Closure requires the row's real verification criterion.
4. Real adapter evidence must name contract version and implementation SHA.
5. If setup discovers a new external dependency, add a row before using it.
6. Completed runtime evidence is appended; historical deferred decisions are
   not deleted.
7. Production remains `NO-GO` while any mandatory row is incomplete.
