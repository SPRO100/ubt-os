# Phase C1 — manual staging readiness checklist

Status: **PREPARATION ONLY / NO DEPLOYMENT**

This checklist is the current source of truth for initial C1 staging. If an
older staging plan differs, this checklist controls.

Target:

- GitHub Environment: `c1-staging`;
- allowed branch: `codex/c01-orchestrator-spine`;
- historical accepted C1 implementation SHA:
  `8af6a8a3dec589b66f843bdecb2fada400e84dfc`;
- current preflight pin remains that historical SHA until a separate
  owner-approved change designates the integration release-candidate SHA;
- production host, secrets, data, DNS and Telegram bot are out of scope;
- Phase C2 is out of scope.

Do not put secret values in Git, issues, pull requests, chat, screenshots,
workflow inputs or command arguments. Add them directly to the GitHub
Environment or the host secret file.

## 0. Approval gates

- [ ] Obtain separate owner approval before ordering any paid Linux host,
  domain or managed service.
- [ ] Confirm the selected plans are free, or record the exact monthly price
  and hard spend cap before purchase.
- [ ] Keep PR #62 Draft. Do not merge it to obtain a staging workflow.
- [ ] Do not reuse repository-level `DEPLOY_HOST`, `DEPLOY_USER` or
  `DEPLOY_SSH_KEY`; those names belong to the production workflow.
- [ ] Do not run `.github/workflows/deploy-dashboard.yml`; it is restricted to
  `main`, confirmation `deploy-production-bff` and environment `production`.

## 1. Create the isolated Linux host manually

Recommended baseline: dedicated Ubuntu 24.04 LTS x86_64 VM, 4 vCPU, 8 GB RAM,
80 GB SSD. Ubuntu 22.04 and 26.04 are accepted by the preflight, but do not use
an unsupported derivative.

- [ ] Create the VM in a separate provider project/resource group named
  `ubt-os-c1-staging`.
- [ ] Do not attach production volumes, snapshots, private networks, SSH keys,
  backups, object storage or monitoring credentials.
- [ ] Enable provider console/recovery access and automatic security updates.
- [ ] Add one staging-only SSH public key. Disable password and root SSH login.
- [ ] Restrict SSH/22 to the operator's trusted IP where the provider supports
  it.
- [ ] Allow public TCP 80 and 443. Do not expose 3000, 4000, 5432, 5678, 6379,
  8080 or 8081.
- [ ] Create the immutable environment sentinel from the provider console:

  ```bash
  printf '%s\n' 'c1-staging' | sudo tee /etc/ubt-os-environment
  sudo chmod 0444 /etc/ubt-os-environment
  ```

- [ ] Install `git`, `curl`, `ca-certificates`, `openssl`, `postgresql-client`,
  `jq`, `rsync` and `unzip`.
- [ ] Install Docker Engine and the Compose plugin from Docker's official apt
  repository. Do not use the convenience script.
- [ ] Account for Docker's firewall behavior: enforce public-port restrictions
  in the provider firewall and `DOCKER-USER` chain, not only UFW.
- [ ] Create the staging directory without a secret file:

  ```bash
  sudo install -d -m 0750 -o <staging-user> -g <staging-user> \
    /opt/ubt-os-c1-staging
  ```

- [ ] Verify:

  ```bash
  cat /etc/ubt-os-environment
  docker version
  docker compose version
  df -h /opt
  free -h
  sudo ss -lntp
  ```

Expected before deployment: sentinel `c1-staging`, at least 20 GB free, at
least 4 GB RAM, and no listener on the control-plane ports listed above.

## 2. Create the staging subdomain and HTTPS

- [ ] Choose a dedicated hostname such as `c1-staging.<owned-domain>`.
- [ ] Add an `A` record to the staging VM IPv4 address. Add `AAAA` only if the
  VM has working IPv6 and the firewall permits it.
- [ ] Start with TTL 300. Do not reuse or modify production records.
- [ ] Verify authoritative and public resolution:

  ```bash
  dig +short A <staging-hostname>
  dig +short AAAA <staging-hostname>
  ```

- [ ] Confirm TCP 80 and 443 reach only the staging VM.
- [ ] Keep `TLS_HSTS_ENABLED=false` and `TLS_HSTS_MAX_AGE=0`.
- [ ] Issue the first Let's Encrypt certificate only after DNS propagation.
  HTTP-01 requires port 80. Store it only under:
  `/opt/ubt-os-c1-staging/certbot/conf`.
- [ ] Before starting the edge, verify the certificate:

  ```bash
  openssl x509 \
    -in certbot/conf/live/<staging-hostname>/fullchain.pem \
    -noout -checkhost <staging-hostname> -checkend 604800
  ```

- [ ] Start nginx only after the API dark deployment is healthy. Publish only
  ports 80/443.
- [ ] Verify HTTP redirects to HTTPS and
  `https://<staging-hostname>/api/v1/health/live` returns `200`.
- [ ] Do not enable HSTS for the C1 E2 window.

## 3. Create the separate Supabase project

- [ ] Create a new project named `ubt-os-c1-staging` in a non-production
  organization/project group.
- [ ] Select the free plan only. Stop if the UI requests a paid upgrade or
  IPv4 add-on.
- [ ] Select a region close to the staging VM.
- [ ] Generate a unique database password in a password manager.
- [ ] Do not clone production, link production branches or import production
  data.
- [ ] Record the project reference as non-secret inventory metadata.
- [ ] From Project Settings/API Keys collect:
  - project HTTPS URL;
  - publishable `sb_publishable_...` key;
  - backend secret `sb_secret_...` key.
- [ ] Do not use the publishable key as the backend secret, and never place the
  secret key in a Vite/browser variable.
- [ ] From **Connect**, collect a PostgreSQL connection string for migrations
  and backups. Prefer the direct connection when the VM has IPv6; otherwise
  use the shared pooler in **session mode** on port 5432. Do not use
  transaction mode/6543 for `pg_dump` and migrations.
- [ ] Add `sslmode=require` at minimum. Prefer `verify-full` with the Supabase
  CA installed on the host.
- [ ] Configure Auth Site URL and allowed redirect URL to the exact staging
  HTTPS origin only.
- [ ] Later create four staging-only Auth users: owner, admin, editor and
  viewer. Never reuse production identities.

## 4. Create the separate Redis

Default no-extra-cost choice for C1 E2: the dedicated `redis:7-alpine`
container already defined by this repository, on the isolated staging VM.

- [ ] Generate a unique password of at least 32 random characters.
- [ ] Store it only as `C1_STAGING_REDIS_PASSWORD`.
- [ ] Keep Redis on the private Compose network; do not publish port 6379.
- [ ] Use a separate named volume owned only by the staging Compose project.
- [ ] Verify from the API container that `PING` returns `PONG`.
- [ ] Verify from an Internet host that TCP 6379 is closed.
- [ ] Confirm restart persistence and that only keys with the E2 run prefix
  are deleted during cleanup.

If a managed Redis is chosen later, it must be a distinct staging database
with TLS (`rediss://`), authentication, isolation and a separately approved
cost ceiling. No managed Redis service is selected for initial C1 staging.

## 5. Configure GitHub Environment `c1-staging`

Environment protection:

- [ ] Selected branch/tag rule is exactly
  `codex/c01-orchestrator-spine`, type `branch`.
- [ ] No `main`, wildcard, pull-request merge ref or tag rule is present.
- [ ] Current audit note: GitHub reports `can_admins_bypass=true`. Disable
  bypass before adding credentials if the repository plan exposes that
  control; otherwise record the limitation and require the hardcoded workflow
  guard plus selected-branch rule.
- [ ] Do not add production secrets at environment, repository or
  organization scope.
- [ ] If the GitHub plan supports it, disable admin bypass and add a required
  reviewer other than the workflow initiator.

### Environment secrets expected by the preflight workflow

| GitHub Environment secret | Maps to runtime | Purpose |
|---|---|---|
| `C1_STAGING_SSH_PRIVATE_KEY` | none | staging-only deploy key |
| `C1_STAGING_SSH_KNOWN_HOSTS` | none | pinned SSH host key obtained from provider console |
| `C1_STAGING_DATABASE_URL` | `DATABASE_URL` | migration/backup connection with SSL |
| `C1_STAGING_SUPABASE_URL` | `SUPABASE_URL` | separate Supabase HTTPS API |
| `C1_STAGING_SUPABASE_PUBLISHABLE_KEY` | `SUPABASE_PUBLISHABLE_KEY` | Supabase Auth public key |
| `C1_STAGING_SUPABASE_SERVICE_KEY` | `SUPABASE_SERVICE_KEY` | backend-only Supabase secret |
| `C1_STAGING_REDIS_PASSWORD` | `REDIS_PASSWORD`; Compose derives `REDIS_URL` | private staging Redis |
| `C1_STAGING_WEBHOOK_SECRET` | `WEBHOOK_SECRET` | internal HMAC authentication |
| `C1_STAGING_BACKUP_ENCRYPTION_PASSPHRASE` | `BACKUP_ENCRYPTION_PASSPHRASE` | encrypted staging backup |

Add only after staging Auth users exist:

- `C1_STAGING_DASHBOARD_ALLOWED_USER_IDS` →
  `DASHBOARD_ALLOWED_USER_IDS`.

Add only during the final Telegram stage:

- `C1_STAGING_TELEGRAM_BOT_TOKEN` → `TELEGRAM_BOT_TOKEN`;
- `C1_STAGING_TELEGRAM_WEBHOOK_SECRET` →
  `TELEGRAM_WEBHOOK_SECRET`.

Do not create `C1_STAGING_AGENTS_API_TOKEN` unless a tested legacy rollback
path actually needs it; `WEBHOOK_SECRET` satisfies the current strict BFF
credential precondition.

### Environment variables expected by the preflight workflow

| Variable | Initial value/contract |
|---|---|
| `C1_STAGING_READY` | `false` or unset until every isolated resource, secret and variable is present; set exact `true` only to run the read-only host preflight |
| `C1_STAGING_PURPOSE` | exact `isolated-c1-e2` |
| `C1_STAGING_BRANCH` | exact `codex/c01-orchestrator-spine` |
| `C1_IMPLEMENTATION_SHA` | exact owner-approved preflight SHA; currently the historical C1 implementation SHA above |
| `C1_STAGING_HOSTNAME` | hostname only, no scheme/path |
| `C1_STAGING_SSH_HOST` | staging VM IP or dedicated SSH hostname |
| `C1_STAGING_SSH_PORT` | numeric, normally `22` |
| `C1_STAGING_SSH_USER` | staging-only Linux account |
| `C1_STAGING_APP_DIR` | exact `/opt/ubt-os-c1-staging` |
| `SECURITY_STRICT_AUTH` | `true` |
| `SESSION_COOKIE_SECURE` | `true` |
| `TLS_HSTS_ENABLED` | `false` |
| `TLS_HSTS_MAX_AGE` | `0` |
| `NEW_API_ENABLED` | `false` |
| `DASHBOARD_BFF_ENABLED` | `false` |
| `RLS_ENFORCED` | `false` |
| `SECURITY_AUDIT_V2` | `false` |
| `DOMAIN_V2` | `false` |
| `ORCHESTRATOR_V3` | `false` |
| `PROJECT_BRAIN_V4` | `false` |
| `TELEGRAM_V2` | `false` |
| `DASHBOARD_V3` | `false` |
| `VITE_DASHBOARD_BFF_ENABLED` | `false` |
| `VITE_DASHBOARD_V3` | `false` |

Runtime variables added to the host secret file during deployment:

```text
UBT_DOMAIN
REDIS_URL
WEBHOOK_MAX_CLOCK_SKEW_SECONDS
WEBHOOK_REPLAY_TTL_SECONDS
CORS_ALLOW_ORIGINS
API_HOST
API_PORT
LOG_LEVEL
LOG_FORMAT
IDEMPOTENCY_TTL_SECONDS
SUPABASE_AUTH_TIMEOUT_SECONDS
SUPABASE_DATA_TIMEOUT_SECONDS
SUPABASE_DATA_MAX_RESPONSE_BYTES
ORCHESTRATOR_POLL_SECONDS
PROJECT_BRAIN_POLL_SECONDS
PROJECT_BRAIN_LEASE_SECONDS
REPORTING_POLL_SECONDS
REPORTING_LEASE_SECONDS
VITE_API_BASE
```

Use these initial non-secret values:

```dotenv
WEBHOOK_MAX_CLOCK_SKEW_SECONDS=300
WEBHOOK_REPLAY_TTL_SECONDS=660
CORS_ALLOW_ORIGINS=https://<staging-hostname>
API_HOST=<staging-bind-address>
API_PORT=8081
LOG_LEVEL=INFO
LOG_FORMAT=json
IDEMPOTENCY_TTL_SECONDS=86400
SUPABASE_AUTH_TIMEOUT_SECONDS=10
SUPABASE_DATA_TIMEOUT_SECONDS=15
SUPABASE_DATA_MAX_RESPONSE_BYTES=2097152
ORCHESTRATOR_POLL_SECONDS=2
PROJECT_BRAIN_POLL_SECONDS=30
PROJECT_BRAIN_LEASE_SECONDS=60
REPORTING_POLL_SECONDS=2
REPORTING_LEASE_SECONDS=60
VITE_API_BASE=/api/v1
```

All unrelated flags must also remain explicitly false:

```text
ENCRYPTED_TOKENS_V2
WEBHOOK_SIGNATURE_V2
CONTENT_V3
PUBLICATION_V6
ATTRIBUTION_V7
WHITE_PILOTS_V9
EXPANSION_V10
```

## 6. Workflow isolation verification

The prepared workflow is
`.github/workflows/c1-staging-preflight.yml`. It is intentionally read-only.

- first trigger: a push that changes this workflow file on the exact PR branch;
- while `C1_STAGING_READY` is unset or `false`, the run verifies the immutable
  branch/SHA contract and rejects any enabled feature flag, then records the
  infrastructure check as `PENDING` without reading secrets or contacting a
  host;
- the secret and SSH steps run only when every resource and Environment value
  is ready and the owner sets exact `C1_STAGING_READY=true`;
- reason: GitHub does not accept `workflow_dispatch` for a new workflow until
  that workflow exists on the default branch, while merging PR #62 is
  forbidden;
- path filter: exact `.github/workflows/c1-staging-preflight.yml`;
- hard job guard:
  `refs/heads/codex/c01-orchestrator-spine`;
- environment: exact `c1-staging`;
- checkout: hardcoded current preflight SHA;
- permissions: `contents: read`;
- secrets: only names prefixed `C1_STAGING_`;
- production `DEPLOY_*` and environment `production` are never referenced;
- remote commands only inspect the environment sentinel, OS, Docker, capacity
  and listening ports;
- no checkout from `main`, deploy, migration, flag activation or Telegram API
  call is present.

The hardcoded checkout SHA and `C1_IMPLEMENTATION_SHA` may change only in a
separate owner-approved update immediately before the Runtime track. The
approved integration release-candidate SHA must then replace both pins, and
all affected C1 scenarios must be rerun on that integrated SHA.

GitHub's environment branch policy is a second independent restriction. The
workflow job guard prevents the job from reaching the environment on another
branch; the environment policy prevents a different workflow/ref from using
the environment. The preparation-only workflow may be pushed with
`C1_STAGING_READY` unset. Do not set that variable to `true` until all
resources, secrets and variables are present and the owner separately
authorizes the host check. After readiness, use GitHub's **Re-run jobs** action
instead of touching the workflow merely to trigger it.

## 7. Safe first staging deployment order

Do not execute this section until the owner confirms that all resources and
GitHub Environment values are ready.

1. After explicit owner confirmation, set `C1_STAGING_READY=true` and re-run
   the existing `C1 Staging Preflight` workflow. Stop on any failure. The
   preparation-only run does not satisfy this gate.
2. Record UTC start time, operator, branch, workflow run ID, the approved
   release-candidate SHA and relevant component implementation SHAs.
3. Verify ancestry and reconciliation prove that historical C1 implementation
   SHA `8af6a8a3dec589b66f843bdecb2fada400e84dfc` is present in the approved
   release candidate.
4. Transfer a `git archive` of the approved release-candidate SHA. Do not
   `git pull main` and do not build from a mutable branch HEAD.
5. Create `/opt/ubt-os-c1-staging/.env` with mode `0600`. Render secrets from
   the GitHub Environment without printing the file.
6. Confirm every server and Vite feature flag listed above is `false`.
7. Create and verify an encrypted empty baseline backup using:

   ```bash
   bash scripts/backup-before-migration.sh
   ```

   Copy the encrypted dump, encrypted schema snapshot and SHA-256 manifest to
   isolated encrypted storage. Verify the copied manifest and
   `pg_restore --list`.
8. Apply the repository's schema in this exact dependency order:

   ```text
   deploy/01_schema_sot.sql
   deploy/strategy_schema.sql
   deploy/revenue_schema.sql
   deploy/risk_schema.sql
   deploy/vertical_schema.sql
   deploy/creative_vault_schema.sql
   deploy/recovery_schema.sql
   deploy/02_patch_missing_tables.sql
   deploy/03_patch_knowledge_entries.sql
   deploy/04_patch_competitor_patterns.sql
   deploy/05_patch_projects_chat.sql
   deploy/dohoo_features_schema.sql
   deploy/06_patch_accounts_align.sql
   deploy/07_patch_post_metrics.sql
   deploy/08_patch_kb_entries.sql
   deploy/10_patch_warmup_accounts.sql
   deploy/11_patch_video_uniqualizer.sql
   deploy/12_patch_video_lifecycle.sql
   deploy/13_enable_rls.sql
   deploy/14_encrypt_integration_credentials.sql
   deploy/15_security_audit_telegram_identity.sql
   deploy/16_domain_foundation.sql
   deploy/17_server_tasks_durable_jobs.sql
   deploy/18_orchestrator_control_plane.sql
   deploy/19_project_brain.sql
   deploy/20_content_v3.sql
   deploy/21_publication_fleet.sql
   deploy/22_attribution_economics.sql
   deploy/23_telegram_dashboard_reporting.sql
   deploy/24_white_pilot_canaries.sql
   deploy/25_expansion_saas_hardening.sql
   deploy/26_orchestrator_integration_spine.sql
   ```

   `09_seed_kb_entries.sql` and other seed scripts are not part of the schema
   migration and must not be counted as E2 evidence. Use `psql` with
   `ON_ERROR_STOP=1`; capture SHA-256, start/end time and result for every SQL
   file. Migrations 19–25 are schema dependencies already present in the
   accepted repository; keep their runtime flags false. Applying their
   schemas does not authorize Completion Phase C2.
9. Reapply migration 26 once to prove idempotency.
10. Verify migration state:
   - C1 functions exist;
   - `campaigns.budget_currency` and `action_proposals.currency` are bounded
     `VARCHAR(12)`;
   - anonymous/authenticated direct mutation grants are absent;
   - service role retains required RPC execution grants;
   - all C1 tables have expected RLS/policies.
11. Build the accepted API image and the default Dashboard bundle with Vite
    flags still false. Run `npm run check:bff-bundle`.
12. Start only the isolated Redis, API and nginx dark path. Do not start
    publication, content, attribution, Project Brain or Telegram workers.
13. Check:

    ```text
    GET https://<staging-hostname>/api/v1/health/live -> 200
    GET https://<staging-hostname>/api/v1/health/ready without auth -> 401
    protected C1 routes while flags are false -> 404
    ```

14. Call protected readiness with a signed staging HMAC request. Expected
    dependency states: `supabase=ok`, `redis=ok`; no raw errors or credentials.
15. Run the RLS catalog checks from `docs/runbooks/rls-rollout.md` against the
    staging project. Stop if any application table lacks RLS or browser roles
    have unexpected direct grants.
16. Observe logs for at least ten minutes. Confirm no secret values, cookies,
    database URLs or provider tokens appear.
17. Stop and request a separate owner decision before enabling the ordered C1
    gates or creating E2 test users/data.

## 8. Rollback before E2

Runtime rollback is preferred:

1. Keep every feature flag false.
2. Stop nginx/API/worker traffic; leave the isolated database and encrypted
   evidence intact.
3. Restore the previous recorded image/archive digest if an application
   artifact was changed.
4. Re-run liveness and disabled-route checks.
5. Use `deploy/26_orchestrator_integration_spine.rollback.sql` only while the
   staging database is empty and only after its guards pass.
6. If a rollback guard refuses, do not truncate data to bypass it. Preserve
   the schema and perform a forward fix/reconciliation.
7. Restore the encrypted baseline only into a separate empty recovery
   database; never restore over production.

## 9. Final Telegram stage after working HTTPS

This stage is mandatory before E2 can be completed, but it must remain last.

- [ ] Confirm browser C1 scenarios and HTTPS/webhook endpoint are stable.
- [ ] Create a new bot through `@BotFather` with a staging-only name/username.
- [ ] Store the token directly as
  `C1_STAGING_TELEGRAM_BOT_TOKEN`; never paste it into chat.
- [ ] Generate a 32+ character URL-safe webhook secret and store it as
  `C1_STAGING_TELEGRAM_WEBHOOK_SECRET`.
- [ ] Add only test Telegram identities to the staging Supabase project.
- [ ] Register exactly:
  `https://<staging-hostname>/api/v1/telegram/webhook`.
- [ ] Supply the same webhook secret as Telegram's secret-token header.
- [ ] Verify an absent/wrong secret returns `401`.
- [ ] Enable `TELEGRAM_V2` only for the bounded Telegram/parity scenarios.
- [ ] Execute browser/Telegram parity, replay, responder-unavailable, restart,
  retry/DLQ and emergency-pause scenarios with one E2 run ID.
- [ ] Export sanitized evidence before deleting test data.
- [ ] Set `TELEGRAM_V2=false`, delete the webhook, revoke the bot token if the
  environment is destroyed, and remove only E2-prefixed Redis/test rows.

Phase C1 E2 is `DEFERRED BY OWNER` and remains unpassed until all ten scenarios
have real staging evidence. This checklist does not authorize Phase C2, the next
Core slice, merge, or production deployment.

## Official references

- [GitHub deployments and environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)
- [GitHub deployment environment syntax](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/deploy-to-environment)
- [GitHub workflow trigger behavior](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows)
- [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/)
- [Supabase API keys](https://supabase.com/docs/guides/getting-started/api-keys)
- [Supabase PostgreSQL connections](https://supabase.com/docs/guides/database/connecting-to-postgres)
- [Redis Cloud TLS](https://redis.io/docs/latest/operate/rc/security/database-security/tls-ssl/)
- [Let's Encrypt port 80 guidance](https://letsencrypt.org/docs/allow-port-80/)
