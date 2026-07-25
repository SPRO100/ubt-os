# ADR 0003: Supabase-backed dashboard BFF session boundary

- Status: proposed for staged rollout
- Date: 2026-07-26
- Base commit: `e03def4`
- Feature flag: `DASHBOARD_BFF_ENABLED`

## Context

The dashboard currently has no user login and stores the shared
`AGENTS_API_TOKEN` and n8n API key in browser `localStorage`. It also performs
direct Supabase CRUD with a publishable key. Enabling default-deny RLS before
moving those calls behind an authenticated server boundary would immediately
break the existing dashboard.

Phase 1 requires Supabase JWT verification, server-side secrets, removal of
browser API keys, and tested RLS. These controls must be introduced in an
order that preserves rollback.

## Decision

Add a feature-flagged authentication boundary to the existing FastAPI gateway:

| Route | Purpose | CSRF control |
|---|---|---|
| `POST /api/v1/auth/login` | Exchange email/password with Supabase Auth | exact trusted `Origin` |
| `GET /api/v1/auth/session` | Return a server-verified user identity | read-only |
| `POST /api/v1/auth/refresh` | Rotate the Supabase refresh token | exact trusted `Origin` |
| `DELETE /api/v1/auth/session` | Revoke the provider session and clear cookies | exact trusted `Origin` |

The gateway stores the Supabase access and refresh tokens only in host-only,
`HttpOnly`, `Secure`, `SameSite=Strict` cookies. Token values are never
returned in an API response. Authentication and refresh responses are marked
`no-store` by the existing gateway middleware.

For every authenticated session read, the gateway calls
`GET /auth/v1/user` with the access token and the server-configured Supabase
publishable key. This verifies the JWT with Supabase Auth and supports both
legacy symmetric signing and newer asymmetric signing without placing the JWT
secret or service-role key in the application.

Password login has a separate nginx limit of 5 requests per minute per IP and
a 16 KiB body limit. Cookie mutations additionally require an exact match
against `CORS_ALLOW_ORIGINS`; missing, wildcard, and `null` origins fail
closed.

## Explicit non-goals

This increment does not:

- change dashboard JavaScript or remove the existing browser keys yet;
- proxy legacy agent/n8n calls through the BFF;
- create workspaces, members, roles, or capabilities;
- enable or migrate RLS;
- expose the service-role key to the auth adapter;
- enable the feature flag by default.

Those changes depend on this session boundary and remain separate PRs.

## Configuration invariants

When `DASHBOARD_BFF_ENABLED=true`:

1. `NEW_API_ENABLED=true` is required at request time;
2. `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` must be configured;
3. `CORS_ALLOW_ORIGINS` must contain only explicit HTTPS origins in strict
   mode and cannot contain `*`, paths, credentials, queries, or fragments;
4. `SESSION_COOKIE_SECURE=true` is mandatory while strict auth is enabled;
5. strict mode requires an HTTPS Supabase URL;
6. an `sb_secret_*` Supabase key is rejected.

`SUPABASE_SERVICE_KEY` remains available only to existing server-side database
services and is never used for user authentication.

## Data migration

None. Supabase Auth remains the identity source and no business tables are
created in this increment.

Workspace membership and RLS require additive migrations in a later PR. Before
those migrations are applied, the production schema must be backed up and the
dashboard read/write paths must be moved behind this BFF.

## Rollout

1. Keep both `NEW_API_ENABLED=false` and `DASHBOARD_BFF_ENABLED=false` after
   deploying the code.
2. Finish TLS and verify HTTPS end to end.
3. Configure the publishable key, explicit dashboard origin, and secure-cookie
   settings in staging.
4. Create/verify a staging Supabase Auth user.
5. Enable `NEW_API_ENABLED`, then `DASHBOARD_BFF_ENABLED` in staging.
6. Verify login, refresh rotation, provider-side user validation, logout,
   untrusted-origin rejection, rate limiting, and that response bodies/logs do
   not contain tokens.
7. Only after the dashboard proxy PR is complete, canary the new session flow
   for selected users.

## Rollback

1. Set `DASHBOARD_BFF_ENABLED=false`; auth routes return a sanitized `404`.
2. Keep the current legacy dashboard path unchanged until the later client
   migration has proven parity.
3. Revert the application image if necessary.
4. Clear `ubt_access` and `ubt_refresh` cookies in the browser or call logout
   before disabling the flag.
5. No schema compensation is required.

## Consequences

- Session verification adds one regional Supabase Auth request to authenticated
  BFF requests until a bounded revocation-aware cache is designed.
- This server-owned cookie model is intentionally suitable for the planned
  BFF, where browser JavaScript does not need direct access to provider tokens.
- Password-only login is the first compatibility flow. MFA, SSO, recovery,
  workspace membership, and capability authorization remain future increments.

## References

- [Supabase JWT verification](https://supabase.com/docs/guides/auth/jwts)
- [Supabase server-side auth](https://supabase.com/docs/guides/auth/server-side)
- [Supabase sessions](https://supabase.com/docs/guides/auth/sessions)
