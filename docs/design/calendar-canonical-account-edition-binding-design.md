# Calendar Canonical Account Edition Binding Design

Status: DESIGN-ONLY — no implementation in this PR

## Problem and current facts

The publication calendar currently has two different identity concepts:

* `publication_schedule_editions.account_edition_id` is stored by migration 34 and
  is emitted by `read_publication_calendar_v7` as `account_edition_ref`.
  The field is a raw UUID supplied when an edition override is created. The
  calendar migration validates that the referenced row is an `account_editions`
  row in the same workspace/project, but it does not join the row to the
  canonical Fleet identity registry.
* Migration 36 introduced `account_edition_bindings`, whose canonical identity
  is `(workspace_id, project_id, account_id, account_edition_id)` and whose
  `account_edition_id` is the real `account_editions.id`. It has RLS, active-row
  uniqueness, versioning, and owner-approved bind/unbind RPCs.

Therefore `account_edition_ref` is legacy/unvalidated as a Fleet-to-Edition
relationship. A calendar client must not present it as a confirmed canonical
binding, and must never fall back to `account_reference`.

## Canonical association contract

The canonical association for a calendar edition row is the active migration 36
binding with all four scope keys equal:

```text
calendar.workspace_id = binding.workspace_id
calendar.project_id   = binding.project_id
calendar.account_id   = binding.account_id
calendar.account_edition_id = binding.account_edition_id
```

Only `publication_schedule_editions` rows can expose an edition binding. A
project-wide master schedule has no `account_id` or Account Edition and must
return `account_edition_binding: unavailable` with reason `not_applicable`.
An edition override may return `available` only when an active binding row is
found. No active row returns `partial` (the override exists, but identity is
unresolved), with reason `canonical_binding_missing`. A failed or unavailable
binding read returns `unavailable` with the server-owned reason; it must not be
converted into an empty or successful relationship.

The read model should add a typed object alongside the existing raw field during
reconciliation:

```json
{
  "account_edition_binding": {
    "status": "available | partial | unavailable | not_applicable",
    "binding_id": "uuid|null",
    "account_id": "uuid|null",
    "account_edition_id": "uuid|null",
    "version": 1,
    "provenance": "account_edition_bindings",
    "reason": "string|null"
  }
}
```

The existing `account_edition_ref` remains temporarily available for backward
compatibility but is explicitly labelled legacy and is not evidence of the
canonical association. New UI and clients must consume only the typed object.

## Owner confirmation and mutations

There is no implicit promotion of a calendar row. The owner confirms identity by
using the existing project-scoped migration 36 bind operation for the Fleet
account and canonical `account_editions.id`. Calendar does not invent a second
binding mutation and does not bind by `account_reference`.

If a future calendar-specific convenience action is needed, it must delegate to
the same registry operation and require:

* workspace and project scope checks before any write;
* owner (or a stricter already-defined role) authorization;
* account and edition foreign-key scope checks;
* an `Idempotency-Key` and a request fingerprint;
* `expected_version` optimistic concurrency and row locking;
* append-only audit with actor, action and occurred_at;
* fail-closed 401/403/404/409/422 mapping.

Unbinding changes the registry state to `unbound`; it never edits or deletes a
calendar history row. A calendar override whose binding becomes unresolved is
shown as `partial`, not silently reassigned.

## RLS, isolation and data boundaries

The calendar read RPC remains project-scoped and must join the binding table on
both workspace and project, then account and Account Edition. RLS and the
existing `require_workspace_role`/`require_project_scope` guards remain in force.
Cross-project and cross-workspace joins must return a guarded denial (normally
404) rather than an empty binding. Audit rows inherit the same scope and actor
rules. No `account_reference`, account name, or unscoped UUID lookup may be used
as a fallback key.

## Migration and reconciliation strategy

The first implementation should be additive only:

1. Extend the calendar read RPC/typed response with the binding object.
2. Reconcile each existing edition override explicitly against
   `account_edition_bindings` using all scope keys.
3. Mark rows with no matching active binding `partial/canonical_binding_missing`.
4. Keep the raw legacy field until all consumers migrate.

No automatic backfill, bulk inference, or matching by `account_reference` is
allowed. If a schema change is required, it must have a preflight asserting the
calendar and migration 36 foundations, an additive migration, and a guarded
rollback that refuses to remove columns or history once canonical references
exist. Removal of the legacy field is a separate owner-approved milestone after
reconciliation evidence.

## Consequences for read models

* Calendar list/detail returns the server-owned `version` already present on
  each entry and the typed binding status; clients never synthesize either.
* Account Fleet can show the same binding row from `account_edition_bindings`.
  Calendar must not create a competing Fleet registry or mutate Fleet state.
* A missing binding is an honest partial/unavailable state. It is not a reason to
  display a published, scheduled, or otherwise confirmed Account Edition link.
* Calendar lifecycle remains unchanged: `scheduled` is not `published`, and a
  published state still requires a trusted `confirmed_platform_post_id` receipt.

## Test plan

Repository-only tests should cover:

* matching binding returns `available` with canonical ID, binding ID, version and
  provenance;
* project-wide master returns `not_applicable`;
* missing active binding returns `partial/canonical_binding_missing`;
* binding service failure returns typed `unavailable` and never empty/success;
* cross-project and cross-workspace joins are denied;
* `account_reference` and legacy `account_edition_ref` cannot satisfy a binding;
* owner bind/unbind, non-owner denial, replay, stale version and append-only
  audit remain unchanged;
* calendar list/detail preserve entry version and legacy field compatibility;
* no calendar row can become `published` without the trusted receipt path;
* additive migration and guarded rollback static checks.

PostgreSQL 16 RLS, migration and rollback execution is runtime evidence and
remains BLOCKED until an isolated database is available. Provider, worker,
platform posting, Telegram, credentials and staging are outside this design.
