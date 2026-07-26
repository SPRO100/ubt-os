# ADR 0016: Canonical tenant-aware domain foundation

- Status: Accepted
- Date: 2026-07-26
- Phase: 2 — Domain Foundation

## Context

Legacy `vertical_configs` currently acts as the dashboard's project list, but
it has no workspace tenant boundary, market/campaign hierarchy, source/offer
model, or immutable project policy. Replacing it in place would couple a
schema rewrite to every legacy agent, workflow, and dashboard screen.

The target model requires workspace ownership, members/roles, projects,
markets, campaigns, sources, offers, extensible monetization models, and
versioned policy. Every mutation must remain server-side, tenant-scoped,
idempotent, and audited.

## Decision

Migration 16 creates canonical Phase 2 tables beside all legacy tables:

- identity/tenancy: `roles`, `workspaces`, `workspace_members`,
  `workspace_settings`, `usage_quotas`, and workspace `feature_flags`;
- project hierarchy: `projects`, `markets`, `campaigns`, `sources`,
  `source_connections`, and `offers`;
- policy: `project_policies` plus immutable `policy_versions`;
- the required monetization catalog, including `CUSTOM`.

Every tenant child contains `workspace_id`. Composite foreign keys enforce
that project, market, source, offer, campaign, and policy relations cannot
cross workspaces even when a service credential is used incorrectly.

Authenticated database roles receive read-only RLS access to active
workspaces of which they are members. `anon` has no access. Writes remain
server-only through `service_role`, and the API repeats the membership check
before every operation. `owner`, `admin`, and `editor` can mutate; `viewer`
is read-only.

Workspace creation and project plus initial-policy creation use
transactional, service-only RPC functions. Policy amendments append a new
version under a row lock and atomically switch the active version. A trigger
rejects update or delete of version history. The policy document explicitly
models goals, KPI/conversions, platforms/accounts/formats, brand/persona and
claim rules, per-domain autonomy, budget envelope, expensive-action
threshold, publication/pause rules, reporting, research budget, external
tools, and prohibited actions.

The typed API is exposed under `/api/v1/workspaces/...` only when
`DOMAIN_V2=true`. It requires the existing BFF session, immutable bootstrap
user allowlist, trusted Origin for writes, an `Idempotency-Key`, workspace
role authorization, and security audit intent/result events.

`source_connections.credential_reference` may contain only an opaque
server-side reference. Provider secrets remain in the encrypted credential
store; domain JSON contracts reject secret-shaped keys.

## Compatibility

Canonical `projects` does not replace or dual-write `vertical_configs` in this
change. Existing agents, pipelines, and dashboard views continue using legacy
tables. A later parity migration may map legacy projects into canonical
projects under an explicit workspace; deletion or archival of legacy data
requires separate evidence and approval.

## Rollout

1. Create and verify an encrypted off-host database backup.
2. Apply migration 16 with its guarded wrapper.
3. Deploy the API with `DOMAIN_V2=false`.
4. Run the schema/catalog preflight.
5. Enable `DOMAIN_V2=true` for the API only.
6. Canary workspace, project, market, campaign, source, offer, and policy
   creation with disposable identities.
7. Verify owner/member/outsider isolation and immutable policy history.

See `docs/runbooks/domain-foundation-rollout.md`.

## Rollback

Set `DOMAIN_V2=false` and recreate the API. This immediately hides canonical
routes while preserving all canonical data and policy history. Legacy paths
are unchanged and remain available.

Schema compensation is allowed only before any workspace exists. The rollback
script fails closed once canonical workspace data has been created. Data is
never truncated to enable rollback.

## Consequences

- New domain work can target stable tenant-aware IDs without rewriting legacy.
- The database and API both enforce isolation.
- Policy history is immutable and can later be referenced by action
  executions without historical drift.
- Phase 2 server-side tasks and durable jobs remain a separate incremental
  slice on top of this foundation.
