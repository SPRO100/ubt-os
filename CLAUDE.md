# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Governing repository-first mode

The owner moved UBT OS to repository-first development on 2026-07-29.
Before planning or implementing another Completion Phase, read:

- `docs/governance/repository-first-governing-spec.md`;
- `docs/governance/repository-first-roadmap.md`;
- `docs/governance/deferred-infrastructure-register.md`;
- `docs/architecture/video-generation-provider-contract.md` for video work.

Repository/Core E1 work may continue while E2/E3 runtime evidence remains
deferred, but no repository test can close E2/E3/E4. Production is `NO-GO`.
Do not create resources, use credentials, deploy, enable flags, or call real
providers without a separate owner approval.

Core architecture is provider-neutral. Existing Higgsfield, Anthropic,
Supabase, Redis, Publer, Keitaro, Telegram, and platform-specific modules are
legacy/concrete adapters, not canonical domain boundaries. New core contracts,
entities, states, queue names, and business rules must not be tied to any one
provider. Deterministic fakes are test-only and must never report real external
success.

## What This Is

UBT OS is a multi-agent AI system for controlled content and affiliate
operations. The current legacy runtime includes **13 numbered agents
(A13–A36)**, n8n, provider-specific model/media integrations, and a historical
single-host deployment. Those are compatibility implementations, not mandated
providers or the target Core architecture. New work uses provider-neutral
ports and separate adapters.

**Language:** Russian is used throughout — code comments, log messages, the
Obsidian vault, and n8n workflows. Keep that convention.

---

## Common Commands

```bash
# Install dev dependencies
pip install -r deploy/requirements-dev.txt

# Run all tests
pytest tests/ -v --tb=short

# Run a single test file
pytest tests/test_compliance_regex.py -v

# Lint (config in pyproject.toml)
ruff check ubt_os/

# Type check (config in pyproject.toml)
mypy ubt_os/ --ignore-missing-imports

# Security scan (excludes obsidian_cron.py intentionally)
bandit -r ubt_os/ -ll -x ubt_os/utils/obsidian_cron.py
pip-audit -r deploy/requirements.txt --progress-spinner off
hadolint --config .hadolint.yaml deploy/Dockerfile

# Dashboard production dependency advisories
cd dashboard && npm audit --omit=dev --audit-level=high

# Start the agent server
python -m ubt_os.main

# Dashboard (React 18 + Vite)
cd dashboard && npm install && npm run dev

# Full stack
docker compose up -d
```

CI (`.github/workflows/ci.yml`) runs on every push: **ruff → mypy → pytest →
bandit + pip-audit + hadolint → dashboard npm audit/lint/test/build/bundle
guard**. All must stay green. Dependabot checks Python, npm, and GitHub Actions weekly.
The Phase 1 repository gate is machine-validated from
`docs/security/phase1-security-gate.json`; its production gate remains pending
until the external probes in
`docs/security/phase1-external-security-checklist.md` are executed against the
deployed host.

---

## Architecture

### Request Flow

n8n cron triggers → POST webhook → `ubt_os/main.py` (ThreadingHTTPServer on
port 8080) → pipeline handlers → agents/pipelines → Supabase + Redis.

Every pipeline handler wraps its work in `pipeline_lock()` (Redis SET NX EX) to
prevent duplicate execution when n8n fires again before the previous run
finishes.

Phase 1 adds a strangler path alongside that flow: nginx routes `/api/v1/*` to
`ubt_os/api/` (FastAPI on internal port 8081). Typed endpoints execute in a
service or delegate to a fixed legacy upstream; all unversioned paths still go
directly to `main.py`. `NEW_API_ENABLED=false` hides protected v1 routes
without changing legacy traffic.

### Pipeline profiles (`output` param) — don't run agents you don't need

`run_video_pipeline(..., output=...)` picks the chain dynamically. **Mandatory
always:** A21 content_creator → A19 humanizer → A25 compliance_gate.
**Optional by profile:**

| `output` | Adds | Legacy video adapter/queue |
|----------|------|------------------|
| `text` / `native` / `script` | — | **skipped** (no Redis video queue touched) |
| `video` (default) | UGC 9:16 | enqueued |
| `carousel` | carousel | enqueued |
| `full` | video (multi-platform) | enqueued |

A white/text campaign must NOT be forced through a paid video/TTS provider. `/run/nutra`
and `/run/ubt` read `output` from the request body (default `video` for
backward compat with n8n crons). The orchestrator system prompt (and KB entry
`master_prompt.orchestrator.any.any`) tell the orchestrator to pick the
minimal chain and degrade gracefully when a paid service's key is missing
(offer `text` or the stock provider — `VIDEO_PROVIDER_CHAIN: stock → fal →
higgsfield` — never hard-fail).

### Authentication (main.py `_authorized`)

Two paths — a request passes if **either** succeeds:

| Source | Mechanism | Header | Env key |
|--------|-----------|--------|---------|
| n8n / server-to-server | Timestamped HMAC-SHA256 + Redis nonce | `X-Webhook-Signature`, `X-Webhook-Timestamp`, `X-Webhook-Nonce` | `WEBHOOK_SECRET` |
| Dashboard / browser (legacy rollback) | Bearer token | `Authorization: Bearer …` | `AGENTS_API_TOKEN` |
| Dashboard BFF | Supabase session | HttpOnly cookies | server-side verification |

Authentication is **default-deny**. If neither key is set, every protected
route returns `401`; the only public backend endpoint is `GET /health/live`.
`SECURITY_STRICT_AUTH=false` restores the old open dev behavior and exists only
as an emergency rollback. CORS uses the explicit `CORS_ALLOW_ORIGINS`
comma-separated allowlist; wildcard CORS is ignored while strict auth is on.
Request bodies are bounded by `MAX_REQUEST_BODY_BYTES` (15 MiB by default).

The public-route inventory lives in `ubt_os/core/security.py`. Do not add
write/side-effecting or diagnostic routes to it.

Replay-safe HMAC signs the protocol version, timestamp, nonce, uppercase
method, normalized path plus exact query, and SHA-256 of the exact body bytes.
Every valid signed request reserves a hashed replay key through Redis
`SET NX EX`; duplicates return `409` and Redis failures return `503`.
`WEBHOOK_SIGNATURE_V2=false` retains raw-body HMAC during migration;
`true` rejects it while keeping signed HMAC and the internal Bearer rollback
path. See ADR 0013 and `docs/runbooks/webhook-signature-rollout.md`.

`SECURITY_AUDIT_V2=false` emits sanitized compatibility events to structured
logs. When enabled, privileged dashboard BFF mutations require an append-only
`security_audit_events` intent before the side effect and persist the result
with an idempotent event key. Raw idempotency keys and resource identifiers
are not stored. `telegram_identity_bindings` maps immutable numeric Telegram
IDs to Supabase Auth UUIDs but does not itself grant access; no Telegram
commands are exposed until workspace membership and policy checks exist. See
ADR 0015 and `docs/runbooks/security-foundation-rollout.md`.

Phase 2 canonical domain routes are hidden by `DOMAIN_V2=false`. Migration 16
adds tenant-scoped `workspaces`, canonical `projects`, `markets`, `campaigns`,
sources/offers, and immutable project policy versions beside legacy
`vertical_configs`. Writes require the BFF session, trusted Origin,
idempotency, workspace role, and audit; composite foreign keys also prevent
cross-workspace relations. Do not dual-write or remove legacy projects until
separate parity evidence exists. See ADR 0016 and
`docs/runbooks/domain-foundation-rollout.md`.

Phase 3 policy-aware control-plane routes are additionally hidden by
`ORCHESTRATOR_V3=false`. Migration 18 adds Strategy Lab/Project Threads,
policy-bound action proposals, approvals, executions, append-only audit, and
workspace emergency pause. Only `orchestrator.action` jobs whose action is
queued can be claimed, and the Phase 3 claim RPC returns no work while the
workspace is paused. The worker uses a closed handler registry; do not connect
legacy publication/spending handlers without a separate ADR and rollout. See
ADR 0018 and `docs/runbooks/orchestrator-control-rollout.md`.

The v1 gateway uses the same compatibility credentials but adds Pydantic
contracts, structured traceable errors, a protected OpenAPI schema, and Redis
idempotency for mutations. `POST /api/v1/orchestrator/chat` requires an
`Idempotency-Key` (8–200 URL-safe characters). Only
`GET /api/v1/health/live` is public; readiness remains protected and exposes
only normalized dependency states.

`DASHBOARD_BFF_ENABLED` gates the Supabase-backed dashboard session boundary.
`POST /api/v1/auth/login`, `POST /api/v1/auth/refresh`, and
`DELETE /api/v1/auth/session` require an exact trusted `Origin`. Access and
refresh tokens live only in host-only HttpOnly/Secure/SameSite=Strict cookies;
the API never returns them. `GET /api/v1/auth/session` verifies the access JWT
through Supabase Auth `/auth/v1/user` on every call. Do not use
`SUPABASE_SERVICE_KEY` for dashboard authentication.

`POST /api/v1/dashboard/actions/{action}` is the server-side compatibility
bridge for current dashboard mutations. It requires the verified dashboard
cookie, exact trusted `Origin`, and an `Idempotency-Key`. `action` is a closed
enum mapped to fixed legacy paths; never accept a browser-supplied URL or raw
path. The gateway adds the legacy credential server-side. See
`docs/adr/0004-dashboard-bff-action-proxy.md`.

The React client has an independent compile-time
`VITE_DASHBOARD_BFF_ENABLED` rollout flag. When enabled, `AuthGate` owns login,
refresh, logout, and session-expiry handling; agent operations, health, and
allowlisted environment reads use cookie-authenticated BFF routes. Run
`npm run check:bff-bundle` after auth/client changes: the BFF artifact must not
contain legacy Agents or n8n credential markers. Pipeline uses the server-side
n8n allowlist and never renders its legacy key form or direct admin links in
BFF mode. See `docs/adr/0005-dashboard-bff-client-rollout.md` and
`docs/adr/0006-server-side-n8n-control.md`.

Strict BFF deployments must also set `DASHBOARD_ALLOWED_USER_IDS` to immutable
Supabase Auth user IDs. Authentication is not sufficient: login, refresh, and
every cookie-authenticated route enforce this bootstrap authorization gate.
See `docs/adr/0007-dashboard-bootstrap-user-allowlist.md`.

Dashboard BFF reads use closed enum routes under `/api/v1/dashboard/data/`.
The browser never supplies a raw table, column, operator, or PostgREST query to
the server. The gateway builds fixed queries with its server-only
`SUPABASE_SERVICE_KEY`, bounds responses, and applies a response-field
allowlist. Mutations remain a separate migration; do not enable RLS until both
read and write parity are proven. See `docs/adr/0008-dashboard-data-read-bff.md`.

### Python Package Structure (`ubt_os/`)

```
ubt_os/
├── main.py                  # HTTP webhook server — all n8n routes + auth land here
├── api/
│   ├── app.py               # FastAPI factory and protected /api/v1 router
│   ├── contracts.py         # Pydantic request/response/error contracts
│   ├── middleware.py        # Trace, security headers, body limit
│   ├── legacy.py            # Fixed-upstream compatibility adapter
│   └── routers/             # Versioned auth, health, system, orchestrator routes
├── core/
│   ├── database.py          # Shared lazy Supabase client factory
│   ├── agent_api_layer.py   # Single Source of Truth: Reader/Writer classes per table
│   ├── circuit_breaker.py   # CircuitBreaker + call_agent_with_retry + BREAKERS dict
│   ├── pipeline_lock.py     # Redis distributed lock (async context manager)
│   ├── budget_guard.py      # BudgetGuard + @budget_guarded decorator
│   ├── knowledge_base.py    # Append-only knowledge entries
│   ├── knowledge_taxonomy.py # entry_key taxonomy (process.platform.vertical.scheme)
│   ├── kb_writer.py         # save_kb_entry() — deactivate-then-insert into kb_entries
│   ├── risk_engine.py       # Risk scoring for active accounts
│   ├── creative_vault.py    # Creative scoring and storage
│   ├── vertical_loader.py   # Loads vertical YAML configs
│   ├── media_storage.py     # upload_video() — Supabase Storage, organized by project/account folder
│   └── logging_config.py    # Structured JSON logging + request_id context var
├── services/
│   ├── health.py            # Sanitized dependency health service
│   ├── idempotency.py       # Redis reservation/replay for API mutations
│   └── supabase_auth.py     # Server-side dashboard session verification
├── agents/                  # A13–A36 (13 agents) — see table below
├── pipelines/
│   ├── higgsfield_queue.py  # Redis priority queue for video generation jobs
│   ├── higgsfield_worker.py # Worker that dequeues and calls Higgsfield API
│   ├── video_uniqualizer.py # Light ffmpeg jitter — one variant per other account in the project
│   ├── social_publisher.py  # Direct native-API publishing to 8 platforms
│   └── blotato_dlq.py       # Dead Letter Queue with retry
└── utils/
    ├── llm_utils.py          # extract_json() — robust JSON parsing of Claude responses
    ├── supabase_utils.py     # rows()/first_row()/one_row() — typed resp.data extraction
    ├── attribution.py        # Attribution windows
    ├── obsidian_git_sync.py  # Git sync of the Obsidian vault
    └── obsidian_cron.py      # Hourly cron entry point for sync
```

### Agents (A13–A36)

The roster was deliberately cut down to **generation + safe delivery only** —
no competitor/trend/search research layer. Removed entirely (dead code or cut
by explicit decision): A12 `warming_state_machine` (dead, folded into A28),
A15 `strategy_engine`, A16 `revenue_analyst` (dead), A17 `failure_recovery`
(dead — DLQ is handled by `blotato_dlq.py`), A20 `trend_scraper`, A22
`ads_auditor`, A24 `obsidian_brain`, A27 `spy_analyzer`, A29
`prelanding_generator`, A31 `competitor_analyst`, A32 `trend_radar`, A33
`competitor_scraper`, and `transcription_agent`.

| ID | File | Role |
|----|------|------|
| A13 | `telegram_jitter.py` | Human-like posting delays |
| A14 | `account_checker.py` | Account health, ER, proxy, ban detection |
| A18 | `knowledge_synthesizer.py` | Daily (21:00) + weekly synthesis of our own results → `kb_entries` |
| A19 | `text_humanizer.py` | Stop-Slop: strips AI markers |
| A21 | `content_creator.py` | Before/After, hooks, UGC by Brand Voice |
| A23 | `youtube_creator.py` | Shorts/Long-form scripts |
| A25 | `compliance_gate.py` | Content check: regex L1 → Haiku L2/L3 |
| A26 | `publer_publisher.py` | Publer API publishing + UTM |
| A28 | `warmup_manager.py` | 14-day warmup, activity limits, infra validation (state in Supabase `accounts`) |
| A30 | `higgsfield_agent.py` | UGC video / Shorts / carousels |
| A34 | `caption_agent.py` | Styled subtitles (ASS/SRT) from word timings + ffmpeg burn |
| A35 | `tts_agent.py` | Voiceover: self-hosted TTS → ElevenLabs → Supabase Storage |
| — | `pipelines/social_publisher.py` | Direct native-API publishing to 8 platforms |
| A36 | `post_analytics_agent.py` | Native per-post metrics (impressions/reach/likes/comments/shares) → `post_metrics` |

Pipeline order for a video: **A21 → A19 → A25 → A30 → A26/social_publisher**,
with A34/A35 feeding into A30's output when captions/voiceover are needed.

### Direct publishing credentials (`social_publisher.py`)

Per-account platform credentials live in **`direct_publish_accounts`**.
Phase 1 encrypts the complete credential document with AES-256-GCM; encryption
keys stay server-side in `INTEGRATION_TOKEN_KEYRING_JSON`. Both publisher and
A36 read through `IntegrationCredentialStore`. With
`ENCRYPTED_TOKENS_V2=true`, the runtime query does not select any plaintext
credential column and has no per-row fallback. Use
`python -m ubt_os.cli.integration_tokens put` through stdin to onboard or
replace credentials; never put tokens in command arguments. Migration 14,
ADR 0012, and `docs/runbooks/integration-token-rollout.md` define staged
backfill, verification, rotation, and rollback. Legacy columns remain during
the parity window.

### Video storage + uniqualizer (1 account = 1 project)

`accounts.project_id` (FK → `vertical_configs.id`, `deploy/11_patch_video_uniqualizer.sql`)
ties each account to exactly one project — the same "project" the dashboard's
Проекты section manages. `videos.account_id` is the authoritative link from a
video to its account (set for both originals, via `VideoWriter.create(plan_id,
account_id)`, and uniqualized copies); `videos.content_plan_id` is nullable
because copies don't get their own content plan, and `videos.parent_video_id`
points a copy back at its source.

**Own storage, not the provider's temp CDN:** `ubt_os/core/media_storage.py`
(`upload_video(source, folder, filename)` / `delete_video(storage_url)`) is the
single point that uploads into and removes from Supabase Storage (`MEDIA_BUCKET`,
direct object-upload endpoint — both `Authorization` and `apikey` headers
required for `sb_secret_*` keys; delete uses the bulk-remove endpoint
`DELETE /object/{bucket}` with `{"prefixes": [path]}`). `HiggsFieldWorker._save_result`
calls `upload_video` right after generation to move the Higgsfield/fal/Pexels
temp URL into `projects/{project_id}/{account_id}/original/…` before writing
`videos.storage_url` — so clips don't expire and don't end up in one
undifferentiated pile.

**Uniqualizer** (`ubt_os/pipelines/video_uniqualizer.py`, `POST
/video/uniqualize {"video_id": "..."}`): takes one ready video, resolves its
account's project, and for every *other* active account in that project **that
doesn't already have a live copy of this original** (dedup — no repeat clicks
piling up duplicates) produces a separate re-encoded copy (light ffmpeg jitter
— speed ±3%, 1–4% zoom-crop, brightness/contrast wobble, 50% mirror flip,
stripped metadata) so platforms don't flag them as duplicate content. Each
copy is a new `videos` row (`account_id` = target, `parent_video_id` = source,
storage path `.../{account_id}/copies/…`, `expires_at` = now + 24h). Requires
`ffmpeg` on the host; best-effort per account (one failure doesn't block the
rest). **Publishing stays a separate manual step** — this endpoint only
prepares per-account files, same principle as the rest of UBT OS (user is the
final decision-maker).

**Copy lifecycle (24h TTL) + cascade delete:** copies are cheap to regenerate,
so they don't live forever — `cleanup_expired_copies()` (`POST
/video/cleanup-expired`, hourly n8n cron `n8n/workflows/video-cleanup.json`)
finds copies past `expires_at`, deletes the Storage file, and sets
`status='expired', storage_url=NULL` — the row itself stays as an audit trail
("this account had a copy of original X, created at Y"). Originals never
expire. `delete_video_cascade()` (`POST /video/delete {"video_id", "dry_run"}`)
lets you delete a video you're not happy with — `dry_run=true` (default) just
counts affected copies/publications so the dashboard can show a real number
before the user confirms; `dry_run=false` deletes the whole branch (all its
copies + every affected `publications` row + the Storage files) in one shot.

### Post analytics (`post_analytics_agent.py`, `deploy/06_patch_post_metrics.sql`)

A36 pulls native per-post engagement (impressions/reach/views/likes/comments/
shares/saves) directly from each platform's API for every `direct_publish_jobs`
row with `status = 'published'`, using the same `direct_publish_accounts`
credentials as the publisher. Writes time-series snapshots to `post_metrics`
(one row per sync — lets you track growth over time, not just a point-in-time
count). `v_post_metrics_latest` and `v_platform_engagement` views give the
dashboard the latest snapshot and per-platform aggregates without re-deriving
DISTINCT ON logic client-side.

### Daily knowledge synthesis (A18 `knowledge_synthesizer.py`)

Runs at **21:00 daily** + Sunday 22:00 weekly (`n8n/workflows/knowledge-synthesizer.json`
— trigger node name and the `connections` dict key must be changed together
when rescheduling, n8n keys connections by node name). It analyzes **our own**
results (not competitors) — what worked/failed today, why, and a hypothesis
for tomorrow — then writes ONE consolidated markdown report per run straight
into `kb_entries` via `save_kb_entry()` (`ubt_os/core/kb_writer.py`), same
mechanism used by `[LEARN:]` chat markers, so the dashboard/orchestrator see
it immediately. `entry_key` is date-suffixed
(`analytics.any.any.white.<date>` / `...weekly-W<week>`) so each day/week adds
a *new* entry — knowledge accumulates, it never overwrites the previous day.

### Key Architectural Patterns

**Single Source of Truth (`agent_api_layer.py`):** Agents never write directly
to a foreign table. Each table has a dedicated `*Reader` (any agent) and
`*Writer` (only its owning agent). Tables: `accounts` (AccountWriter),
`content_plans` (ContentPlanWriter), `videos` (VideoWriter), `publications`
(PublicationWriter).

**Circuit Breaker (`circuit_breaker.py`):** `BREAKERS` dict holds named
`CircuitBreaker` instances. After 5 consecutive failures → OPEN (blocks calls
for 120s) → Telegram alert. Wrap Anthropic calls with `call_agent_with_retry()`:
30s timeout, 3 retries with exponential backoff, rate-limit aware.

**Pipeline Lock (`pipeline_lock.py`):** Use
`async with pipeline_lock("name", ttl) as acquired:` and `if not acquired: return`
immediately. Lock key: `pipeline_lock:{name}`. Atomic token-checked release via
Lua script.

**Budget Guard (`budget_guard.py`):** `@budget_guarded("AGENT_NAME")` checks
LiteLLM spend before each call. Global daily cap via `LITELLM_DAILY_BUDGET`
(default $20). Alert at 80%. Max chain depth = 10 iterations.

### Webhook Routes (main.py)

| Method | Path | Handler |
|--------|------|---------|
| POST | `/run/nutra`, `/run/ubt` | Video pipelines |
| POST | `/run/account-check` | Account checker |
| POST | `/run/obsidian-sync` | Obsidian vault git sync |
| POST | `/run/daily-report` | DLQ daily summary |
| POST | `/risk/run` | Risk scoring for active accounts |
| POST | `/knowledge/synthesize` | A18: daily or weekly (`mode` param) → `kb_entries` |
| POST | `/obsidian/write`, `/obsidian/append` | Write/append vault file |
| POST | `/orchestrator/chat` | Chat with orchestrator (vertical context) |
| POST | `/agents/run` | Run any agent directly (dashboard) |
| POST | `/caption` | A34 styled subtitles (ASS/SRT) + ffmpeg burn |
| POST | `/tts` | A35 voiceover (self-hosted TTS → ElevenLabs) |
| POST | `/publish/direct`, `/publish/bulk` | Direct native-API publishing |
| POST | `/analytics/sync` | A36 sync native post metrics (impressions/reach/likes/comments/shares) |
| POST | `/video/stock` | Free stock video pipeline (Pexels + edge-tts + ffmpeg) |
| POST | `/video/uniqualize` | Uniqualize a ready video onto every other account in its project |
| POST | `/video/cleanup-expired` | Delete Storage files for copies past `expires_at`, mark them `expired` |
| POST | `/video/delete` | Delete a video + its whole copy branch (`dry_run` counts first) |
| POST | `/accounts/delete-cascade` | Delete an account + its content_plans/videos/publications (`dry_run` counts first) |
| POST | `/knowledge/kb` | Structured KB search by taxonomy |
| POST | `/accounts/parse-file` | Parse account files (txt/csv/zip) into records |
| POST | `/system/emergency-pause` | Pause all active accounts (n8n health-monitor) |
| POST | `/risk/pause-accounts` | Pause accounts with `risk_level=stop` (n8n risk-engine-monitor) |
| GET | `/health/live` | Public process liveness only |
| GET/POST | `/health/check-all` | Supabase + Redis connectivity |
| GET | `/metrics` | Prometheus-format counters |
| GET | `/health/env` | Env var presence check |

All routes except `GET /health/live` require HMAC or Bearer authentication.

`_safe_vault_path()` protects against path traversal on the Obsidian routes.

### LLM Response Parsing

Use `extract_json()` from `ubt_os/utils/llm_utils.py`. It strips ` ```json `
fences, parses the whole string, and falls back to extracting the first
balanced `{…}` / `[…]` if the model wrapped the JSON in prose.

When reading Claude responses, prefer `getattr(resp.content[0], "text", "")` —
`content[0]` may be a `ToolUseBlock` without `.text`.

---

## Environment Variables

See `.env.template` for the legacy runtime inventory. Provider credentials are
adapter-specific and are not Core requirements. The repository-first Core
must remain testable with deterministic fakes and local PostgreSQL 16; no real
credential is required for E1.

Security: `WEBHOOK_SECRET`, `WEBHOOK_SIGNATURE_V2` (default `false`),
`WEBHOOK_MAX_CLOCK_SKEW_SECONDS` (default `300`),
`WEBHOOK_REPLAY_TTL_SECONDS` (default `660`), `AGENTS_API_TOKEN`,
`CORS_ALLOW_ORIGINS`, `SECURITY_STRICT_AUTH` (default `true`),
`MAX_REQUEST_BODY_BYTES`, `SECURITY_AUDIT_V2` (default `false`),
`DOMAIN_V2` (default `false`), `AGENTS_HOST` (default `0.0.0.0`).

Versioned gateway: `API_HOST`/`API_PORT` (defaults `0.0.0.0:8081`),
`LEGACY_API_BASE_URL` (default `http://agents:8080`),
`LEGACY_API_TIMEOUT_SECONDS`, `IDEMPOTENCY_TTL_SECONDS`, and
`NEW_API_ENABLED` (default `false`).

Dashboard session boundary: `DASHBOARD_BFF_ENABLED` (default `false`),
`SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_AUTH_TIMEOUT_SECONDS`,
`SESSION_COOKIE_SECURE` (must stay `true` in strict mode), and
`SESSION_REFRESH_MAX_AGE_SECONDS`. Enabling the BFF also requires an explicit
`CORS_ALLOW_ORIGINS`, HTTPS `SUPABASE_URL`, and either `WEBHOOK_SECRET` or
`AGENTS_API_TOKEN` for the internal legacy hop.

Functionality: `HIGGSFIELD_API_KEY` (A30), `PUBLER_API_KEY` + profile IDs (A26),
`KEITARO_*`, `TELEGRAM_ALERT_*`, `OBSIDIAN_*`, `LITELLM_*`.

---

## Database

Supabase (PostgreSQL). SQL schema files live in `deploy/` (`01_schema_sot.sql`
plus `strategy_`, `revenue_`, `risk_`, `vertical_`, `creative_vault_`,
`recovery_` schemas and incremental patches). Each owned table has an
`owned_by_agent` column; writers check ownership before mutating rows.

**`accounts.id` is TEXT** (human-readable, e.g. `tiktok_us_001`), used as the
`account_id` string across warmup_manager / social_publisher /
`direct_publish_accounts`. `platform` allows tiktok/youtube/instagram/telegram/
**facebook/pinterest**. The dashboard also writes `proxy`, `publer_profile_id`,
`account_type`. Existing DBs are migrated by `06_patch_accounts_align.sql`
(part of `make db-init`) — it changes `id` UUID→TEXT (dropping/re-adding the
account_id FKs), expands the platform CHECK, and adds the missing columns.
`10_patch_warmup_accounts.sql` (part of `make db-init`) adds A28's own infra
columns (`device_type`, `proxy_type`, `has_local_sim`, `bio_link_enabled`,
`warmup_notes`) — A28 now persists all warmup state directly on this table
(`AccountReader`/`AccountWriter`) instead of a local JSON file, so state
survives container rebuilds. `_PROTECTED_STATUSES`
(`shadow_banned`/`hard_banned`/`replaced`/`paused`) in `warmup_manager.py`
guard against a routine warmup check overwriting another agent's ban/pause
decision. `11_patch_video_uniqualizer.sql` adds `accounts.project_id` and
`videos.account_id` / `videos.parent_video_id` (and drops the `NOT NULL` on
`videos.content_plan_id`) — see "Video storage + uniqualizer" above.
`12_patch_video_lifecycle.sql` (also part of `make db-init`, 18 steps total)
adds `videos.expires_at` and the `'expired'` value to `videos.status` — the
24h copy TTL described above.

### Knowledge base — `kb_entries` (versioned, `08_patch_kb_entries.sql`)

The professional knowledge library the orchestrator and agents draw on lives in
**`kb_entries`** — a versioned, append-only table. Columns: `entry_key,
category, vertical, title, content, tags, version, is_current, changed_by`.
There is **no `platform`/`scheme` column** — those are encoded in `entry_key`
and mirrored into `tags`.

- `entry_key` format: **`<process>.<platform>.<vertical>.<scheme>`**
  (e.g. `content.tiktok.betting.grey`, `white_funnel.telegram.auto.white`).
  Missing segments default to `any`.
- Partial unique index `WHERE is_current = TRUE` — you **cannot** use
  `upsert on_conflict`; seed scripts do `delete().eq("entry_key", key)` then
  `insert()`.
- This is a **different table** from the legacy `knowledge_entries` — the
  dashboard "Записи знаний" tile and Knowledge section read `kb_entries`
  (`is_current = true`).

**Seed scripts (`deploy/seed_kb*.py`)** — additive, each writes via
delete+insert, run with `docker compose exec agents python /tmp/<script>.py`:
- `seed_kb.py` — 40 base entries (process × platform × vertical × scheme).
- `seed_kb_affiliate.py` — 30, Block A: CPA-network maps, per-vertical guides,
  compliance matrix, funnels, benchmarks.
- `seed_kb_white.py` — 16, Block B: white-niche funnels, Telegram organic
  growth + monetization, YouTube/Shorts.
- `seed_kb_content.py` — 13: hooks, formats, copywriting, stop-slop, trends,
  neural production.

Total ≈ **99 entries**. To extend, add a new `seed_kb_*.py` following the same
`_e(key, title, content, tags)` shape and category taxonomy; add new category
labels to `dashboard/src/components/sections/Knowledge.jsx` (`CATEGORY_LABELS`).

---

## Testing

Tests live in `tests/`. `pytest.ini` sets `asyncio_mode = auto`, so
`async def test_*` works without explicit decorators.

```bash
pytest tests/test_compliance_regex.py -v      # A25 L1 regex (nutra/betting/trademark)
pytest tests/test_extract_json.py -v          # LLM JSON parsing robustness
pytest tests/test_webhook_auth.py tests/test_webhook_replay.py -v  # dual auth + replay protection
pytest tests/test_circuit_breaker.py -v       # circuit breaker state transitions
pytest tests/test_vault_path.py -v            # path traversal protection
pytest tests/test_warmup_manager.py -v        # A28 Supabase-backed warmup state
pytest tests/test_knowledge_synthesizer.py -v # A18 writes into kb_entries
pytest tests/test_video_uniqualizer.py -v     # uniqualize dedup, cleanup TTL, cascade delete
pytest tests/test_media_storage.py -v         # Supabase Storage upload/delete path building
pytest tests/test_account_cleanup.py -v       # cascade-delete account + dependents
```

Use `monkeypatch.setenv(...)` for env-dependent tests; don't hit real services
in unit tests.

---

## Deployment

Historical production notes refer to FirstVDS/Ubuntu and Docker Compose.
Production is currently `NO-GO`; the future host/provider is selected in the
deferred Runtime track and must not change Core contracts.
`deploy/nginx.conf` is the reverse proxy (TLS via certbot once a domain is set).
The dashboard is a React 18 + Vite SPA in `dashboard/`. n8n workflows are JSON
files in `n8n/workflows/`, imported via the n8n UI.

---

## Dashboard UI Conventions

**RULE — collapsible lists everywhere.** Any card whose body is a list or
table (reference data, agent/skill listings, knowledge entries, service
tables, partner conditions, etc.) MUST be collapsible. Use the shared
`dashboard/src/components/CollapsibleCard.jsx` component — never hand-roll a
plain `<div className="card">` around a long list. This applies to every new
section and every existing one going forward.

Guidelines:
- Reference / static lists → `defaultOpen` **omitted** (collapsed by default).
- Primary live/interactive tables (accounts, post analytics, server status,
  n8n workflows) → `defaultOpen` (open, but still collapsible).
- Always pass `count={rows.length}` so the header shows how many items are
  hidden inside.
- Interactive controls in the header (sync buttons, links) go in the
  `headerRight` prop — clicks there don't toggle the card.
- For grouped lists inside a single card (e.g. Knowledge grouped by category),
  make each group header individually collapsible (see `Knowledge.jsx`).

**Dashboard deploy:** the built SPA is committed to `dashboard-static/` (tracked
in git, served by nginx). After any dashboard change: `cd dashboard && npm run
build && cp -r dist/* ../dashboard-static/`, then commit both `dashboard/src`
and `dashboard-static/`. On the server a plain `git pull` updates the live UI —
no rebuild needed. All dashboard API calls go through nginx on port 80
(`AGENTS_SERVER` has no `:8080`).

The default build keeps `VITE_DASHBOARD_BFF_ENABLED=false` for rollback. Use
`npm run build:bff` only after the server BFF is enabled and verified in the
target environment; never publish a BFF client before its server flags/TLS.

**Knowledge base:** the dashboard "Записи знаний" tile and the Knowledge section
read `kb_entries` (versioned, `is_current = true`), NOT the legacy
`knowledge_entries` table. Research is loaded via `deploy/seed_kb*.py` scripts
(`entry_key` = `process.platform.vertical.scheme`).
