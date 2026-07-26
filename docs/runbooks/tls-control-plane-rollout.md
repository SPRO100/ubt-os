# TLS and control-plane rollout

This runbook prepares a server once DNS and a host exist. Nothing in the
repository merge itself provisions DNS, changes a firewall, issues a public
certificate, or deploys production.

## 1. Host and DNS preflight

- Point one dedicated hostname to the server.
- Restrict SSH to trusted administration addresses.
- Allow inbound TCP 80 and 443.
- Deny public 3000, 4000, 5432, 5678, 6379, 8080, and 8081.
- Ensure outbound HTTPS and DNS work for ACME and providers.
- Ensure the n8n container is attached to `ubt-os_default` and has no public
  `0.0.0.0:5678` binding.

Verify listening sockets:

```bash
sudo ss -lntp
docker ps --format 'table {{.Names}}\t{{.Ports}}'
```

Do not continue if a control-plane port is published.

## 2. Production environment

Copy `deploy/production.env.example` to the host secret-managed `.env`, replace
the hostname, and add the omitted secrets. Do not commit `.env`.

For the first HTTPS rollout:

```dotenv
TLS_HSTS_ENABLED=false
TLS_HSTS_MAX_AGE=0
```

Load the trusted host environment for scripts:

```bash
set -a
. ./.env
set +a
```

Build and retain the dashboard artifacts before certificate issuance:

```bash
bash scripts/publish-dashboard-bff.sh
```

## 3. Issue the first certificate

Confirm DNS resolves to this host and port 80 is free or occupied only by the
old nginx container:

```bash
export TLS_ADMIN_EMAIL='ops@example.com'
bash scripts/bootstrap-tls.sh
```

The script temporarily stops compose nginx, starts an ACME-only HTTP
container, requests the certificate, and starts the production TLS edge. If
issuance fails, it attempts to restart the previous nginx container.

Never enable HSTS during this step.

## 4. Preflight and deploy

```bash
bash scripts/tls-preflight.sh
bash scripts/deploy-all.sh
```

Expected public behavior:

```bash
curl -fsSI "http://${UBT_DOMAIN}/api/v1/health/live"
curl -fsSI "https://${UBT_DOMAIN}/api/v1/health/live"
curl -fsSI "https://${UBT_DOMAIN}/n8n-api/"
```

- HTTP returns `308` to the configured hostname.
- HTTPS liveness returns `200`.
- `/n8n-api/` returns `404`.
- direct legacy control routes return `403` from an Internet address.
- no response exposes server/provider error details.

Inspect the certificate and protocol externally:

```bash
openssl s_client -connect "${UBT_DOMAIN}:443" \
  -servername "${UBT_DOMAIN}" </dev/null
```

Run an independent TLS scanner before HSTS.

## 5. BFF smoke test

With an allowlisted user:

- login, refresh, logout, and login again;
- verify cookies are Secure, HttpOnly, and SameSite=Strict;
- load all dashboard sections;
- exercise one disposable account and project lifecycle;
- list/toggle an allowlisted n8n workflow through BFF;
- verify unknown routes, missing Origin, and missing session fail closed;
- verify the production JavaScript has no bundle-guard marker.

Review gateway and nginx logs by trace ID without printing cookies or tokens.

## 6. Renewal proof

Run:

```bash
bash scripts/renew-tls.sh
```

Install it as a root-owned systemd timer or equivalent scheduler. Alert on
failure and certificate lifetime below seven days. Record one successful
renewal/dry-run before enabling HSTS.

## 7. Enable HSTS

In a separate change window, set:

```dotenv
TLS_HSTS_ENABLED=true
TLS_HSTS_MAX_AGE=31536000
```

Then:

```bash
bash scripts/tls-preflight.sh
docker compose up -d --force-recreate api nginx
curl -fsSI "https://${UBT_DOMAIN}/api/v1/health/live"
```

The response must contain `Strict-Transport-Security: max-age=31536000`.
Do not add `includeSubDomains` or preload until every subdomain is proven HTTPS.

## 8. Dashboard rollback

Keep TLS and the service boundary in place:

```bash
export CONFIRM_DASHBOARD_ROLLBACK='restore-legacy-dashboard'
bash scripts/rollback-dashboard-bff.sh
unset CONFIRM_DASHBOARD_ROLLBACK
```

If RLS is active, the legacy dashboard's direct database paths remain denied;
use the RLS rollback runbook only when accepting that explicit security
regression.

## 9. TLS rollback limitation

Before positive HSTS activation, revert to the previous known-good TLS
configuration and certificate. After browsers cache HSTS, HTTP-only rollback
cannot be relied upon until max-age expires. Keep certificate renewal and the
HTTPS edge operational even when rolling back application code.
