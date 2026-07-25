# ADR 0001: Phase 1 security foundation and strangler rollout

- Status: accepted for implementation
- Date: 2026-07-25
- Base commit: `3cd918a4ab6acdb9d7776a0f37328d77e001dfe4`

## Context

The legacy `ThreadingHTTPServer` owns all API routes. Several stateful and
diagnostic routes were public, missing credentials enabled an open development
mode, CORS defaulted to `*`, request bodies had no global bound, and internal
exception text could reach clients.

Phase 1 must improve these controls without rewriting or deleting the legacy
application. Later API, BFF, RLS, and encrypted-secret layers need independent
rollout and rollback controls.

## Decision

1. Keep the legacy server as the compatibility adapter.
2. Centralize route policy and environment parsing in `ubt_os/core/security.py`.
3. Make authentication fail closed by default.
4. Keep only `GET /health/live` public. It reports process liveness and does not
   inspect dependencies or environment variables.
5. Require existing HMAC or Bearer authentication for every other GET and POST
   route, including `/orchestrator/chat`, `/health/check-all`, `/health/env`,
   and `/metrics`.
6. Use an explicit CORS origin allowlist and reject wildcard CORS in strict
   mode.
7. Apply a configurable global request-body limit before parsing JSON.
8. Return a request ID and a generic message for unhandled server errors.
9. Preserve the legacy protocols so n8n and the dashboard can migrate without a
   big-bang cutover.

## Rollout flags

| Environment variable | Secure default | Purpose |
|---|---:|---|
| `SECURITY_STRICT_AUTH` | `true` | Default-deny when credentials are missing |
| `NEW_API_ENABLED` | `false` | Future `/api/v1` gateway |
| `DASHBOARD_BFF_ENABLED` | `false` | Future server-side dashboard session/BFF |
| `RLS_ENFORCED` | `false` | Future tenant RLS enforcement |
| `ENCRYPTED_TOKENS_V2` | `false` | Future encrypted integration-secret reads/writes |
| `TLS_HSTS_ENABLED` | `false` | Future HSTS activation after TLS verification |

`MAX_REQUEST_BODY_BYTES` defaults to 15 MiB. `CORS_ALLOW_ORIGINS` is a
comma-separated allowlist. The singular `CORS_ALLOW_ORIGIN` remains a temporary
read-only compatibility fallback.

## Migration impact

This increment has no database migration. It is deliberately deployable before
the production schema snapshot is available. Tenancy, audit, RLS, and secret
vault migrations will be additive and reviewed separately.

## Rollout

1. Configure `WEBHOOK_SECRET`, `AGENTS_API_TOKEN`, and
   `CORS_ALLOW_ORIGINS` in staging.
2. Update n8n to send the existing HMAC header and verify protected routes.
3. Configure the current dashboard token and verify chat, health, and
   environment-status requests.
4. Verify unauthenticated requests receive `401`, while `/health/live` remains
   `200`.
5. Deploy to a canary instance, monitor unauthorized counts and client errors,
   then roll out normally.

## Rollback

1. Prefer rolling back the application image/commit.
2. If credentials cannot be restored quickly, setting
   `SECURITY_STRICT_AUTH=false` temporarily restores the legacy no-credential
   behavior. This reduces security and must be time-boxed.
3. Do not expose diagnostic routes through nginx as a substitute for restoring
   credentials.
4. No schema rollback is required for this increment.

## Consequences

- Existing dashboard installations without `agents_api_token` will show API
  failures until the token is configured.
- The dashboard still stores legacy tokens in browser storage. Moving those
  secrets behind an authenticated BFF is the next Phase 1 increment.
- HMAC replay prevention, JWT/capability authorization, TLS/HSTS, RLS, and
  encrypted platform tokens remain separate changes.
