# Phase C0 — Risk-Ranked Execution Plan

Baseline: `7aed97b1cf9c051a137eb11bf05708fc182816a0`.

This is a no-code plan. Phase C1 has not started. Every phase requires its own branch, delta check, tests, evidence manifest, draft PR, owner review and explicit acceptance before the next phase.

## 1. Dependency and risk order

```text
C0 reconciliation
→ C1 orchestration spine
→ C2 real research
→ C3 canonical content
→ C4 first publication adapter
→ C5 real attribution/capture/economics
→ C6 one Telegram/reporting plane
→ C7 security/operations gate
→ C8 tourism pilot
→ C9 Korea Auto pilot
→ C10 Dashboard V4
→ C11 controlled cutover/handover
```

Critical path: `C-GAP-001/002 → 004/005/006/007 → 009/010 → 011 → 013/016`.
No production flag should be enabled merely because an earlier repository PR merged.

## 2. Cross-phase migration protocol

Before any new migration:

1. obtain sanitized staging and production migration identifiers/checksums and schema fingerprints;
2. reconcile migrations 01–25 with each environment without applying anything;
3. define a single migration ledger and CI clean-install/upgrade path;
4. take a verified backup before schema change;
5. make forward migration transactional/idempotent where possible;
6. provide rollback SQL only when it preserves data; otherwise document flag-off + forward-fix;
7. test empty install, upgrade from production baseline, repeated apply, rollback guard and restart;
8. never call fixture rows deployment/canary evidence.

Migration numbers are intentionally not preassigned in C0: the next identifier must be chosen after environment reconciliation to avoid collision with unseen production history.

## 3. Phase C1 — Orchestrator Integration Spine

| Item | Plan |
|---|---|
| Gaps | C-GAP-001, C-GAP-002, C-GAP-003, C-GAP-012, C-GAP-014 |
| Exact scope | Canonical incoming-message loop; active Strategy/Project context; Project Brain retrieval; persisted assistant response; typed action proposal; policy/autonomy/risk/cost evaluation; approval; durable execution; audit/result message. Register only internal safe handlers: `project.propose`, approved `project.create`, `policy.propose`, approved `policy.activate`, `project_brain.bootstrap`, `task.create`, `report.preview`, `project.pause`, role-authorized `project.resume`. Atomic project+market+campaign+policy bootstrap. |
| Explicitly excluded | publication, paid media generation, external research, external spend, public SaaS |
| Expected files/components | orchestrator API/contracts/services/workers; domain transaction/RPC; dashboard Strategy action UI/client; tests; C1 docs/evidence |
| Migration | Reuse migration 18 tables when sufficient. Add only additive columns/indexes/constraints needed for message context, action idempotency or execution linkage after schema reconciliation; no destructive rewrite. |
| Tests | policy/autonomy matrix; workspace/project isolation; prompt injection; duplicate replay; restart after approval; pause; unknown handler; LLM unavailable/malformed/secret-shaped output; browser/Telegram contract; PostgreSQL/Redis integrated path |
| Access | integrated staging PostgreSQL/Redis/workers, sanitized logs; no external provider credentials |
| Acceptance | E2: real staging conversation creates one atomic test project, no duplicates, approvals enforced, restart/retry/DLQ honest, zero external side effects |
| Rollout | staging only; flags in dependency order for a single test workspace; bounded internal handler allowlist; observation before expansion |
| Rollback | turn `ORCHESTRATOR_V3` off, stop claiming new canonical jobs, drain/reconcile in-flight jobs, retain all messages/actions/audit; schema rollback only if guard proves no history |
| Owner decision | accept C0 first; approve C1 implementation and staging window |

## 4. Phase C2 — Real Project Brain and Nightly Learning

| Item | Plan |
|---|---|
| Gaps | C-GAP-004, C-GAP-008, C-GAP-012 |
| Exact scope | Closed research adapter contract; approved external search/research provider; allowlisted source classes; SSRF/prompt-injection/content validation; immutable raw-source metadata; dedupe/chunk/retrieval; niche passport; scheduled learning; confidence/citations; cross-project aggregation only through sanitized workspace policy |
| Migration | Add source provenance, retrieval metadata, adapter request ID, retention/expiry and cost linkage only if current migration 19 schema lacks them |
| Tests | adapter contract/errors/rate limits; malicious document/prompt injection; duplicate ingestion; cross-project leakage; schedule/restart; confidence/citation; cost caps and provider outage |
| Required owner decision/access | provider choice; nightly/monthly budget; allowed source classes; retention; staging credential in approved secret store |
| Acceptance | E3: real external source retrieved through approved provider, request ID/timestamp/cost captured, cited result influences a staging learning run without crossing project boundaries |
| Rollout | one test project, low request/cost caps, read-only research, then nightly schedule |
| Rollback | disable research adapter/schedule; preserve source/audit/cost history; internal snapshot handler remains fallback |

## 5. Phase C3 — Canonical Content Production

| Item | Plan |
|---|---|
| Gaps | C-GAP-005, C-GAP-008, C-GAP-012 |
| Exact scope | Register canonical content handler chain from approved action to blueprint/master/revision/variant/edition; wrap selected legacy LLM/media/TTS capabilities behind typed adapters; claims/evidence enforcement; storage object lifecycle; experiments; append-only cost and audit |
| Migration | Add artifact/storage/provider linkage or immutable generation-run metadata only where migration 20 is insufficient; preserve lineage |
| Tests | lineage/state machine; claim policy; adapter mappings; malformed output; provider timeout; partial media; storage outage; retry/dedupe; per-call cost/currency; legacy parity |
| Required owner decision/access | allowed LLM/media/TTS providers; quality-vs-cost priority; storage quota/retention; staging credentials |
| Acceptance | E2 full staging chain and E3 for any required real paid provider call, with actual artifact, remote request ID, cost and lineage |
| Rollout | text-only low-cost adapter first, then one media/TTS capability under hard caps; no automatic publishing |
| Rollback | disable new content handlers/provider adapter; drain jobs; retain artifacts/lineage/cost; route explicitly to legacy only under documented parity mode |

## 6. Phase C4 — First Real Publication Adapter

| Item | Plan |
|---|---|
| Gaps | C-GAP-006, C-GAP-008, C-GAP-012 |
| Exact scope | Choose one platform/provider; implement full publication contract, server credentials, health, validation, idempotency, rate limits, async polling, normalized errors, token refresh/revoke, audit/cost; register at runtime; perform one controlled canary |
| Migration | Add adapter capability/version, remote request/post IDs and status history only if migration 21 lacks them; never overwrite publication history |
| Tests | contract and fake adapter; duplicate publish; timeout/429; expired token; async failure; worker restart; cancel/retry; no false `published` state |
| Required owner decision/access | first platform/provider; canary account; publication cap; staging/approved canary credential |
| Acceptance | E3 real platform response and post ID/URL; E4 owner verifies post and rollback/delete/unpublish behavior where platform supports it |
| Rollout | one account, one non-sensitive canary, manual approval, cap=1, observation; no multi-platform rollout |
| Rollback | disable adapter and claiming; cancel pending jobs; reconcile remote state by post ID; retain canonical audit/cost; legacy publisher kept isolated |

## 7. Phase C5 — Real Attribution, Direct Leads and Economics

| Item | Plan |
|---|---|
| Gaps | C-GAP-007, C-GAP-008, C-GAP-012 |
| Exact scope | Real tracking domain; redirect/click; one signed form/bot/webhook capture adapter; source/offer mapping; dedupe/consent/PII minimization; attribution window; costs/revenue/currency/economics reconciliation |
| Migration | Extend migration 22 only for provider event IDs, consent/PII policy, reconciliation metadata or missing uniqueness constraints |
| Tests | DNS/TLS config checks; redirect security; signature/replay; duplicate lead/conversion; cross-project; attribution window; currency; provider timeout; reconciliation |
| Required owner decision/access | tracking domain/subdomain; first source/offer; form/bot/webhook path; attribution window; DNS access; source secret in approved store |
| Acceptance | E3 external click and controlled external test lead traverse real path with remote/timestamp evidence; test lead excluded from business metrics |
| Rollout | separate test domain/link/source, then one low-volume project; monitor unknown attribution and duplicates |
| Rollback | disable source adapter/redirect flag or DNS route; preserve immutable events; stop ingest; reconcile duplicates/partial events before resume |

## 8. Phase C6 — One Telegram Control Plane and Real Reports

| Item | Plan |
|---|---|
| Gaps | C-GAP-009, C-GAP-012 |
| Exact scope | One canonical bot identity/context; Today/projects/alerts/reports; safe approve/pause actions through orchestrator policy; scheduled and on-demand reports; delivery state/retry/dedupe; remove duplicate active send path without deleting rollback code |
| Migration | Extend migration 23 only for missing delivery IDs, retry/dedupe or identity binding metadata |
| Tests | webhook signature/replay; wrong user/workspace; duplicate update; Telegram outage/429; report schedule/timezone; delivery retry; browser/bot action parity |
| Required owner decision/access | bot secret placed server-side; owner Telegram binding; report schedule/timezone |
| Acceptance | E3 real Telegram message/update IDs and delivery; E4 owner verifies identity, report and action behavior |
| Rollout | owner-only bot binding, read-only reports first, then bounded actions; observe duplicates |
| Rollback | disable `TELEGRAM_V2`; invalidate webhook/rotate secret if needed; preserve delivery/audit; dashboard remains control plane |

## 9. Phase C7 — Pre-Production Security and Operations Gate

| Item | Plan |
|---|---|
| Gaps | C-GAP-001, C-GAP-010, C-GAP-012, C-GAP-014 |
| Exact scope | Complete EXT-01…EXT-08; independent public surface/TLS/rate/RLS probes; retained bundle scan; signed replay canary; audit/identity canary; encrypted off-host backup/restore; CI master gates; observability, failure injection, performance baseline |
| Migration | No feature migration by default. Any security constraint/index must follow full backup/upgrade/rollback protocol. Establish migration ledger if not completed earlier. |
| Tests/gates | clean install and upgrade; API/schema contracts; canonical E2E; auth/origin/RLS/cross-tenant; secret history/bundle; dependency+container scan; provider/DB/Redis/storage/Telegram failures; load baseline |
| Required access | production/staging read-only inspection, approved external scanner scope, DNS/TLS, backup target/restore environment, sanitized logs/metrics |
| Acceptance | E4 only when every required external check passes, restore rehearsal is real, high/critical findings closed, and owner signs evidence |
| Rollout | no production feature rollout during testing beyond explicitly approved canaries; use observation windows and abort thresholds |
| Rollback | revoke temporary test access; revert security/runtime flags only via documented emergency procedure; restore from verified backup if change caused damage |

## 10. Phase C8 — Real White Pilot: Tourism

| Item | Plan |
|---|---|
| Gaps | C-GAP-011 |
| Exact scope | Owner-approved white tourism policy; one real account/platform; canonical idea→content→publication→tracking→lead→economics→report/alert path; controlled technical lead then business observation |
| Migration | none expected; only additive pilot evidence metadata if schema 24 cannot reference real external IDs |
| Tests | preflight policy/caps; full staging rehearsal; production canary; attribution/cost reconciliation; pause/rollback drill |
| Required owner decision/access | tourism policy, account/platform, budget/calendar, observation window |
| Acceptance | E4 owner verifies real pilot and observation; fixture/manual DB rows remain excluded |
| Rollout | cap=1 publication/controlled lead, hard budget, owner approval at risky steps |
| Rollback | emergency pause, stop publication/spend/capture, reconcile remote post/leads/costs, preserve evidence |

## 11. Phase C9 — Real White Pilot: Korea Auto

| Item | Plan |
|---|---|
| Gaps | C-GAP-011 |
| Exact scope | Separate Korea Auto policy and language/GEO/claims; real form/bot/webhook application; canonical content→capture→attribution→report; verify cross-project isolation from Tourism |
| Migration | none expected; additive evidence fields only after reconciliation |
| Tests | localized claims/evidence; PII/consent; source signature/replay; duplicate application; cross-project leakage; costs/reports/pause |
| Required owner decision/access | policy, form/bot/webhook, budget/calendar, observation window |
| Acceptance | E4 controlled external application plus owner business observation; program gate requires both real pilots |
| Rollout | one controlled application, explicit test marker/exclusion, hard caps |
| Rollback | stop capture/publication, rotate source secret if necessary, reconcile PII/events/costs, retain audit under retention policy |

## 12. Phase C10 — Dashboard V4: Orchestrator First

| Item | Plan |
|---|---|
| Gaps | C-GAP-003, C-GAP-013 |
| Exact scope | Implement approved visual sources as real responsive app; orchestrator-first home, action lifecycle, profit center and account screens; typed server client; empty/loading/error/stale states; accessibility, reduced motion, deterministic visual tests. Do not change backend architecture or invent metrics. |
| Migration | none expected |
| Tests | component/state reducers; API contracts; responsive desktop/tablet/mobile; visual regression; accessibility; no browser credentials/source-of-truth; honest failure states |
| Required owner decision/access | approve archive image references, desktop width, mobile priority, whether Figma is required, visual baseline |
| Acceptance | E2 against integrated staging data and E4 owner visual/UX acceptance; generated screenshots alone do not prove a working dashboard |
| Rollout | preview deployment or isolated dashboard flag; user-by-user/owner-only exposure; compare V3 parity |
| Rollback | turn V4 compile/runtime route off and restore V3; no schema impact; keep V4 build artifacts isolated |

## 13. Phase C11 — Controlled Cutover and Handover

| Item | Plan |
|---|---|
| Gaps | C-GAP-001, C-GAP-016 |
| Exact scope | Reconcile canonical/legacy parity and data; verify all prior evidence; staged flag rollout; observe errors/cost/duplicates/latency; document operations, ownership and legacy read-only/disabled/removal plan; private production only |
| Migration | no destructive cleanup before accepted parity and backup; legacy removal requires a separate approved plan |
| Tests | production preflight; dual-path reconciliation; rollback rehearsal; alerts/reports; backup restore; smoke/E2E for canonical business chain |
| Required access | owner production environment, monitoring, backup, deployment control and written cutover window |
| Acceptance | E4: canonical private production path works, alerts/reports delivered, rollback verified, no high/critical unresolved issue, owner signs final acceptance |
| Rollout | flags one dependency layer at a time, bounded workspace/account cohorts, observation after each step, abort thresholds |
| Rollback | reverse flags in dependency order; stop new jobs; drain/reconcile; restore verified data if required; legacy remains disabled/read-only or active rollback contour per owner-approved plan |

## 14. Owner decisions and access calendar

| Before phase | Required decision/access | Safe default while absent |
|---|---|---|
| C1 | accept C0; integrated staging DB/Redis/workers | do not start C1 |
| C2 | research provider, budget, sources, retention | internal snapshots only |
| C3 | LLM/media/TTS, quality/cost, storage | no paid generation |
| C4 | platform/provider, canary account, cap | empty publication registry |
| C5 | domain, source/offer, capture path, window | tracking/source flags off |
| C6 | bot secret, owner binding, schedule | Telegram V2 off |
| C7 | external scan and production read-only scopes, restore target | production gate pending/No-Go |
| C8 | Tourism policy/account/budget/window | no pilot |
| C9 | Korea policy/capture/budget/window | no pilot |
| C10 | visuals/width/mobile/Figma/baseline | V4 absent; V3 retained |
| C11 | cutover window, monitoring, rollback authority | flags off; legacy retained |

## 15. Immediate stop condition

The only authorized next action after this C0 PR is owner review. C1 must not begin until the owner writes exactly:

> Подтверждаю Phase C0. Разрешаю начать Phase C1.
