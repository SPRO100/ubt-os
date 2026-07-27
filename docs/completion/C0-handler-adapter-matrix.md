# Phase C0 — Handler and Adapter Matrix

Baseline: `7aed97b1cf9c051a137eb11bf05708fc182816a0`.

## 1. Runtime handlers

| Area | Registered at runtime | Side effect | Test-only | Missing/assessment |
|---|---|---|---|---|
| Orchestrator | `runbook.checklist → execute_checklist` | Returns a bounded checklist result; durable job state is recorded by worker infrastructure | tests add bounded fake handlers | No project/content/research/publication/cost/report handler in the production registry (`ubt_os/workers/orchestrator_main.py:20-46`) |
| Project Brain | `offer`, `source`, `project_state → inspect_internal_snapshot` | Reads persisted internal snapshot and writes normalized learning result/digest | failure/retry handlers in tests | No approved HTTP/search/research provider. Unknown type fails closed (`ubt_os/workers/project_brain.py:253-257`) |
| Publication | empty `PublicationAdapterRegistry()` | A queued canonical publication cannot reach a platform and fails closed | Canary/fake adapter is registered in tests | At least one production adapter with normalized remote status/post ID is missing (`ubt_os/workers/publication_main.py:45`) |
| Reports | report job handler/service is wired | Reads canonical DB aggregates and persists generated/failed report | repository fixtures | Internal E1 path exists; external Telegram delivery and owner schedule are unproven |
| Alerts | alert state transitions and worker paths exist | Persists acknowledge/resolve/delivery state | mock Telegram paths | Real external delivery E3 is missing |
| Expansion | usage/assessment database services | Writes usage/audit/assessment rows | service/test data | Not a billing/payment handler; production state unknown |

The canonical handler boundary is closed and fail-safe, but its production registry is deliberately incomplete. A defined protocol or a green unit test is not counted as a registered runtime handler.

## 2. Adapter matrix

| Adapter class | Canonical contract | Canonical runtime registration | Legacy/concrete implementation | Evidence level | Status |
|---|---|---|---|---|---|
| Publication | `PublicationAdapterRegistry` with normalized adapter result/error | **empty** | Publer publisher and native social publishers for several platforms | E1 code only | **MISSING canonical / NOT LINKED** |
| Source/affiliate | source keys and normalized lead/conversion contracts; attribution adapter protocol exists | no provider registry populated | legacy Keitaro/analytics and provider-specific utilities | E1 code only | **NOT LINKED; E3 BLOCKED** |
| Form/bot/webhook capture | signed generic lead/conversion endpoints, replay/dedupe controls | endpoint/service path exists; no named external form/bot adapter deployed in evidence | Telegram webhook/client; manual dashboard capture | E1; no external request ID | **CANONICAL GENERIC, external adapter unproven** |
| LLM | no canonical Content V3 generation registry | none | legacy agent/model calls | E1 code only | **MISSING canonical** |
| Media/image/video | no canonical Content V3 media registry | none | Higgsfield, stock/fal and video pipeline utilities | E1 code only | **LEGACY, NOT LINKED** |
| TTS/caption | no canonical Content V3 registry | none | legacy TTS/caption agents/routes | E1 code only | **LEGACY, NOT LINKED** |
| Storage | canonical content entities hold metadata/lineage, but no content artifact storage adapter is wired | none for Content V3 | server-side Supabase storage in legacy media pipeline | E1 code only | **LEGACY, NOT LINKED** |
| Telegram | API client/worker and secret-bound webhook path | conditionally constructed when server env is configured | direct legacy Telegram notifications also exist | E1 code; E3 absent | **IMPLEMENTED E1, external delivery BLOCKED** |
| Research/search | worker handler contract | only internal snapshot handlers | legacy scraper/research skills and utilities are not canonical runtime adapters | E1 code only | **MISSING external adapter** |
| Cost | canonical content/attribution cost event schemas and manual API | no universal provider-call wrapper | provider-specific legacy calls may record ad hoc metrics | E1 schema/API | **PARTIAL, NOT END-TO-END** |

## 3. Side-effect boundaries

| Side effect | Canonical owner today | Risk |
|---|---|---|
| Project/domain creation | Domain V2 service/API | Strategy chat does not call it through an approved orchestrator action |
| Durable execution | task/job tables and workers | only checklist handler is registered for orchestrator |
| Knowledge learning | Project Brain worker/service | reads internal snapshots only; UI may overstate “learning” if not qualified |
| Content generation | none end-to-end | canonical records can be manually created without generated artifacts |
| Platform publication | publication job state machine | empty adapter registry prevents real platform side effect; legacy bypass exists separately |
| Lead/conversion ingest | attribution service/SQL RPC | generic signed path exists, but real source identity/E3 is unproven |
| Tracking redirect | Attribution V7 redirect | DNS/TLS/domain ownership and live click path unproven |
| Provider spend/cost | content/attribution cost tables | not every provider call is guaranteed to emit one idempotent event |
| Report generation | Phase 8 report worker | external delivery not proven |
| Telegram notification | Telegram client/worker | token/binding/delivery ID unavailable in C0 |

## 4. Canonical vs legacy reconciliation

| Scenario | Canonical | Legacy | Reconciliation risk |
|---|---|---|---|
| Chat/orchestration | record-oriented thread/action APIs; checklist execution only | functional compatibility chat/agent routes | two entry points, no parity contract |
| Content | normalized entities, lineage and cost records | actual agent/media pipeline | generated asset can exist without canonical lineage/cost |
| Publication | durable state machine, empty registry | Publer/native direct publishing | double publish or false canonical status if bridged incorrectly |
| Storage | metadata only in Content V3 | legacy Supabase object storage | orphaned artifacts and retention mismatch |
| Attribution | canonical redirect/lead/conversion/economics | legacy analytics sync | duplicate/missing conversion and cost |
| Telegram | canonical identity/audit/report path | direct legacy sends | duplicate alerts and inconsistent delivery audit |

No legacy adapter should be silently called from the new control plane. C1–C6 must introduce explicit contracts, idempotency and reconciliation before any dual-run.

## 5. Minimum acceptance for a production adapter

Before an adapter may be described as production-capable it needs:

1. explicit capabilities and maturity;
2. server-side authentication and rotation/revoke path;
3. payload validation and workspace/project boundary;
4. idempotency/dedupe;
5. rate limit/retry/backoff and async status;
6. normalized error taxonomy;
7. health/metrics/audit;
8. append-only cost event for paid calls;
9. contract/failure tests;
10. E3 artifact with real remote response/request ID and timestamp.

No current canonical publication or external research adapter satisfies all ten items. Fixtures and mock adapters remain E1 automated evidence.
