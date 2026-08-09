# Operator runbook

Status: repository evidence only (E1). An index of the day-to-day tools
that exist, not a tutorial for tools that do not.

## Scope

Routine tasks an operator (not a developer) performs against a running
deployment, and where to find the runbook or route for each.

## Vault and knowledge

- Obsidian vault: `POST /obsidian/write`, `POST /obsidian/append` (guarded
  against path traversal by `_safe_vault_path()`), `POST
  /run/obsidian-sync`. All three are `LEGACY_ONLY` in the parity matrix —
  operator tooling with no canonical successor planned.
- Legacy knowledge base search: `POST /knowledge/kb` (marked `PARTIAL` in
  the parity matrix as of the C11 audit — a real canonical successor,
  `ProjectBrainStore.search`, exists but searches a different table under
  a different taxonomy; the two are not interchangeable yet).
- Daily/weekly knowledge synthesis: `POST /knowledge/synthesize`.

## Accounts

- Import accounts from a file: `POST /accounts/parse-file` (txt/csv/zip).
- Remove an account and its dependents: `POST /accounts/delete-cascade`
  with `dry_run=true` first — it counts affected `content_plans`/`videos`/
  `publications` before anything is deleted; only re-run with
  `dry_run=false` once that count has been reviewed.
- Account health: read via `GET` on the account fleet projection
  (`/control-surfaces/fleet`); a fresh assessment currently has no callable
  route (`account_health.assess`/`apply_to_fleet` exist but are not yet
  exposed — see the parity matrix's `/run/account-check` entry).

## Video/content lifecycle

- Uniqualize a ready video onto every other account in its project: `POST
  /video/uniqualize`.
- Delete a video and its whole copy branch: `POST /video/delete`, same
  `dry_run`-first discipline as account deletion.
- Expired copies clean themselves up hourly via `POST
  /video/cleanup-expired` (n8n cron) — no manual step needed under normal
  operation.

## Health and cutover state

- `GET /health/live` (public), `GET /health/check-all` /
  `GET /api/v1/health/ready` (protected).
- `GET /api/v1/health/integrations` and `GET /api/v1/health/capabilities`:
  declared integration maturity and per-capability availability — both
  report `declared: false` honestly rather than a false clean bill of
  health when nothing has been assessed yet.
- Current cutover distance: `ubt_os.core.parity_matrix.summary()` and
  `cutover_blockers()` — the count of legacy routes still unreconciled,
  and which ones.
- Reconciling a specific domain: `ubt_os.core.reconciliation_core.
  reconcile(domain, legacy_snapshot, canonical_snapshot)` — read-only,
  produces a dry-run report naming exactly which keys disagree and how; see
  `reconciliation.md` for how a snapshot pair is assembled.

## Environment and secret names

`ubt_os.core.env_inventory` keeps two explicit name-only surfaces:
`referenced_env_names()` covers Python application reads, while
`operational_env_names()` covers Compose interpolation, deployment scripts and
GitHub workflow `vars`/`secrets` references. `operational_env_inventory()`
returns both sets and their union. It never reads or prints values. Staging
names such as `C1_STAGING_*` are GitHub Environment inputs, not production
`.env.template` values; their presence in the inventory does not mean staging
exists or is configured.

## Emergency

See `incident.md` for the pause/resume mechanisms — do not improvise a
pause path outside the two documented there.

## Rollback

This is an index, not a procedure of its own — rollback for each task lives
in the runbook that task belongs to, not here:

- Vault/knowledge tasks: no canonical rollback exists for the `LEGACY_ONLY`
  vault routes; `/knowledge/kb`'s rollback is `project.md`'s and
  `reconciliation.md`'s territory once a canonical replacement is actually
  live.
- Account/video tasks: every destructive route here (`/accounts/
  delete-cascade`, `/video/delete`) is `dry_run`-first by the route's own
  design — the rollback is not running the destructive call until the
  dry-run count has been reviewed, since neither operation is otherwise
  reversible once it runs.
- Health/cutover-state reads: nothing here writes anything, so there is
  nothing to roll back.
- Emergency actions: `incident.md`'s own Rollback section.
