# Phase 1 external security checklist

Phase 1 has two independent gates:

- **Repository gate:** green when every required control has executable test
  evidence and the complete CI pipeline passes.
- **Production gate:** green only after the deployed public endpoint,
  database boundary, retained frontend artifact, and encrypted backup have
  been checked from outside the production host.

The committed evidence manifest is
`docs/security/phase1-security-gate.json`. Validate it with:

```bash
python -m ubt_os.cli.phase1_security_gate
```

The manifest deliberately reports
`production_gate=pending_external_validation`. A repository merge cannot
prove firewall rules, public certificate state, production environment
values, or restore viability. Production pilots remain blocked until all
checks below are performed and attached to the deployment change record.

## External execution record

Record the domain, public IP, commit SHA, deployment timestamp, operator,
reviewer, and UTC timestamp for every probe. Never paste secrets, cookies,
tokens, database URLs, or raw audit rows into the record.

### EXT-01 — TLS and certificate

- Run an independent TLS scan against the public hostname.
- Confirm a trusted certificate chain, hostname match, TLS 1.2/1.3 only, and
  no expired certificate.
- Confirm HTTP redirects to the exact HTTPS hostname.
- After one successful renewal drill, enable HSTS and confirm
  `Strict-Transport-Security: max-age=31536000`.

Evidence: sanitized scan report, response headers, and renewal result.

### EXT-02 — Public ports and control plane

- Scan the public IP from a separate network.
- Confirm only the intended SSH policy plus ports 80/443 are reachable.
- Confirm 3000, 4000, 5432, 5678, 6379, 8080, and 8081 are closed.
- Confirm direct legacy control routes return `403` and `/n8n-api/` returns
  `404`.

Evidence: port scan and HTTP status summary.

### EXT-03 — Anonymous access

- With no API credential or cookie, confirm only liveness is public.
- Confirm readiness, OpenAPI, metrics, orchestrator, dashboard data, and all
  mutations fail closed.
- Using the Supabase `anon` role, confirm business, audit, and Telegram
  identity tables cannot be selected or mutated.

Evidence: endpoint/status matrix and database privilege probe.

### EXT-04 — Abuse limits

- Exceed the login limit from one test address and confirm throttling.
- Exceed the general API limit and confirm throttling without upstream side
  effects.
- Send bodies above the login and global limits and confirm rejection before
  parsing or side effects.

Evidence: rate/body test summary without credentials or payload PII.

### EXT-05 — Retained frontend artifact

- Scan the exact JavaScript files served in production.
- Confirm no service role, legacy Agents token, n8n key, webhook secret,
  audit/identity table access, or direct PostgREST marker exists.
- Confirm login cookies are Secure, HttpOnly, and SameSite=Strict.

Evidence: artifact hashes, bundle-guard output, and cookie attribute summary.

### EXT-06 — Encrypted backup restore

- Create the required encrypted off-host backup before migrations.
- Verify the SHA-256 manifest from the off-host copy.
- Restore into a separate empty database.
- Run representative row counts and BFF queries.
- Record measured recovery time and derived RPO/RTO.

Evidence: artifact identifiers, checksum result, restore duration, and
sanitized validation counts.

### EXT-07 — Signed webhook replay

- Send one valid timestamped signed request with a fresh nonce.
- Replay the exact signed request and confirm `409`.
- Confirm an expired timestamp, changed body, changed target, and malformed
  nonce return `401`.
- Confirm replay-store unavailability returns `503`.

Evidence: status matrix and trace IDs only.

### EXT-08 — Durable audit and Telegram identity

- Enable `SECURITY_AUDIT_V2` only after migration 15 and its preflight pass.
- Execute a disposable BFF mutation and confirm `requested` then `succeeded`.
- Replay its idempotency key and confirm no duplicate side effect or event.
- Confirm resource identifiers are pseudonymous and no raw key is stored.
- Confirm an unbound/revoked Telegram numeric user ID resolves to no identity
  and that no Telegram command endpoint is exposed.

Evidence: sanitized event counts/statuses and identity decision summary.

## Gate decision

The production gate becomes green only when every external check has:

- an explicit pass result;
- attached evidence;
- a UTC timestamp;
- an operator and independent reviewer;
- no unresolved high/critical finding.

Any failed or missing check keeps production pilots blocked. Use the linked
runbooks for remediation and rollback; do not edit the committed manifest to
claim environment-specific success.
