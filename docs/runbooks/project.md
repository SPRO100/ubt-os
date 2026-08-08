# Project runbook

Status: repository evidence only (E1), behind `DOMAIN_V2` (default `false`).

## Scope

Creating a canonical project (and the workspace it belongs to, if new), and
changing its policy without losing the history of what the policy used to
be.

## Prerequisites

- `DOMAIN_V2=true` and its dependencies (`NEW_API_ENABLED`,
  `DASHBOARD_BFF_ENABLED`) already enabled — see
  `ubt_os/core/flag_graph.py`'s `rollout_plan()` for the required order.
- A caller authenticated through the dashboard BFF session boundary with
  the `owner` or `admin` workspace role.

## Procedure

1. If the workspace does not already exist: `create_workspace_v2` (a
   Postgres RPC, `deploy/16_domain_foundation.sql`).
2. `create_project_v2` with the workspace id, an initial policy id/version
   id, and the project's slug/name/description/goal.
3. Project policy changes go through `policy_versions`
   (`deploy/16_domain_foundation.sql`) — a new row, never an edit. The
   table is protected by a `prevent_policy_version_mutation()` trigger that
   raises on any `UPDATE`/`DELETE`; a policy change is always a new,
   higher-numbered version, and every prior version stays queryable.

## Verification

- The dashboard's project list (or `GET
  /api/v1/workspaces/{id}/control-surfaces/projection`) shows the new
  project scoped to the correct workspace.
- A cross-workspace read of the same project is refused, not silently
  empty — confirm via the composite foreign keys the domain foundation
  migration adds, which prevent a project from ever resolving under the
  wrong workspace.

## Rollback

- **Policy**: activate the previous `policy_versions` row. Because the
  table is immutable and append-only, "rolling back" a policy change is
  always "point the project at an earlier version," never "undo" — the
  version that turned out to be wrong is not deleted, only superseded.
- **Project**: this repository has no documented cascade-delete path for a
  canonical project (unlike the legacy `/accounts/delete-cascade` route,
  which is explicitly `LEGACY_ONLY` operator tooling). Deactivating via a
  status change, not deletion, is the only rollback this runbook can
  currently point to; a true delete path is unbuilt and out of E1 scope.
