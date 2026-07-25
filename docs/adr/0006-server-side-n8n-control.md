# ADR 0006: Server-side n8n dashboard control

- Status: proposed for staged rollout
- Date: 2026-07-26
- Base commit: `0fc67c7`
- Client/server gate: dashboard BFF flags from ADR 0005

## Context

The legacy Pipeline screen asks an operator for an n8n API key, stores it in
`localStorage`, and sends it through the public `/n8n-api/` reverse proxy.
This violates the Phase 1 rule that API keys remain server-side. It also keeps
the n8n control plane reachable from the dashboard origin.

n8n is an optional integration layer, not canonical business state. An n8n
outage must degrade the Pipeline status view without taking down dashboard
authentication or the Agents API.

## Decision

The gateway owns an optional server-side n8n adapter configured by:

- `N8N_API_BASE_URL` (default `http://n8n:5678/api/v1`);
- `N8N_API_KEY`;
- `N8N_API_TIMEOUT_SECONDS` (default 10 seconds).

The dashboard BFF exposes only:

- `GET /api/v1/dashboard/n8n/workflows`;
- `POST /api/v1/dashboard/n8n/workflows/{workflow_id}/activate`;
- `POST /api/v1/dashboard/n8n/workflows/{workflow_id}/deactivate`.

All routes require a verified dashboard session. Mutations additionally require
the exact trusted `Origin` and `Idempotency-Key`. Workflow IDs accept only
letters, numbers, `_`, and `-`; an arbitrary n8n path or operation cannot be
proxied.

The adapter sends `X-N8N-API-KEY` only on the internal server-to-server hop.
List responses are reduced to `id`, `name`, and `active`; nodes, credentials,
settings, tags, and other upstream fields are discarded. Provider errors and
invalid responses become sanitized API problems and never include upstream
bodies or the key.

In the BFF build, Pipeline:

- loads and toggles workflows through the cookie-authenticated gateway;
- never reads `n8n_api_key`;
- never renders the API-key form or direct n8n admin links;
- shows n8n failures as an optional integration error.

The production bundle check rejects `n8n_api_key`, `N8N_API_KEY`, and
`X-N8N-API-KEY` in addition to the legacy Agents markers.

## Rollout

1. Revoke the n8n key that was previously entered into any browser.
2. Create a replacement key and store it only in the server secret store as
   `N8N_API_KEY`.
3. Verify the API container can resolve `N8N_API_BASE_URL`; do not expose port
   5678 publicly for this path.
4. Deploy server code with the dashboard BFF client still disabled.
5. Enable the server BFF and smoke-test list, activate, deactivate, retry, and
   n8n-unavailable behavior over TLS.
6. Publish the BFF dashboard artifact and verify browser requests contain
   cookies and idempotency keys but no n8n header or storage key.
7. Remove any historical `n8n_api_key` values from operator browser storage.
8. After an agreed parity window, close `/n8n-api/` and firewall direct n8n
   control-plane access in a separate change.

## Rollback

The existing `/n8n-api/` nginx location and legacy client branch remain
available while parity is measured. To roll back:

1. publish the default `VITE_DASHBOARD_BFF_ENABLED=false` artifact;
2. if required, issue a short-lived replacement n8n key for the legacy client;
3. disable `DASHBOARD_BFF_ENABLED` only after the legacy UI is restored;
4. revoke the temporary browser key when the incident is over.

Do not reuse the server-only key in a browser. Missing n8n configuration is a
`503 n8n_not_configured` for these optional routes and does not block the rest
of the dashboard.

## Deferred removal

This change does not delete the legacy client, the `/n8n-api/` nginx location,
or direct port-5678 operational access. Removing them before a validated
rollback window would violate the strangler migration rule. Their removal is a
follow-up security gate after BFF parity is demonstrated.
