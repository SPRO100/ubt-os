# Account Edition Canonical Identity Design

Status: **DESIGN-ONLY — repository evidence, no implementation**
Baseline: `codex/repository-first-core` at `b6b8d0f5cd09cb8350d9dbb4cee848ff0d122b15`

This document closes the identity gap between Account Fleet and Account
Edition. It does not add a column, migration, UI binding, provider call,
reconciliation job or runtime side effect.

## 1. Existing identity and scope

The current schemas establish these facts:

- `fleet_accounts.id` is the durable Account Fleet identifier. The row also
  carries `workspace_id` and `project_id`; `(id, workspace_id)` is a composite
  reference boundary. `account_health_events.account_id` references that row
  with the same workspace and project scope.
- `account_editions.id` is the durable Account Edition identifier. It is a
  UUID with `(id, workspace_id)` uniqueness and a project-scoped foreign key.
  Its current `account_reference` is free text used for edition uniqueness; it
  is not a foreign key to `fleet_accounts` and is not a canonical identity.
- `publication_schedule_editions` stores both `account_id` and
  `account_edition_id`, each with workspace/project foreign keys. Migration 34
  validates that each row belongs to the requested project, but the existing
  schema does not prove that the two IDs identify the same account.
- Calendar masters are project-wide by default (`subproject_id` nullable),
  while edition rows are account/edition-specific. `scheduled_at` is derived
  from the stored IANA timezone and local time; lifecycle state is independent
  of identity.
- Existing `workspace_id` and `project_id` columns, composite foreign keys,
  `assert_workspace_write_access_v2`, RLS policies and append-only
  `audit_events` are the governing security patterns.

Therefore the one canonical identifier for an Account Edition is **the
existing `account_editions.id` UUID**. `account_reference`, display name,
platform, external account ID and content hashes are attributes or lookup
evidence only; none may substitute for the UUID.

## 2. Canonical relationship

The future canonical relation is an explicit, project-scoped binding:

```text
AccountEditionBinding {
  workspace_id
  project_id
  account_edition_id  -> account_editions(id, workspace_id)
  account_id          -> fleet_accounts(id, workspace_id)
  status: active | superseded | revoked
  source: owner_reconciled | calendar_created | imported_pending_review
  reconciled_by
  reconciled_at
  audit_event_id
  version
}
```

The binding must enforce both composite foreign keys and the invariant that
the edition and fleet account have the same `(workspace_id, project_id)`. A
unique active binding per `account_edition_id` is the safe default: one Edition
belongs to one Account Fleet account. If a product decision later permits an
edition to target multiple accounts, that is a new owner-approved contract,
not an implicit relaxation of this design.

The current repository has no such binding table or direct FK. Until it is
created and reconciled, Account Fleet and Account Edition relations are
**unavailable**. Calendar rows that contain both IDs are not proof of a
canonical relationship; they are existing references requiring reconciliation.

## 3. Entity semantics

| Scope | Meaning | Valid identity |
| --- | --- | --- |
| Account-wide | Fleet health, safety, quota, platform/account lifecycle and health events | `fleet_accounts.id` plus workspace/project |
| Project-wide | Calendar master, project policy, content lineage and project aggregates | `project_id` plus workspace; no account/edition is inferred |
| Edition-specific | Account-adapted content, calendar override and edition lifecycle | `account_editions.id` plus an active canonical binding to `fleet_accounts.id` |

`account_reference` can be displayed as an unverified external label only. It
cannot be used for joins, ownership, publication targeting, health updates or
cross-project lookup. A missing binding is not an empty account list and not a
successful association: it is an explicit `unavailable`/`partial` condition.

## 4. Read-model consequences

### Account Fleet

Fleet list/detail may return `edition_binding` only when the canonical binding
exists, is active, and passes the same workspace/project predicates. Otherwise
the field is `{status: unavailable, reason: account_edition_binding_missing}`.
No edition is fabricated from `account_reference`.

### Publication Calendar

Calendar master remains project-wide. An override may be shown as
edition-specific only when its `account_edition_id` has an active binding to
the row's `account_id`. If either ID is absent, outside scope, revoked or
unreconciled, the read model returns `partial` with a typed identity reason;
it must not show a false account-targeted success. Existing `published` rules
still require a trusted platform receipt and `platform_post_id`; identity
resolution does not authorize execution.

### Audit and provenance

Every binding creation, replacement, revocation and reconciliation records an
append-only `audit_events` row with workspace, project, actor, occurred time,
source and old/new identifiers. Read models expose binding provenance and
freshness; they do not expose credentials, cookies or external account
secrets.

## 5. Migration and reconciliation strategy

No migration is included in this PR. A future additive migration may create a
binding relation (or an explicitly owner-approved equivalent) with:

1. composite workspace/project foreign keys to both existing tables;
2. active/superseded/revoked lifecycle, version and audit references;
3. unique active edition binding and indexes for project reads;
4. RLS enabled and forced, member read policy, owner/admin-controlled writes;
5. guarded rollback that refuses destructive removal when bindings or audit
   history exist.

Automatic backfill is forbidden. Existing calendar rows, legacy account rows,
`account_reference`, `legacy_account_id`, platform names and matching strings
must not be silently joined. Reconciliation is an explicit owner-facing
workflow:

1. list candidate rows within one workspace/project;
2. present the exact Fleet ID, Edition UUID, evidence and conflicts;
3. owner confirms or rejects a candidate;
4. write one idempotent binding and append its audit event;
5. re-read Fleet and Calendar models and mark unresolved candidates
   `pending_review`/`unavailable`.

No step logs in, calls a platform, publishes content, or changes external
accounts.

## 6. Security and fail-closed rules

- Authenticate the workspace role before any read or reconciliation.
- Require the project to belong to the requested workspace, then repeat both
  predicates in every binding query and both foreign-key checks in writes.
- Cross-project and cross-workspace IDs return denial/not-found without
  revealing whether the foreign row exists.
- Owner approval is required for new or changed canonical bindings; viewers
  and editors cannot create, approve or revoke them.
- RLS is mandatory on the future binding relation; service-role adapters must
  still receive explicit scope parameters.
- Missing audit writer, scope resolver, binding source or conflicting evidence
  yields `unavailable`, never an optimistic success.

## 7. States and rollback

- `ready`: active binding is present, scoped, current and auditable.
- `empty`: a valid scoped project has no Account Editions or no Fleet rows.
- `partial`: rows exist but one or more bindings are pending, revoked, stale or
  conflicted.
- `unavailable`: the binding relation/source, authorization boundary or
  required identity is absent; no association can be trusted.

Rollback removes only an empty, unapplied additive binding schema after a
guard verifies zero binding rows and no dependent audit history. If any real
binding exists, rollback stops and requires explicit reconciliation; it never
silently detaches Calendar or Fleet data.

## 8. Repository-only vs runtime boundary

Repository-only E1 can validate the typed binding contract, composite scope,
state mapping, no-string-join rule, audit payloads, idempotency and guarded
rollback statically/in unit tests. It cannot prove real RLS behavior without
PostgreSQL 16.

Runtime E2 requires an isolated PostgreSQL 16 deployment, real project rows,
RLS execution, reconciliation of existing Calendar rows and owner approval
flows. Runtime E3 additionally requires a real platform/provider only for
publication receipts; no provider is needed to establish identity itself.

## 9. Targeted test plan

1. `account_editions.id` is the only accepted canonical Edition identifier;
   `account_reference` never joins records.
2. Active binding requires matching workspace/project composite scope;
   cross-project and cross-workspace attempts fail closed.
3. Missing, revoked, stale and conflicting binding states map to
   unavailable/partial, never ready.
4. Fleet list/detail expose binding provenance only for an active binding.
5. Calendar master remains project-wide; edition override requires both IDs and
   a validated binding.
6. Owner-only create/revoke/replace, editor/viewer denial and idempotent replay.
7. Append-only audit contains actor, occurred_at, old/new IDs and source.
8. Legacy rows are not auto-backfilled; explicit reconciliation candidates are
   auditable and scoped.
9. Empty project, source outage, stale evidence and missing audit writer are
   honest unavailable/partial responses.
10. Migration  runtime checks, RLS policy checks and guarded rollback on
    PostgreSQL 16 when that environment exists.

No production code, migration, UI, provider, worker, credential, staging or
deploy is part of this design PR.
