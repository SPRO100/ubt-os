# ADR 0013: Timestamped webhook signatures with Redis replay protection

- Status: Accepted
- Date: 2026-07-26
- Phase: 1 — Security P0

## Context

The legacy webhook authentication signs only the raw request body. A captured
request can therefore be replayed while its credential remains valid, and the
same signature can be sent to a different route that accepts the same body.
Existing n8n workflows and the emergency dashboard path must remain available
during a staged migration.

## Decision

The new request contract uses these headers:

- `X-Webhook-Signature: v1=<lowercase SHA-256 HMAC hex>`;
- `X-Webhook-Timestamp: <Unix seconds>`;
- `X-Webhook-Nonce: <16-128 URL-safe characters>`.

The HMAC input is the UTF-8 encoding of six newline-separated fields:

```text
v1
<timestamp>
<nonce>
<uppercase HTTP method>
<normalized path plus exact query string>
<lowercase SHA-256 hex of the exact body bytes>
```

Trailing path slashes are normalized consistently with route matching. Query
ordering and encoding are not changed. Producers must therefore sign the
exact request target and exact bytes they send.

After constant-time signature verification, the receiver hashes the
timestamp, nonce, and signature into a non-sensitive Redis key. It reserves
that key with one atomic `SET NX EX`. A duplicate returns `409`; unavailable
replay storage returns `503`. Signed requests never proceed without a
successful reservation.

The default clock window is 300 seconds. Replay TTL is at least twice that
window plus 60 seconds (660 seconds by default), which prevents a replay
accepted near opposite edges of the clock window.

`WEBHOOK_SIGNATURE_V2=false` accepts both the legacy raw-body HMAC and the new
contract. `WEBHOOK_SIGNATURE_V2=true` rejects raw-body HMAC. The existing
Bearer credential remains an independent rollback path; it is not described
as replay-safe and must stay limited to the closed control plane.

## Rollout

1. Deploy receivers and producers with the flag false.
2. Confirm Redis readiness and synchronized host clocks.
3. Exercise a signed canary, then repeat it and confirm `409`.
4. Enable signing for server-to-server producers.
5. Set `WEBHOOK_SIGNATURE_V2=true` only after raw-body HMAC traffic is zero.
6. Keep the Bearer path and legacy code during the parity window.

## Rollback

Set `WEBHOOK_SIGNATURE_V2=false` and restart `api` and `agents`. This restores
legacy raw-body HMAC without removing the signed path, Redis keys, or any
workflow. If Redis is degraded, Bearer-authenticated internal traffic remains
available while replay-safe HMAC correctly fails closed.

## Consequences

- Captured signed requests cannot be accepted twice inside or across the
  gateway and legacy server when they share Redis.
- Method, route, query, and body tampering invalidates the signature.
- Clock synchronization and Redis availability become explicit prerequisites
  for signed traffic.
- The protocol header says `v1`; the rollout flag says `V2` because it selects
  the second UBT OS webhook-auth implementation, not a wire-protocol version.
