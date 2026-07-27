# Phase C0 — Route, Feature Flag and Migration Inventory

Baseline: `7aed97b1cf9c051a137eb11bf05708fc182816a0`.

## 1. Classification rules

- **Public**: no user/service credential. Public does not mean enabled; the tracking redirect is still feature-gated.
- **Dashboard session**: Supabase-backed user session plus workspace authorization; mutations additionally require trusted Origin.
- **Service/HMAC**: bearer or replay-safe HMAC, with source/adapter allowlists where applicable.
- **Legacy**: compatibility/rollback route implemented outside the canonical typed service path.
- **Deprecated**: explicit deprecation metadata/header. No such route was found; legacy is therefore not mislabeled as formally deprecated.

The app wiring is centralized in `ubt_os/api/app.py:229-377`. Canonical dependencies implement flag gates, dashboard session, trusted Origin and service authentication in `ubt_os/api/dependencies.py:64-218`.

## 2. Public and edge routes

| Method | Route | Class | Gate/notes |
|---|---|---|---|
| GET | `/api/v1/health/live` | Public | Liveness only (`ubt_os/api/routers/health.py:13`) |
| GET | `/r/{slug}` | Public edge | `ATTRIBUTION_V7` chain; redirect/click path, intentionally omitted from OpenAPI (`ubt_os/api/routers/attribution.py:256`) |
| POST | `/api/v1/telegram/webhook` | Service secret | `TELEGRAM_V2` chain + Telegram webhook secret; internet reachable but not anonymous |

OpenAPI itself is not anonymously exposed by the protected router; `/api/v1/openapi.json`, readiness, system info and compatibility chat inherit `NEW_API_ENABLED` plus authenticated bearer/HMAC dependencies (`ubt_os/api/app.py:359-377`).

## 3. Authentication and dashboard BFF

| Routes | Methods | Auth | Gate |
|---|---|---|---|
| `/api/v1/auth/login` | POST | credentials→session | BFF |
| `/api/v1/auth/session` | GET | dashboard session | BFF |
| `/api/v1/auth/refresh` | POST | refresh/session | BFF |
| `/api/v1/auth/session` | DELETE | dashboard session | BFF + trusted Origin |
| `/api/v1/dashboard/{health,environment,n8n/workflows}` | GET | dashboard session/allowed user | BFF |
| `/api/v1/dashboard/actions/{action}` | POST | dashboard session | BFF + trusted Origin |
| `/api/v1/dashboard/n8n/workflows/{workflow_id}/{operation}` | POST | dashboard session | BFF + trusted Origin |
| `/api/v1/dashboard/data/{counts,rows,sums}` | GET | dashboard session | BFF |
| `/api/v1/dashboard/data/accounts/import` | POST | dashboard session | BFF + trusted Origin |
| `/api/v1/dashboard/data/accounts/assignment` | PATCH | dashboard session | BFF + trusted Origin |
| `/api/v1/dashboard/data/accounts/{account_id}` | DELETE | dashboard session | BFF + trusted Origin |
| `/api/v1/dashboard/data/projects` | POST | dashboard session | BFF + trusted Origin |
| `/api/v1/dashboard/data/projects/{project_id}` | PATCH, DELETE | dashboard session | BFF + trusted Origin |

Implementation references: `ubt_os/api/routers/dashboard.py:39-138`,
`ubt_os/api/routers/dashboard_data.py:386-441`,
`ubt_os/api/routers/dashboard_mutations.py:117-321`.

## 4. Canonical domain/control routes

All routes in this section use dashboard session and workspace/project membership. Mutations require trusted Origin and idempotency where defined.

### 4.1 Domain V2

| Method | Route family |
|---|---|
| GET, POST | `/api/v1/workspaces` |
| GET | `/api/v1/workspaces/{workspace_id}` |
| POST | `/api/v1/workspaces/{workspace_id}/projects` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/markets` |
| POST | `/api/v1/workspaces/{workspace_id}/{sources,offers,campaigns}` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/policy/versions` |
| GET, POST | `/api/v1/workspaces/{workspace_id}/tasks` |
| POST | `/api/v1/workspaces/{workspace_id}/tasks/{task_id}/{approve,reject,cancel}` |
| DELETE | `/api/v1/workspaces/{workspace_id}/tasks/{task_id}` |
| GET | `/api/v1/workspaces/{workspace_id}/jobs` |

Evidence: `ubt_os/api/routers/domain.py:158-864`. Gate chain:
`NEW_API_ENABLED → DASHBOARD_BFF_ENABLED → DOMAIN_V2`.

### 4.2 Orchestrator V3

| Method | Route |
|---|---|
| POST | `/api/v1/workspaces/{workspace_id}/orchestrator/threads` |
| POST | `/api/v1/workspaces/{workspace_id}/orchestrator/threads/{thread_id}/messages` |
| POST | `/api/v1/workspaces/{workspace_id}/orchestrator/actions` |
| POST | `/api/v1/workspaces/{workspace_id}/orchestrator/actions/{action_id}/approve` |
| POST | `/api/v1/workspaces/{workspace_id}/orchestrator/actions/{action_id}/reject` |
| GET | `/api/v1/workspaces/{workspace_id}/orchestrator/pause` |
| POST | `/api/v1/workspaces/{workspace_id}/orchestrator/pause` |

Evidence: `ubt_os/api/routers/orchestrator_control.py:102-336`. Gate adds `ORCHESTRATOR_V3`.

### 4.3 Project Brain V4

| Method | Route family |
|---|---|
| POST | `/api/v1/workspaces/{workspace_id}/knowledge` |
| POST | `/api/v1/workspaces/{workspace_id}/knowledge/{candidate_id}/verify` |
| GET | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/knowledge/search` |
| POST, GET | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/knowledge/passport` |
| PUT, GET | `/api/v1/workspaces/{workspace_id}/knowledge/learning-settings` |
| POST | `/api/v1/workspaces/{workspace_id}/knowledge/learning-runs` |
| GET | `/api/v1/workspaces/{workspace_id}/knowledge/learning-runs/{run_id}` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/knowledge/experiments` |

Evidence: `ubt_os/api/routers/project_brain.py:105-412`. Gate adds `PROJECT_BRAIN_V4`.

### 4.4 Content V3

| Method | Route family |
|---|---|
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/brand-profiles` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/persona-profiles` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/claims` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/claims/{claim_id}/evidence` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/blueprints` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/masters` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/masters/{master_id}/revisions` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/revisions/{revision_id}/platform-variants` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/platform-variants/{variant_id}/account-editions` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/experiments` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/experiments/{experiment_id}/variants` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/experiments/{experiment_id}/result` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/cost-events` |
| GET | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/content/masters/{master_id}/lineage` |

Evidence: `ubt_os/api/routers/content_v3.py:126-741`. Gate adds `CONTENT_V3`.

### 4.5 Publication V6

| Method | Route family |
|---|---|
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/publication/connections` |
| PATCH | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/publication/connections/{connection_id}` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/publication/connections/{connection_id}/accounts` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/publication/accounts/{account_id}/health` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/publication/accounts/{account_id}/calendar` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/publications` |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/publications/{publication_id}/{approve,retry,cancel}` |
| GET | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/publications/{publication_id}` |

Evidence: `ubt_os/api/routers/publication.py:132-594`. Gate adds `PUBLICATION_V6`.

### 4.6 Attribution V7

| Method | Route family | Auth class |
|---|---|---|
| POST | `/api/v1/workspaces/{workspace_id}/tracking-domains` | dashboard session |
| PATCH | `/api/v1/workspaces/{workspace_id}/tracking-domains/{domain_id}` | dashboard session |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/tracking-links` | dashboard session |
| PATCH | `/api/v1/workspaces/{workspace_id}/tracking-links/{link_id}` | dashboard session |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/conversion-definitions` | dashboard session |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/conversions` | dashboard session/manual |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/postbacks/conversions` | service/HMAC + source allowlist |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/leads` | dashboard session/manual |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/postbacks/leads` | service/HMAC + source allowlist |
| POST, PATCH | `/api/v1/workspaces/{workspace_id}/providers[/{provider_id}]` | dashboard session |
| POST | `/api/v1/workspaces/{workspace_id}/providers/{provider_id}/benchmarks` | dashboard session |
| POST | `/api/v1/workspaces/{workspace_id}/{exchange-rates,provider-routing/preview}` | dashboard session |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/costs` | dashboard session |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/reports/snapshots` | dashboard session |
| GET | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/reports/economics` | dashboard session |

Evidence: `ubt_os/api/routers/attribution.py:355-1173`. Gate adds `ATTRIBUTION_V7`.

### 4.7 Telegram V2 and Dashboard V3 API

| Method | Route family |
|---|---|
| GET | `/api/v1/workspaces/{workspace_id}/today` |
| GET | `/api/v1/workspaces/{workspace_id}/projects` |
| GET | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/overview` |
| GET | `/api/v1/workspaces/{workspace_id}/alerts` |
| POST | `/api/v1/workspaces/{workspace_id}/alerts/{alert_id}/{acknowledge,resolve}` |
| GET | `/api/v1/workspaces/{workspace_id}/reports` |
| GET | `/api/v1/workspaces/{workspace_id}/reports/{report_id}` |
| POST | `/api/v1/workspaces/{workspace_id}/reports` |

Evidence: `ubt_os/api/routers/phase8.py:186-426`. Telegram endpoints add
`TELEGRAM_V2`; dashboard view paths additionally depend on `DASHBOARD_V3`.

### 4.8 White Pilots V9

| Method | Route family | Auth |
|---|---|---|
| PUT | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/white-pilot/profile` | dashboard session |
| GET | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/white-pilot` | dashboard session |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/white-pilot/leads` | service/HMAC |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/white-pilot/leads/manual` | dashboard session |
| POST | `/api/v1/workspaces/{workspace_id}/backup-restore-rehearsals` | dashboard session |
| POST | `/api/v1/workspaces/{workspace_id}/projects/{project_id}/white-pilot/canary-runs` | dashboard session |
| GET | `/api/v1/workspaces/{workspace_id}/white-pilots/program-gate` | dashboard session |

Evidence: `ubt_os/api/routers/white_pilots.py:161-416`. Gate requires both
`TELEGRAM_V2` and `DASHBOARD_V3`, then `WHITE_PILOTS_V9`
(`ubt_os/api/dependencies.py:152-158`).

### 4.9 Expansion V10

| Method | Route family |
|---|---|
| GET | `/api/v1/workspaces/{workspace_id}/expansion` |
| PUT | `/api/v1/workspaces/{workspace_id}/staff/{target_auth_user_id}` |
| PUT | `/api/v1/workspaces/{workspace_id}/platforms/{platform_key}` |
| PUT | `/api/v1/workspaces/{workspace_id}/domain-groups/{group_key}` |
| PUT | `/api/v1/workspaces/{workspace_id}/risk-profiles/{profile_key}` |
| POST | `/api/v1/workspaces/{workspace_id}/usage-events` |
| POST | `/api/v1/workspaces/{workspace_id}/saas-hardening-assessments` |

The usage-event endpoint is service/HMAC; management routes require dashboard manager/owner rules. Evidence: `ubt_os/api/routers/expansion.py:130-418`.
Gate requires White Pilots, then `EXPANSION_V10`
(`ubt_os/api/dependencies.py:163-168`).

## 5. Protected compatibility routes

| Method | Route | Status |
|---|---|---|
| GET | `/api/v1/health/ready` | protected canonical readiness |
| GET | `/api/v1/system/info` | protected canonical system metadata |
| POST | `/api/v1/orchestrator/chat` | **legacy compatibility proxy**, authenticated; not canonical thread/action execution |
| GET | `/api/v1/openapi.json` | protected schema |

The same `/orchestrator/chat` concept also exists in the legacy service. It is retained for rollback compatibility and is not marked deprecated in code.

## 6. Legacy service inventory

The legacy FastAPI application in `ubt_os/main.py` is a separate rollback contour. Its only anonymous route is `GET /health/live`; all other routes require legacy bearer/HMAC under strict-auth defaults.

| Group | Routes |
|---|---|
| Pipeline/run | `POST /run/nutra`, `/run/ubt`, `/run/pipeline`, `/run/account-check`, `/run/obsidian-sync`, `/run/daily-report` |
| Risk/knowledge | `POST /risk/run`, `/risk/pause-accounts`, `/knowledge/synthesize`, `/knowledge/kb`, `/obsidian/write`, `/obsidian/append` |
| Orchestration/agents | `POST /orchestrator/chat`, `/agents/run` |
| Publication/media | `POST /publish/direct`, `/publish/bulk`, `/caption`, `/tts`, `/video/stock`, `/video/uniqualize`, `/video/cleanup-expired`, `/video/delete` |
| Operations | `POST /analytics/sync`, `/accounts/parse-file`, `/accounts/delete-cascade`, `/health/check-all`, `/system/emergency-pause` |
| Read health/metrics | `GET /health/live` public; protected `GET /health/check-all`, `/metrics`, `/health/env` |

No explicit `deprecated=True`, `Deprecation` header or sunset metadata was found. Route parity and retirement therefore belong to C11, not C0.

## 7. Feature flags

### 7.1 Server flags

| Flag | Code default | Template | Production example | Actual staging | Actual production | Dependency / rollback |
|---|---:|---:|---:|---|---|---|
| `SECURITY_STRICT_AUTH` | true | true | true | BLOCKED | BLOCKED | rollback only emergency legacy dev; unsafe for production |
| `NEW_API_ENABLED` | false | false | true | BLOCKED | BLOCKED | root gate; false disables new API |
| `DASHBOARD_BFF_ENABLED` | false | false | true | BLOCKED | BLOCKED | requires NEW API; false returns to legacy dashboard path |
| `RLS_ENFORCED` | false | false | true | BLOCKED | BLOCKED | schema/policy state must also match |
| `ENCRYPTED_TOKENS_V2` | false | false | false | BLOCKED | BLOCKED | requires credential migration/rollback procedure |
| `TLS_HSTS_ENABLED` | false | false | false | BLOCKED | BLOCKED | only after TLS external validation |
| `WEBHOOK_SIGNATURE_V2` | false | false | false | BLOCKED | BLOCKED | false restores prior signature behavior |
| `SECURITY_AUDIT_V2` | false | false | false | BLOCKED | BLOCKED | requires migration 15 |
| `DOMAIN_V2` | false | false | false | BLOCKED | BLOCKED | NEW API + BFF |
| `ORCHESTRATOR_V3` | false | false | false | BLOCKED | BLOCKED | Domain V2 |
| `PROJECT_BRAIN_V4` | false | false | false | BLOCKED | BLOCKED | Orchestrator V3 |
| `CONTENT_V3` | false | false | false | BLOCKED | BLOCKED | Project Brain V4 |
| `PUBLICATION_V6` | false | false | false | BLOCKED | BLOCKED | Content V3; currently empty registry |
| `ATTRIBUTION_V7` | false | false | false | BLOCKED | BLOCKED | Publication V6 |
| `TELEGRAM_V2` | false | false | false | BLOCKED | BLOCKED | Attribution V7 |
| `DASHBOARD_V3` | false | false | false | BLOCKED | BLOCKED | Attribution V7 |
| `WHITE_PILOTS_V9` | false | false | false | BLOCKED | BLOCKED | Telegram V2 + Dashboard V3 |
| `EXPANSION_V10` | false | false | false | BLOCKED | BLOCKED | White Pilots V9 |

Defaults are parsed in `ubt_os/core/feature_flags.py:59-85`; dependency enforcement is in
`ubt_os/api/dependencies.py:64-168`. Turning a leaf flag off is the primary runtime rollback, but it does not undo schema or reconcile dual writes.

### 7.2 Dashboard compile flags

| Flag | `.env.example` | `.env.bff` | Actual production |
|---|---:|---:|---|
| `VITE_DASHBOARD_BFF_ENABLED` | false | true | BLOCKED |
| `VITE_DASHBOARD_V3` | false | false | BLOCKED |
| `VITE_EXPANSION_V10` | false | false | BLOCKED |

`dashboard/src/main.jsx` chooses Canonical V3 only when `VITE_DASHBOARD_V3=true`. A server flag cannot by itself switch a previously built browser bundle.

## 8. Migration inventory

| Migration | Purpose | Committed | Rollback SQL/script | Applied staging | Applied production | Guard/notes |
|---|---|---:|---:|---|---|---|
| 01–12 | legacy schemas/patches/seeds | yes | mixed/legacy | BLOCKED | BLOCKED | no unified ledger |
| 13 | RLS enablement | yes | yes | BLOCKED | BLOCKED | rollback restores legacy grants; security-sensitive |
| 14 | encrypted integration credentials | yes | yes | BLOCKED | BLOCKED | credential rotation/reconciliation required |
| 15 | security audit + Telegram identity | yes | yes | BLOCKED | BLOCKED | append-only evidence must be preserved |
| 16 | domain foundation | yes | yes | BLOCKED | BLOCKED | non-empty domain data constrains rollback |
| 17 | server tasks + durable jobs | yes | yes | BLOCKED | BLOCKED | queued/in-flight jobs require drain/reconcile |
| 18 | orchestrator control plane | yes | yes | BLOCKED | BLOCKED | history guard; flag-off preferred with data |
| 19 | Project Brain | yes | yes | BLOCKED | BLOCKED | knowledge/history guard |
| 20 | Content V3 | yes | yes | BLOCKED | BLOCKED | lineage/history guard |
| 21 | publication fleet | yes | yes | BLOCKED | BLOCKED | publication history must not be dropped |
| 22 | attribution/economics | yes | yes | BLOCKED | BLOCKED | clicks/leads/conversions/costs immutable evidence |
| 23 | Telegram/dashboard/reporting | yes | yes | BLOCKED | BLOCKED | report/alert history guard |
| 24 | white pilot canaries | yes | yes | BLOCKED | BLOCKED | DB rows are not E3; preserve evidence |
| 25 | expansion/SaaS hardening | yes | yes | BLOCKED | BLOCKED | staff/quota/audit history guard |

All forward and rollback SQL files 13–25 are transactional. Presence in Git is E1 only. Required next evidence is a sanitized read-only query returning migration identifiers/checksums and schema fingerprints from staging and production; no migration may be applied merely to discover state.
