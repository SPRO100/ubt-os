# Phase C1 — staging plan

Status: **PLAN ONLY / NOT DEPLOYED**

Prepared: 2026-07-27
Paid resources, credentials, feature flags and deployment were not created,
connected or enabled while preparing this plan.

## Recommended staging topology

Use a separate, disposable staging environment. Do not point it at production
Postgres, Redis, Telegram bot, domain, cookies, or storage.

| Service | Recommended staging choice | Purpose |
|---|---|---|
| Application host | Hetzner CX33, 4 vCPU / 8 GB RAM / 80 GB disk | nginx, API/BFF, dashboard, orchestrator and reporting workers |
| Database/Auth/API | dedicated Supabase staging project | Postgres, Auth, PostgREST/RPC and RLS evidence |
| Queue/idempotency | dedicated Redis Cloud database | jobs, replay protection and idempotency |
| Telegram | dedicated staging bot and webhook path | real browser/Telegram parity evidence |
| TLS/DNS | staging-only hostname | secure cookie, CORS and webhook validation |
| Evidence | GitHub Actions artifacts plus sanitized staging export | E1/E2 run IDs, timestamps, screenshots and audit rows |

This topology is close enough to the actual application boundaries to produce
E2 evidence while keeping staging data and credentials isolated.

## Cost envelope

Prices must be rechecked before purchase. No purchase is authorized by this
document.

| Profile | Estimated monthly cost | Limitations |
|---|---:|---|
| Bounded E2, free managed tiers | about **€10.10/month including 19% VAT** for CX33; Supabase Free and Redis Free are $0 | Supabase Free pauses after one week of inactivity; Redis Free is limited to 30 MB |
| Stable shared staging | about **€10.10 + $30/month** before domain/traffic taxes | Supabase Pro starts at $25; Redis Essentials starts near $5 |
| Existing isolated host with adequate spare capacity | incremental compute may be **0** | acceptable only if networks, volumes, secrets and data are still isolated |

Official references checked on 2026-07-27:
[Hetzner June 2026 pricing](https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/),
[Supabase pricing](https://supabase.com/pricing),
[Redis pricing](https://redis.io/pricing/).

## Environment variable names

Values belong in the staging secret store, never in Git, CI output, screenshots
or this document.

### Server and security

```text
SUPABASE_URL
SUPABASE_PUBLISHABLE_KEY
SUPABASE_SERVICE_KEY
REDIS_URL
WEBHOOK_SECRET
WEBHOOK_MAX_CLOCK_SKEW_SECONDS
WEBHOOK_REPLAY_TTL_SECONDS
CORS_ALLOW_ORIGINS
SECURITY_STRICT_AUTH
SESSION_COOKIE_SECURE
DASHBOARD_ALLOWED_USER_IDS
IDEMPOTENCY_TTL_SECONDS
SUPABASE_AUTH_TIMEOUT_SECONDS
SUPABASE_DATA_TIMEOUT_SECONDS
SUPABASE_DATA_MAX_RESPONSE_BYTES
API_HOST
API_PORT
LOG_LEVEL
LOG_FORMAT
```

### C1 and dependent feature gates

```text
NEW_API_ENABLED
DASHBOARD_BFF_ENABLED
RLS_ENFORCED
SECURITY_AUDIT_V2
DOMAIN_V2
ORCHESTRATOR_V3
ORCHESTRATOR_POLL_SECONDS
PROJECT_BRAIN_V4
PROJECT_BRAIN_POLL_SECONDS
PROJECT_BRAIN_LEASE_SECONDS
TELEGRAM_V2
DASHBOARD_V3
REPORTING_POLL_SECONDS
REPORTING_LEASE_SECONDS
```

### Telegram staging surface

```text
TELEGRAM_BOT_TOKEN
TELEGRAM_WEBHOOK_SECRET
TELEGRAM_API_TIMEOUT_SECONDS
TELEGRAM_API_BASE_URL
```

### Dashboard build

```text
VITE_DASHBOARD_BFF_ENABLED
VITE_DASHBOARD_V3
VITE_API_BASE
```

No external LLM, publication, advertising or billing credential is required
for the C1 E2 suite.

## Deployment order

Every state-changing step below requires separate owner authorization.

1. Reserve a staging hostname and create isolated resource names/tags.
2. Create Supabase and Redis staging resources with hard spend caps where
   supported; record project IDs without recording secrets.
3. Create the staging Telegram bot, restrict its webhook to the staging host,
   and bind only test identities.
4. Put values into the host secret store; validate that logs redact them.
5. Take an empty baseline backup/export and record schema version.
6. Build the exact reviewed implementation SHA; do not rebuild from `main`.
7. Start nginx, API/BFF and dashboard with all C1 flags still disabled.
8. Apply migrations in order through `26_orchestrator_integration_spine.sql`;
   capture command, checksum, start/end time and row-count verification.
9. Run health, Auth, RLS and dependency checks with flags disabled.
10. Enable dependent gates in a controlled sequence, ending with
    `ORCHESTRATOR_V3`, `TELEGRAM_V2` and `DASHBOARD_V3`; record every change.
11. Execute the ten E2 scenarios below with unique test IDs.
12. Disable gates, export sanitized evidence, delete test data, and either stop
    or destroy the environment according to the owner decision.

## Ten C1 E2 scenarios

1. **Strategy comparison:** submit two materially different typed ideas in
   Strategy Lab; verify comparison, recommendation, caveats and no action row.
2. **Insufficient data:** submit one underspecified idea; verify honest missing
   data and no invented evidence or success.
3. **Typed dialogue action:** create `report.preview` from browser dialogue;
   verify closed-registry validation, policy version, `needs_approval` and no
   execution before approval.
4. **Complete project intake:** edit goal, KPI, market, GEO, language,
   monetization, source, offer, budget/currency, conversion, risk, autonomy,
   prohibited actions and report schedule; approve as owner and verify the
   atomic internal bootstrap.
5. **Role matrix:** owner approves `project.create`; admin approves a bounded
   low-risk action; admin is denied high-risk/L3; editor can propose but cannot
   approve; viewer cannot mutate.
6. **Lifecycle visibility:** drive one action through proposal, approval,
   queued, running and succeeded; verify every lifecycle field in the browser
   and its corresponding persisted row/audit event.
7. **Browser/Telegram parity:** send equivalent dialogue and typed proposal on
   both surfaces; verify the same canonical thread/action/policy/approval
   lifecycle and no Telegram success before durable state exists.
8. **Responder unavailable:** make the responder dependency unavailable;
   verify explicit uncertainty on both surfaces, no leaked exception/secret,
   no action and no false success.
9. **Replay and restart:** replay identical browser and Telegram requests,
   restart the worker with a queued action, and verify deterministic IDs,
   exactly-once durable records and continued processing.
10. **Retry, DLQ and emergency pause:** force transient then terminal handler
    failures; verify retry attempts, DLQ/error state, editor emergency pause,
    zero claims while paused, denied admin/editor resume, and owner-only resume.

Each scenario must capture timestamp, implementation SHA, actor role, surface,
request correlation ID, relevant sanitized rows, expected result and actual
result. Fixtures, mocks and manually inserted database strings do not count as
E2 evidence.

## Rollback

1. Stop new traffic and set `ORCHESTRATOR_V3=false`, `TELEGRAM_V2=false` and
   `DASHBOARD_V3=false`.
2. Pause orchestrator claims; wait for or explicitly reconcile leased jobs.
3. Preserve sanitized audit/action/job evidence and database backup metadata.
4. Roll back application containers to the previously recorded image digest.
5. Use the C1 compensation script only after its data guard passes. If it
   refuses, keep the schema and reconcile C1 rows instead of deleting history.
6. Re-run health and disabled-flag checks.
7. Revoke/delete staging-only Telegram webhook and credentials.

## Test-data deletion

Delete only rows tagged with the E2 run ID and only after evidence export.
Delete in dependency order through supported domain/RPC paths where available:
confirmations/interactions, approvals/executions/jobs/DLQ, actions/messages/
threads, Project Brain rows, campaign/offer/source/market, policy versions and
the test project. Verify zero matching rows in every scoped table, revoke test
users, rotate staging credentials, remove staging Redis keys by the E2 prefix,
and retain only sanitized evidence plus backup metadata.

E2 is **DEFERRED BY OWNER** until the owner separately authorizes real staging
resources, credentials, deployment and feature-flag activation. It remains
mandatory and unpassed; the deferral only unblocks repository-only Core work.
