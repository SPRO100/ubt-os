# Market runbook

Status: repository evidence only (E1), behind `DOMAIN_V2`.

## Scope

Adding or retiring a market (a geo/language/timezone scope within a
project) — `markets` (`deploy/16_domain_foundation.sql`).

## Prerequisites

- `DOMAIN_V2=true`.
- The project the market belongs to must already exist (`project.md`).
- `service_role` credentials or the equivalent RLS-respecting path — unlike
  projects and workspaces, no `create_market_v2`-style RPC wrapper exists
  in this repository yet; a market row is written directly (see
  `_insert_project_market_campaign` in `tests/test_white_pilot_migration.py`
  for the exact shape a real insert needs: `workspace_id`, `project_id`,
  `name`, `geo_country_codes`, `languages`, `timezone`, `local_policy`,
  `status`).

## Procedure

1. Insert into `markets` scoped to the target `workspace_id`/`project_id`,
   with `status='active'`.
2. `UNIQUE (project_id, name)` prevents a duplicate market name inside one
   project; `UNIQUE (id, workspace_id)` plus the composite foreign keys
   from campaigns/tracking links back to `markets` prevent a market from
   ever being referenced across a workspace boundary.

## Verification

- The market appears in reads scoped to its own project (e.g. the White
  Pilot fixtures already exercise this join chain end to end for two
  independent markets under two independent projects — see
  `tests/test_white_pilot_migration.py`).
- A caller outside the market's workspace cannot read or write it (RLS,
  proven by the migration's own integration tests).

## Rollback

- Retire a market by setting `status` away from `'active'` — the schema
  has no documented hard-delete path for a market with any dependent
  campaign or tracking link, and this repository has no test proving what
  happens to those dependents if one were attempted. Treat deletion as
  unsupported until that is designed, not merely untried.
- Reactivating is the same procedure in reverse: set `status='active'`
  again. No history of a market's own prior configuration is kept
  separately from the row itself, unlike a project's policy versions — a
  market's past field values are not recoverable once overwritten.
