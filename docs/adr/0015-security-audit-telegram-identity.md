# ADR 0015: Durable security audit and Telegram identity foundation

- Status: Accepted
- Date: 2026-07-26
- Phase: 1 — Security P0

## Context

Structured application logs are useful operational evidence, but they are not
an append-only business audit trail and may be rotated independently of
PostgreSQL. The Phase 1 security baseline also requires an authenticated
Telegram identity boundary before a bot may execute commands. A Telegram
username is mutable and therefore cannot be used as authorization identity.

The current production migration strategy must remain additive: the dashboard
BFF and legacy server continue to coexist, and Phase 2 workspace membership
does not exist yet.

## Decision

Migration 15 adds two private server-only tables:

- `security_audit_events` stores sanitized, append-only intent and result
  events. A database trigger rejects `UPDATE` and `DELETE`;
- `telegram_identity_bindings` maps an immutable positive Telegram numeric
  user ID to an immutable Supabase Auth user UUID. Partial unique indexes
  enforce one active binding on either side while retaining revoked history.

Both tables use `ENABLE` and `FORCE RLS`. `PUBLIC`, `anon`, and
`authenticated` receive no privileges or policies. Only `service_role` can
read/insert audit events and read/insert/update identity bindings.

`SECURITY_AUDIT_V2=false` remains the default and emits the same sanitized
events to structured logs. When the flag is enabled, every privileged
dashboard BFF mutation records a durable `requested` event before its side
effect and a `succeeded` or best-effort `failed` event afterwards. The
idempotency result is stored before the required success event, so retrying
after an audit outage can complete the audit without repeating the business
operation.

Event keys are deterministic hashes of the operation, actor, idempotency
correlation, and outcome. The raw idempotency key is never persisted.
Resource IDs are also SHA-256 pseudonyms, preventing email-shaped account IDs
from entering the audit trail. Metadata uses a small scalar allowlist and
rejects secret-shaped keys.

The Telegram lookup service resolves only an exact active numeric-ID binding.
It is foundation, not a public bot endpoint: this change enables no Telegram
commands. A future Telegram handler must verify its signed webhook, resolve
the binding, and then enforce Phase 2 workspace membership and policy before
accepting a command. A binding alone never grants workspace access.

## Rollout

1. Create and verify an encrypted off-host database backup.
2. Apply migration 15 with the guarded wrapper.
3. Deploy the API with `SECURITY_AUDIT_V2=false`.
4. Run the schema preflight and a disposable BFF mutation canary.
5. Set `SECURITY_AUDIT_V2=true` on the API only and require the rollout gate.
6. Confirm intent/success events, pseudonymous resource IDs, idempotent replay,
   and absence of browser bundle markers.

The detailed procedure is in
`docs/runbooks/security-foundation-rollout.md`.

## Rollback

Set `SECURITY_AUDIT_V2=false` and recreate the API service. This restores the
structured-log compatibility sink without changing the schema or losing
history. Keep both tables for investigation and forward recovery.

Schema compensation is allowed only when both tables are empty. The rollback
SQL and wrapper fail closed if any audit event or identity binding exists.
Deleting retained history is never an automated rollback step.

## Consequences

- Privileged BFF writes fail closed if their required intent cannot be
  durably recorded while the flag is enabled.
- Audit replay is safe because the event key is idempotent on
  `event_key`, not on the generated row ID.
- Telegram identity is modeled before bot exposure, avoiding username-based
  authorization.
- Legacy code remains available for rollback; its retirement still requires
  demonstrated parity and a separate decision.
