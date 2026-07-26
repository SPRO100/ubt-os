# ADR 0011: TLS edge and closed production control plane

- Status: proposed for staged rollout
- Date: 2026-07-26
- Base commit: `fe0bcd5`
- Scope: production ingress, dashboard artifact, and published host ports

## Context

The legacy deployment listened only on HTTP port 80, published LiteLLM on
port 4000, exposed a browser-to-n8n compatibility proxy, and automatically
deployed the default non-BFF dashboard after every dashboard change. The
comments also documented direct n8n administration on port 5678.

That topology conflicts with the Phase 1 requirements:

- Secure/HttpOnly dashboard cookies require HTTPS;
- HSTS must be enabled only after TLS has been verified;
- browser secrets and direct n8n/PostgREST control paths must not be in the
  production artifact;
- API, Agents, n8n, LiteLLM, Redis, and PostgreSQL belong on private networks;
- deployment must not silently choose the legacy rollback build.

There is currently no connected production server, DNS name, certificate, or
firewall available to this repository task. The change therefore creates a
fail-closed, reproducible deployment contract without claiming that production
TLS has already been activated.

## Decision

### TLS edge

Production compose uses `deploy/nginx-tls.conf.template`. It requires
`UBT_DOMAIN`, publishes only 80/443, serves ACME challenges on HTTP, redirects
all other HTTP requests to the fixed HTTPS hostname, and terminates TLS
1.2/1.3 on 443.

The edge adds:

- staged `Strict-Transport-Security`;
- CSP with `frame-ancestors 'none'`, no objects, and same-origin scripts;
- `X-Frame-Options: DENY`;
- `X-Content-Type-Options: nosniff`;
- `Referrer-Policy: no-referrer`;
- a restrictive Permissions Policy;
- bounded request sizes and tighter login throttling;
- Secure/HttpOnly/SameSite cookie flags.

The API middleware emits the same defensive headers. It emits HSTS only when
`TLS_HSTS_ENABLED=true`.

Initial TLS rollout uses:

```text
TLS_HSTS_ENABLED=false
TLS_HSTS_MAX_AGE=0
```

After certificate, redirect, subresource, and renewal checks pass, both become:

```text
TLS_HSTS_ENABLED=true
TLS_HSTS_MAX_AGE=31536000
```

The preflight rejects inconsistent values.

### Closed control plane

LiteLLM changes from a host `ports` binding to internal `expose`. API remains
internal on 8081. The production edge returns 404 for `/n8n-api/`. Direct
legacy routes are retained for compatibility but allowed only from loopback
and the Docker private address range; Internet clients are denied.

The historical `deploy/nginx.conf` and legacy deploy scripts remain in the
repository as rollback references. Production compose does not mount them.
An externally managed n8n container must remove its public 5678 binding and
join the private compose network before the gate is green.

### Production dashboard

Deployment always runs tests plus `npm run check:bff-bundle`, publishes
`dist-bff` to the ignored runtime directory, and retains the previous or
tracked legacy artifact in a separate rollback directory. The production
compose mount points only to that runtime directory.

The GitHub deployment workflow is manual, requires the exact confirmation
string, targets the protected `production` environment, and no longer deploys
on every push.

## Certificate lifecycle

`scripts/bootstrap-tls.sh` uses an ACME webroot container and stores
Let's Encrypt state under ignored `certbot/`. It restores the previous nginx
container if certificate issuance fails. `scripts/renew-tls.sh` renews through
the live ACME path, validates nginx config, and reloads nginx.

`scripts/tls-preflight.sh` requires:

- all production auth/BFF/RLS flags;
- secure cookies;
- a valid hostname;
- a matching certificate with at least seven days remaining;
- consistent staged/enabled HSTS settings;
- a valid compose model.

## Rollout

Follow `docs/runbooks/tls-control-plane-rollout.md`. The sequence is:

1. DNS and firewall preflight;
2. remove public control-plane port bindings;
3. publish and verify the BFF artifact;
4. issue the certificate with HSTS disabled;
5. start the TLS edge and smoke-test all BFF flows;
6. verify renewal;
7. enable one-year HSTS in a separate change window.

## Rollback

Do not roll back TLS merely to restore the legacy dashboard. Use
`scripts/rollback-dashboard-bff.sh`; it swaps the retained artifact behind the
same HTTPS edge.

Before HSTS enablement, the edge can be reverted to the previous known-good
TLS commit and certificate. Once clients cache a positive HSTS max-age, an
HTTP-only rollback is not immediate or reliable. This is why HSTS activation
is a separate post-verification gate.
