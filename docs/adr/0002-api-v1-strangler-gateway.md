# ADR 0002: Versioned API v1 strangler gateway

- Status: proposed for staged rollout
- Date: 2026-07-25
- Stacked base: Phase 1 security foundation (`8375526`, draft PR #24)

## Context

The legacy `ThreadingHTTPServer` in `ubt_os/main.py` is the production
compatibility surface. The v3.0 specification requires all new public APIs
under `/api/v1`, typed request/response contracts, structured errors, trace
IDs, protected readiness/OpenAPI, bounded bodies, explicit CORS, and
idempotency for mutations. Replacing the legacy server in one step would make
rollback and contract comparison unsafe.

## Decision

Run a separate FastAPI process on internal port `8081` and route only
`/api/v1/*` to it through nginx. Existing unversioned paths remain routed to
the legacy process on `8080`.

The first surface is deliberately small:

| Route | Access | Execution |
|---|---|---|
| `GET /api/v1/health/live` | public, minimal | gateway process only |
| `GET /api/v1/health/ready` | authenticated | sanitized Supabase/Redis checks |
| `GET /api/v1/system/info` | authenticated | version and rollout flags |
| `GET /api/v1/openapi.json` | authenticated | generated contract |
| `POST /api/v1/orchestrator/chat` | authenticated + `Idempotency-Key` | typed adapter to fixed legacy upstream |

The gateway:

1. validates requests and responses with Pydantic;
2. returns a stable structured error envelope with a trace ID;
3. accepts the existing Bearer or HMAC authentication during compatibility;
4. uses a server-configured fixed legacy base URL and never accepts an
   upstream URL from a request;
5. reserves mutation keys in Redis before legacy execution and caches a
   successful response for safe replay;
6. fails closed before mutation when Redis is unavailable;
7. retains an ambiguous failed request reservation until TTL, because retrying
   after an upstream timeout could duplicate a legacy-side write;
8. keeps generated OpenAPI protected instead of exposing internal contracts
   anonymously.

This increment does not claim JWT identity, workspace context, capability
authorization, RLS enforcement, or browser-secret removal. Those require the
BFF/identity and additive tenancy migrations planned as later Phase 1 PRs.

## Data migration

None. Redis idempotency records are ephemeral keys with prefix
`ubt:idempotency:v1:`. Request keys are SHA-256 hashed before storage. The TTL
defaults to 24 hours and is clamped to at least the legacy timeout plus 60
seconds.

## Deployment topology

```text
client -> nginx:80 -> /api/v1/* -> FastAPI gateway:8081
                   -> legacy paths -> agents:8080

FastAPI gateway -> Redis (idempotency)
                -> Supabase/Redis (readiness)
                -> agents:8080 (compatibility adapter)
```

The gateway has no published host port in Docker Compose. nginx applies the
existing per-IP rate limit and a 15 MiB body limit. Application middleware
applies the configured exact byte limit again.

## Rollout

1. Deploy the image with `NEW_API_ENABLED=false`. Only liveness is reachable;
   protected v1 routes return a sanitized `404`.
2. Verify the `api` container healthcheck and direct internal liveness.
3. In staging, configure Redis, both legacy authentication values, and the
   exact CORS allowlist.
4. Set `NEW_API_ENABLED=true`; verify auth failures, readiness, protected
   OpenAPI, validation errors, trace IDs, and body limits.
5. Replay the same chat request with the same `Idempotency-Key`; verify the
   cached response and one legacy execution. Verify a different body with the
   same key returns `409`.
6. Canary only selected trusted server-side callers. Compare response
   contracts and error rates against the unversioned route.
7. Migrate callers one at a time. Do not remove or redirect the legacy route
   in this increment.

## Rollback

1. Set `NEW_API_ENABLED=false` to darken protected v1 routes immediately.
2. Point callers back to the unchanged unversioned legacy paths.
3. If needed, revert the application image/commit and remove the `api`
   container after callers are confirmed back on legacy.
4. Do not flush all Redis. Idempotency keys expire automatically and are
   namespaced; targeted removal is unnecessary for rollback.
5. No database rollback is required.

## Consequences

- The gateway and legacy processes temporarily run side by side.
- Chat latency includes one internal HTTP hop and Redis operations.
- A timed-out/ambiguous request key remains blocked until TTL; operators must
  reconcile the legacy result before deliberately choosing a new key.
- The current static browser Bearer token remains a compatibility mechanism,
  not the final browser security model.
