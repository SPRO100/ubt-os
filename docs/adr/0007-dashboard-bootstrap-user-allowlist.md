# ADR 0007: Dashboard bootstrap user allowlist

- Status: proposed for staged rollout
- Date: 2026-07-26
- Base commit: `e927d9a`
- Configuration: `DASHBOARD_ALLOWED_USER_IDS`

## Context

The dashboard BFF verifies Supabase access tokens, but authentication alone is
not authorization. Before this decision, every valid user in the configured
Supabase project could create a dashboard session and reach control-plane
actions. Workspace memberships and roles belong to Phase 2 and do not yet
exist.

Phase 1 still requires a closed control plane. Email addresses are mutable and
must not be used as the authorization key.

## Decision

Add a server-side comma-separated allowlist of stable Supabase Auth user IDs:

`DASHBOARD_ALLOWED_USER_IDS=<uuid-1>,<uuid-2>`

In strict auth mode, enabling `DASHBOARD_BFF_ENABLED` without a non-empty
allowlist fails application startup. Entries are trimmed, deduplicated, bounded
to 200 characters, and limited to a conservative identifier character set.
The value is never returned to the browser.

Authorization is applied:

- after password sign-in and before cookies are set;
- after refresh and before rotated cookies are set;
- after every access-token verification used by session, Agents, health,
  environment, and n8n BFF routes.

An authenticated user outside the allowlist receives the generic
`403 dashboard_access_denied`. A token created during a denied sign-in or
refresh is revoked best-effort and is never placed in a browser cookie.

An empty allowlist is permitted only with `SECURITY_STRICT_AUTH=false` for
local development. The dependency also denies an empty allowlist defensively
if strict mode is ever constructed outside the validated settings loader.

## Rollout

1. Read the intended operator's immutable user ID from Supabase Auth.
2. Set `DASHBOARD_ALLOWED_USER_IDS` in the API gateway secret environment
   before enabling the dashboard BFF.
3. Deploy with the BFF disabled and confirm settings parse successfully.
4. Enable server BFF and verify:
   - an allowlisted user can login, refresh, and execute a harmless dry run;
   - a valid non-allowlisted test user receives 403 and no cookies;
   - removing a user from the allowlist blocks the next request and refresh.
5. Publish the BFF client only after those checks pass.

Changes to the allowlist require an API process restart because settings are
loaded at startup.

## Rollback

To return to the legacy dashboard, publish the
`VITE_DASHBOARD_BFF_ENABLED=false` artifact first and then disable the server
BFF. Do not clear the allowlist while strict BFF remains enabled: startup will
fail closed by design.

If an operator ID was entered incorrectly, add the correct ID and restart the
API. Do not temporarily allow by email and do not disable strict auth.

## Follow-up

This is a bootstrap authorization boundary, not the final tenancy model.
Phase 2 replaces it with persisted workspace membership, roles, capability
checks, and cross-workspace isolation tests. The allowlist remains as an
additional emergency control-plane gate until that migration proves parity.
