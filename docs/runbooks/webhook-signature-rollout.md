# Signed webhook rollout and rollback

This runbook enables replay-safe HMAC without removing legacy workflows.

## Preconditions

- `api` and `agents` use the same `WEBHOOK_SECRET` and Redis instance.
- Host/container clocks are synchronized.
- `WEBHOOK_MAX_CLOCK_SKEW_SECONDS=300`.
- `WEBHOOK_REPLAY_TTL_SECONDS=660` or a larger value.
- `WEBHOOK_SIGNATURE_V2=false` for the initial deployment.
- The Bearer token is restricted to the internal control plane.

Run:

```bash
bash scripts/webhook-signature-preflight.sh
```

## Producer contract

Serialize the request body once. Compute the signature over those exact bytes,
the uppercase method, and the exact path/query that will be sent. Generate a
fresh nonce for every attempt, including retries.

For a local canary, keep the body in a permission-restricted temporary file
and generate headers without putting the secret in command arguments:

```bash
body_file="$(mktemp)"
chmod 600 "${body_file}"
printf '%s' '{"vertical_id":"project-1","message":"health canary"}' \
  >"${body_file}"
python -m ubt_os.cli.webhook_sign \
  --method POST \
  --target /api/v1/orchestrator/chat \
  <"${body_file}"
rm -f -- "${body_file}"
```

The command prints only the three non-secret headers. The caller must send the
same bytes from the file. Do not reserialize the JSON after signing.

## Staged canary

1. Deploy while `WEBHOOK_SIGNATURE_V2=false`.
2. Send one low-risk signed request with a unique `Idempotency-Key`.
3. Send the identical request with the identical three signature headers.
4. Confirm the first response is normal and the second is:

```json
{"error":{"code":"webhook_replay_detected"}}
```

5. Stop if the first call returns:
   - `401`: secret, method, target, bytes, timestamp, or nonce mismatch;
   - `503`: Redis replay protection is unavailable;
   - `409` on the first call: the nonce/header set was already used.

## Producer migration

The gateway-to-legacy compatibility adapter automatically switches to signed
requests when `WEBHOOK_SIGNATURE_V2=true`.

Existing n8n workflows currently use the internal Bearer credential. Keep that
path during this rollout; do not replace it with raw-body HMAC. When a workflow
is migrated to HMAC, it must construct one immutable body string, sign that
string using the contract above, and send the same string unchanged. Test each
workflow inactive or against a canary route before activation.

## Enforce signed HMAC

After signed canaries pass and raw-body HMAC traffic is zero:

```bash
export WEBHOOK_SIGNATURE_V2=true
export REQUIRE_WEBHOOK_SIGNATURE_V2=true
bash scripts/webhook-signature-preflight.sh
docker compose up -d --force-recreate api agents
```

Confirm liveness, a Bearer-authenticated internal request, a fresh signed
request, and rejection of both a repeated signed request and a raw-body HMAC.

## Rollback

```bash
export WEBHOOK_SIGNATURE_V2=false
unset REQUIRE_WEBHOOK_SIGNATURE_V2
docker compose up -d --force-recreate api agents
```

This immediately restores legacy raw-body HMAC acceptance and retains Bearer
and signed requests. No schema or Redis cleanup is needed; replay keys expire
automatically.
