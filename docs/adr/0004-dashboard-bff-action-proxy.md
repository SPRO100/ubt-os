# ADR 0004: Allowlisted dashboard BFF action proxy

- Status: proposed for staged rollout
- Date: 2026-07-26
- Base commit: `aa31de2`
- Feature flag: `DASHBOARD_BFF_ENABLED`

## Context

ADR 0003 added a Supabase-backed, server-verified dashboard session, but the
current React client still sends the shared `AGENTS_API_TOKEN` from browser
`localStorage` directly to the legacy server. Removing that token before a
server-side replacement exists would break agent runs, media operations,
orchestrator chat, account imports, and cascade-delete previews.

An unrestricted reverse proxy would replace a leaked browser credential with
an authenticated SSRF/path-confusion surface. A cookie session alone also
does not make browser mutations safe from cross-site requests or retries.

## Decision

Add one compatibility endpoint:

`POST /api/v1/dashboard/actions/{action}`

The `action` path parameter is a closed enum. Each enum value maps inside the
gateway to one hard-coded legacy path:

| BFF action | Legacy path |
|---|---|
| `agents-run` | `/agents/run` |
| `accounts-parse-file` | `/accounts/parse-file` |
| `accounts-delete-cascade` | `/accounts/delete-cascade` |
| `video-delete` | `/video/delete` |
| `video-uniqualize` | `/video/uniqualize` |
| `orchestrator-chat` | `/orchestrator/chat` |
| `run-pipeline` | `/run/pipeline` |
| `run-nutra` | `/run/nutra` |
| `run-ubt` | `/run/ubt` |
| `tts` | `/tts` |
| `caption` | `/caption` |

The browser cannot supply a URL, host, port, query string, or raw legacy
path. Unknown action names fail Pydantic validation before the compatibility
adapter runs.

Every call requires:

1. `NEW_API_ENABLED=true`;
2. `DASHBOARD_BFF_ENABLED=true`;
3. a Supabase access token in the host-only `ubt_access` cookie;
4. successful verification through Supabase Auth;
5. an exact trusted `Origin`;
6. a valid `Idempotency-Key`.

Idempotency storage is scoped by action and verified Supabase user ID, so one
user cannot replay or receive another user's cached response. The gateway
adds the legacy `AGENTS_API_TOKEN` or HMAC signature on the server side and
never returns that credential to the browser.

The request contract wraps the original legacy JSON body in `payload`; the
response wraps the legacy JSON object in `result`. This makes the
compatibility boundary explicit and leaves room for typed first-class
endpoints to replace individual actions incrementally.

## Configuration invariants

When the dashboard BFF is enabled, the gateway must have either
`WEBHOOK_SECRET` or `AGENTS_API_TOKEN` for its internal legacy hop. Startup
fails closed if neither credential is configured.

The global gateway body limit remains 15 MiB because account file import sends
up to 10 MiB as base64. nginx keeps the existing 30 requests/minute per-IP
gateway limit and 180-second upstream timeout.

## Explicit non-goals

This increment does not:

- switch the React dashboard to cookie sessions;
- remove either browser `localStorage` key yet;
- proxy n8n REST calls;
- move direct Supabase CRUD behind the BFF;
- add workspace membership, capabilities, audit events, or RLS;
- remove or change any legacy endpoint.

Those changes remain independent rollout steps. The proxy is intentionally
inactive while `DASHBOARD_BFF_ENABLED=false`.

## Rollout

1. Deploy with `DASHBOARD_BFF_ENABLED=false`.
2. Verify TLS, explicit HTTPS origin configuration, Supabase Auth, Redis, and
   an internal legacy credential in staging.
3. Enable `NEW_API_ENABLED`, then `DASHBOARD_BFF_ENABLED`.
4. Exercise every allowlisted action with a staging user, including replay of
   the same idempotency key and rejection of an unknown action.
5. Confirm no shared legacy credential appears in responses, logs, browser
   storage, or the built frontend bundle.
6. Switch dashboard callers in a separate PR and retain the old client path
   behind its own rollout control until parity is demonstrated.

## Rollback

1. Keep the current dashboard client unchanged for this increment.
2. Set `DASHBOARD_BFF_ENABLED=false` to hide both session and action routes.
3. Revert the application image if necessary.
4. No database or data compensation is required.

## Consequences

- The gateway now has a narrow, testable bridge that can replace browser-held
  legacy credentials without exposing a general proxy.
- Supabase Auth verification is performed on each request until a bounded,
  revocation-aware cache exists.
- Existing legacy response shapes remain inside `result`; later API work can
  replace each action with a typed domain contract without a big-bang rewrite.
