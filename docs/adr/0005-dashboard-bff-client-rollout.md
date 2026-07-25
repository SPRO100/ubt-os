# ADR 0005: Feature-flagged dashboard BFF client rollout

- Status: proposed for staged rollout
- Date: 2026-07-26
- Base commit: `b20cba1`
- Client flag: `VITE_DASHBOARD_BFF_ENABLED`
- Server flag: `DASHBOARD_BFF_ENABLED`

## Context

ADR 0003 introduced the Supabase session boundary and ADR 0004 introduced a
closed, idempotent compatibility bridge for dashboard actions. The React
dashboard still used the legacy Agents bearer token from `localStorage`, with
several direct calls in `Accounts.jsx` bypassing the shared API module.

Switching every browser call and enabling RLS simultaneously would make
rollback difficult. The dashboard also needs authenticated health and
environment-presence reads before it can stop sending the legacy bearer.

## Decision

Add a compile-time dashboard rollout flag:

`VITE_DASHBOARD_BFF_ENABLED=false`

When disabled, the existing client remains active. When enabled:

- `AuthGate` verifies `/api/v1/auth/session` before rendering the application;
- anonymous users receive an accessible email/password login form;
- login, refresh, logout, health, environment, and actions send
  `credentials: include`;
- agent and legacy action calls use
  `/api/v1/dashboard/actions/{allowlisted-action}`;
- every mutation receives a browser-generated `Idempotency-Key`;
- a 401 triggers one refresh attempt and one retry with the same idempotency
  key;
- failed refresh emits `ubt:session-expired`, returning the UI to login;
- `Accounts.jsx` uses the shared API module rather than direct legacy fetches;
- the user email and logout control appear in the top bar.

The gateway adds two read-only cookie-authenticated routes:

- `GET /api/v1/dashboard/health`;
- `GET /api/v1/dashboard/environment`.

The health response contains only normalized Supabase/Redis state. The
environment response contains only boolean presence bits for
`ANTHROPIC_API_KEY`, `HIGGSFIELD_API_KEY`, `PUBLER_API_KEY`, and
`ELEVENLABS_API_KEY`. The fixed legacy adapter filters all other keys.

## Bundle security contract

`npm run check:bff-bundle` builds with `.env.bff` and fails if the generated
JavaScript contains `agents_api_token` or `AGENTS_API_TOKEN`. GitHub Actions
runs this check on every push and pull request.

This proves the BFF production artifact cannot read or prompt for the shared
Agents credential even while the source retains the disabled legacy branch
for rollback.

## Explicit non-goals

This increment does not:

- enable either server or client BFF flag in production;
- move direct Supabase CRUD behind the BFF;
- add or enable RLS;
- remove the n8n API key from browser storage;
- add workspace membership or capability authorization;
- remove legacy endpoints or the disabled legacy client branch.

Direct Supabase and n8n migration remain separate changes with their own
parity and rollback controls.

## Rollout

1. Deploy the gateway and dashboard source while both flags remain disabled.
2. Verify TLS, Redis idempotency, Supabase Auth, and the internal legacy
   credential in staging.
3. Set server `NEW_API_ENABLED=true` and `DASHBOARD_BFF_ENABLED=true`.
4. Build the staging dashboard with `npm run build:bff`.
5. Test login, refresh, logout, health, environment, every allowlisted action,
   session expiry, and action replay.
6. Confirm the browser has no `agents_api_token`, no Agents Authorization
   header, and no provider token visible to JavaScript.
7. Only then publish the BFF artifact to the production canary.

The checked-in `dashboard-static` artifact remains built with the default
disabled client flag in this increment. This avoids activating the client
before production server flags and TLS are known to be ready.

## Rollback

1. Restore the default dashboard build (`npm run build`) and publish it to
   `dashboard-static`.
2. Set `DASHBOARD_BFF_ENABLED=false` if the server boundary must also be
   disabled.
3. Existing legacy endpoints and their client branch remain intact.
4. No database or data compensation is required.

## Consequences

- The BFF path can now be exercised end-to-end without placing the Agents
  credential in the production bundle.
- Client and server flags must be rolled out in the documented order.
- Direct database and n8n traffic are now the remaining browser-secret/RLS
  blockers and are intentionally visible as follow-up work.
