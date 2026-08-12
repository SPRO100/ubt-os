# Account Fleet V4 Binding Plan

Status: **DESIGN-ONLY — NO PRODUCTION IMPLEMENTATION**

Unlike the three prior binding plans in this series, there is no single
design PR to cite here — the task asked to research the real, existing
Account Health / Account Safety / Risk / Account Edition contracts and
routes directly and not assume a model. Every claim below is cited from
source: `ubt_os/core/account_health.py`, `ubt_os/core/legacy_risk_parity.py`,
`ubt_os/core/publication_core.py`, `ubt_os/core/control_surfaces_core.py`,
`ubt_os/core/parity_matrix.py`, `ubt_os/api/routers/publication.py`,
`ubt_os/api/publication_contracts.py`, `deploy/21_publication_fleet.sql`,
`ubt_os/api/routers/dashboard_data.py`, and the two existing frontend
sections (`dashboard/src/v4/sections/AccountFleet.jsx`,
`dashboard/src/components/sections/Accounts.jsx`) — all read in full for
this plan. This document adds no UI, CSS, mock account, backend, or API
change.

## 1. There are three parallel account-data systems today, not one

This is the single most important finding for this plan, and it shapes
everything after it.

### 1a. Legacy pre-V4 dashboard (`Accounts.jsx`) — real, live, no health model

`dashboard/src/components/sections/Accounts.jsx` calls `fetchRows('accounts',
'select=id,platform,status,proxy,publer_profile_id,project_id,account_type,
warming_day,warming_phase,created_at...')` — a direct, already-live read
against the legacy `accounts` table (the same table `CLAUDE.md` describes:
`accounts.id` TEXT, `platform` tiktok/youtube/instagram/telegram/facebook/
pinterest, warmup columns from `10_patch_warmup_accounts.sql`). It is real
and currently serves the production pre-V4 dashboard. **It has no
health/safety/risk concept at all** — only a bare `status` string and
warmup-phase columns; no reasons, no freshness, no confidence. This is
**legacy relative to the V4 information model** this plan describes below,
though it is not a dead code path — it is the dashboard's current accounts
source of record for anyone not yet on the V4 shell.

### 1b. V4 `AccountFleet.jsx` — correctly modeled, structurally unreachable today

`dashboard/src/v4/sections/AccountFleet.jsx` is well-built and already
matches the health/safety/reasons vocabulary in section 3 below almost
exactly (`HEALTH_LABELS`/`SAFETY_LABELS`/`REASON_LABELS`, a `reasons[]` list
rendered as text next to each status, `data-health` for non-color
identification). It reads `canonical.fleet()` →
`GET /api/v1/workspaces/{workspace_id}/control-surfaces/fleet?project_id=...`
→ `fleet()` (`routers/control_surfaces.py`) → `fleet_view()`
(`control_surfaces_core.py`), which operates on an in-memory
`AccountFleet`/`AccountRecord` (`publication_core.py`).

**That route can never succeed in production today.** `fleet()` (and every
other `control-surfaces/*` read) looks up
`getattr(request.app.state, "control_surface_resolver", None)` and fails
closed (`authorized: false`, `control_surface_resolver_unavailable`) when it
is `None`. Grepping the entire repository, `control_surface_resolver` is
**only ever set in test fixtures** (`tests/test_r6_control_surfaces.py`,
`tests/test_r6_persistence.py`, `tests/test_control_surface_projection_api.py`,
`tests/test_workspace_emergency_pause.py`) — never in `ubt_os/api/app.py` or
any service wiring. So `AccountFleet.jsx`'s binding is correct code pointed
at a route that is structurally unavailable in the real deployed app, not
merely "not yet populated." This is distinct from ordinary "unavailable" —
it is guaranteed unavailable until a real resolver is wired, which is a
separate, larger repository-first milestone this plan does not scope.

### 1c. Publication Fleet v6 (`fleet_accounts`, real schema, write-only API)

`deploy/21_publication_fleet.sql` defines a full, real, typed schema:
`platform_connections`, `fleet_accounts`, `account_health_events`
(append-only, trigger-enforced), `calendar_slots`, `publication_jobs`,
`publication_attempts`, `platform_posts`, `post_metric_snapshots`, `alerts`.
`ubt_os/api/routers/publication.py` (read in full) exposes real, typed
mutations against this schema — `create_connection`, `update_connection`,
`create_account`, `record_health`, `reserve_slot`, `create_draft`, `approve`,
`retry`, `cancel` — all real, all gated by `require_publication_v6_enabled`
and `require_trusted_origin`, all requiring an `Idempotency-Key`.

**There is exactly one read route in this entire router: `get_publication`
(one publication job by id).** No route lists `fleet_accounts`, no route
lists `account_health_events`, no route lists `platform_connections`. The
richest, most complete account-health schema in the repository has **zero**
list-read HTTP exposure today. A future V4 Account Fleet section cannot bind
to this schema's real, typed fields (`risk_class`, `status`, `health_score`,
`consecutive_failures`, `last_error_code`, `account_health_events.reason_code`/
`reason_summary`/`details`) until a read endpoint exists — see the field map
in §8.

### 1d. Account Health Core (`account_health.py`) — real logic, zero wiring

`ubt_os/core/account_health.py` (`assess`/`apply_to_fleet`) and
`ubt_os/core/legacy_risk_parity.py` (`from_legacy_risk_level`/
`apply_legacy_risk_to_fleet`) are real, tested, provider-neutral decision
functions — described precisely by the repository's own
`ubt_os/core/parity_matrix.py`:

> `/run/account-check` … "a real, typed, deterministic assessment engine
> exists (`account_health.py`, PR #85/#86) and writes its verdict onto
> `AccountFleet`, but nothing exposes it as a callable route yet — there is
> no way to trigger a fresh assessment over HTTP the way the legacy route
> does, only to read whatever verdict was last written."
>
> `/risk/run` … "a pure, tested mapping from an already-computed legacy risk
> level (`safe`/`caution`/`high`/`stop`) onto the canonical health/safety
> pair now exists, but nothing wires it to the route yet — `/risk/run` still
> runs the legacy `RiskScorer` end to end and writes
> `accounts.publishing_enabled`/`max_posts_per_day` directly, never calling
> this mapping or `AccountFleet`."

Both are `PLANNED`/`PARTIAL` in the parity matrix, not done. This module is
the **correct source for the health/safety/reasons vocabulary** (§3–4) —
it is real, tested code — but it has no HTTP entry point of its own and no
connection today to the v6 schema in §1c or to any real platform signal
collector.

### Conclusion for this plan

The future V4 "Аккаунты" section's **vocabulary** (health/safety states,
reason codes, the `safe`/`caution`/`high`/`stop` risk mapping) should come
from §1d (`account_health.py`/`legacy_risk_parity.py`), because that is the
one already-correct, already-tested canonical decision layer. Its **data
source**, once one exists, should be the v6 schema in §1c
(`fleet_accounts`/`account_health_events`), because that is the only
project/workspace-scoped, durable, typed schema with the right shape
(`risk_class`, `health_score`, append-only health events with
`reason_code`/`reason_summary`). Neither is readable over HTTP today. The
existing V4 `AccountFleet.jsx` should **not be replaced or rewritten by this
plan** — its shape is already right; what it needs is a real resolver or a
new binding to §1c once a read endpoint exists, which is a
`backend-confirmation-required` decision, not a frontend one. The legacy
`Accounts.jsx` (§1a) is explicitly non-authoritative for this plan's
information model and is not touched.

## 2. Project-scoped account list and the Account Edition relationship

`FleetProjection`/`fleet_view()` is already project-scoped (`workspace_id`,
`project_id`, optional `subproject_id`), paginated (`AccountFleet.page()`,
`MAX_PAGE_SIZE = 1_000`, cursor-based), and authorization-checked before any
data is read (`identity.authenticated and identity.server_verified and
project_id in identity.project_ids`) — the same fail-closed convention every
other binding plan in this series has already documented.

**Account Edition** is a distinct concept from `fleet_accounts` — it is a
content-lineage stage (`content_production_core.py`,
`LineageStage.ACCOUNT_EDITION`; `account_editions` table), an artifact
derived *for* an account, not the account record itself. Media Operations
and Publication Calendar Core both already reference an
`account_edition_id`/`account_edition_ref` by UUID (confirmed in both of
those binding plans' field maps) without expanding it. **No endpoint reads
"all Account Editions for account X" today** (`grep` across
`api/routers/*.py` found only the uniqualize dispatch path deriving new
editions, never a list read). A future Account Fleet row can show an
account's *count* of associated editions only once such a read exists —
`backend-confirmation-required`.

## 3. Health / safety / risk / readiness vocabulary (real enums)

From `publication_core.py` (used by both `account_health.py` and
`legacy_risk_parity.py`, and already rendered correctly by
`AccountFleet.jsx`):

```text
AccountHealth:      healthy | degraded | paused | blocked
AccountSafetyState: normal | warmup | rate_limited | manual_review | paused
```

`HealthVerdict.publishable` (the closest existing concept to "readiness"; no
field literally named "readiness" exists anywhere in the repository) is
`health in {healthy, degraded} and safety is normal` — a derived boolean, not
a stored field. The v6 schema's closest analog is `reserve_calendar_slot_v6`'s
own gate: an account is schedulable only when `fleet_accounts.status IN
('active','warming','limited')` **and** its `platform_connections.
operational_status = 'connected'` **and** `maturity NOT IN
('DEGRADED','DISABLED')` — two real, independent gates (account status,
connection maturity/status), not one combined "readiness" field. A future UI
should show both gates distinctly once it can read them, not collapse them
into one word.

`safe`/`caution`/`high`/`stop` (the task's own vocabulary) is real —
`LegacyRiskLevel` in `legacy_risk_parity.py` — and maps onto the pair above
exactly as follows:

| `LegacyRiskLevel` | → `AccountHealth` | → `AccountSafetyState` |
|---|---|---|
| `safe` | `healthy` | `normal` |
| `caution` | `degraded` | `normal` |
| `high` | `degraded` | `rate_limited` |
| `stop` | `paused` | `paused` |

Both `account_health.assess` and `legacy_risk_parity.from_legacy_risk_level`
share one rule, worth stating explicitly for the UI: **a deliberate stop
outranks a routine sweep.** `PROTECTED_HEALTH = {blocked, paused}` and
`PROTECTED_SAFETY = {paused, manual_review}` — once an account is in one of
these states (set by a human or another agent), a fresh assessment reports
`reasons: ("deliberate_state_preserved",)` and leaves the state untouched
rather than silently reopening it. A future UI must render this as its own
distinguishable case ("deliberately stopped, preserved" vs. "currently
assessed as degraded") — `AccountFleet.jsx` already has the label for it
(`REASON_LABELS.deliberate_state_preserved`).

## 4. Status reasons, freshness, provenance

`HealthVerdict.reasons` (a tuple, never a single value) is the full real
reason vocabulary today: `all_signals_ok`, `deliberate_state_preserved`,
`explicitly_blocked`, `authentication_failing`, `authentication_expiring`,
`platform_standing_failing`, `proxy_unhealthy`, `engagement_collapsed`,
`engagement_falling`, `publish_failures`, `publish_failure_streak`,
`rate_limited`, `in_warmup`, and `unknown:<signal_name>` for any of
`authentication`/`platform_standing`/`proxy`/`engagement` the collector could
not reach (`AccountSignals.unknown()`). `legacy_risk_parity.py` adds
`legacy_risk_level:<level>` and `legacy_risk_factor:<factor>`. **Missing
evidence never improves a verdict** — an `unknown` signal degrades health,
it never defaults to healthy (`account_health.py`'s own stated rule).

Freshness/provenance for a *stored* verdict, once a read endpoint exists,
comes from `account_health_events` (§1c): `observed_at`, `event_type`
(`connection_check`/`token_lifecycle`/`platform_signal`/
`publication_success`/`publication_failure`/`manual_status`),
`previous_status`/`current_status`, `health_score`, `created_by_type`
(`user`/`worker`/`system`), `created_by_id`. The table is append-only
(trigger-enforced `prevent_publication_history_mutation_v6` — an `UPDATE`/
`DELETE` raises), so a future UI showing "why is this account degraded"
should render the **latest** event but can also show history honestly as an
immutable timeline, never a single mutable "current reason" that silently
overwrites its own past.

## 5. `safe` / `caution` / `high` / `stop` — never color alone

`AccountFleet.jsx` already gets this right today and the future section
should keep the same discipline: `data-health`/`data-safety` (or an
equivalent) for automated/non-visual identification, and the label text
itself (`HEALTH_LABELS`/`SAFETY_LABELS`/the risk-level table in §3) as the
actual conveyor of meaning — color, if used, stays decorative only, the same
WCAG 1.4.1 rule every other V4 section in this series already follows
(`StatusPill`/`StatePill` precedent in `MediaOperations.jsx`/
`ContentCalendar.jsx`). A `stop`-level account and a `blocked`-health account
are two different real states (§3's table) and must render as two different
labels, never the same red dot.

## 6. Empty / partial / unavailable states

Maps onto the existing `DataState`/`Envelope`/`StateBlock` machinery every
other V4 section already uses:

- **Today**: `AccountFleet.jsx`'s binding is honestly `unavailable` with
  reason `control_surface_resolver_unavailable` (or whatever
  `stateFromStatus` derives from the `authorized: false` body) — not a
  fabricated empty fleet. This is correct and must not change until a real
  resolver (or a new binding to §1c) exists.
- **A genuinely empty project fleet** (real read succeeds, zero accounts)
  is `empty`, distinguishable from the read itself failing — `FleetProjection`
  already carries this distinction structurally (`authorized` bool separate
  from an empty `accounts` tuple).
- **Partial**: `fleet_view()`'s pagination (`next_cursor`) is a real,
  already-modeled capped-list case — a future binding should surface
  `next_cursor` as a `partial` freshness note (mirroring
  `MediaOperations.jsx`'s "Список неполный (лимит: N)" convention), not
  silently truncate.
- **Publication Fleet v6 data** (§1c): honestly `unavailable` with a reason
  naming the missing read capability until a list endpoint exists — never an
  empty list implying "checked, none exist" when nothing has been checked at
  all.

## 7. What is forbidden before platform integration

None of the systems in §1 perform a real platform call, and this plan does
not authorize adding one. A future UI must not show, imply, or offer:

- **Login / authentication.** No account "connect" or "log in" flow —
  `platform_connections.credential_reference` is a vault-URI *reference*
  (`vault://…`), never a credential value, and no route in this repository
  performs an OAuth or login handshake with a platform.
- **Publication.** `publication_jobs`/`reserve_calendar_slot_v6`/
  `create_publication_draft_v6`/`approve_publication_v6` exist as typed,
  real mutations, but this plan is about the **account fleet's own
  health/status display**, not a publishing UI — no "publish now" or
  "schedule" control belongs on this section (that is Content & Calendar's
  scope, already covered by its own binding plan and implementation PRs).
- **Real platform limits.** `fleet_accounts.publish_daily_cap`/
  `min_interval_seconds` are the system's own configured policy values, not
  a platform-reported quota — never label them as "the platform's limit."
  No route reads a real platform-imposed rate limit anywhere in this
  repository today.
- **Device/browser data.** No table or contract anywhere in §1 carries a
  device fingerprint, browser user-agent, IP, or session artifact. None of
  that exists to bind to.
- **Telemetry.** `post_metric_snapshots`/`platform_posts` exist for
  *publication* metrics (Publication Fleet v6, a different concern), not
  account-level behavioral telemetry — this section shows account
  health/safety/risk, not engagement analytics (that is the existing
  `AccountFleet.jsx`'s own boundary too: no metrics table is referenced by
  it today).
- Any control-surface mutation (`record_health`, `create_account`, etc.) is
  a real, typed, idempotent write with an audit trail — a future control on
  this section (if ever built) must call it directly and re-read afterward,
  never optimistically flip a row's displayed health/safety locally, the
  same send-then-re-read discipline every implementation PR in this series
  has already established.

## 8. Field / endpoint map for the UI

| UI need | Status | Source |
|---|---|---|
| `GET .../control-surfaces/fleet` (project-scoped list, cursor pagination) | **Defined, real, currently bound by `AccountFleet.jsx`** — but structurally unreachable (no resolver wired outside tests) | `routers/control_surfaces.py`, `control_surfaces_core.py::fleet_view` |
| `AccountRecord` fields (`account_id`, `workspace_id`, `project_id`, `subproject_id`, `capabilities`, `health`, `safety`, `health_reasons`, `daily_quota`, `used_today`, `publishable`) | **Defined, real** | `publication_core.py` |
| `HealthVerdict`/reason vocabulary (§4) | **Defined, real**, zero HTTP wiring | `account_health.py`, `legacy_risk_parity.py` |
| `fleet_accounts` full field set (`risk_class`, `status`, `health_score`, `publish_daily_cap`, `min_interval_seconds`, `consecutive_failures`, `auto_pause_threshold`, `last_publication_at`, `last_error_code`/`last_error_at`) | Table real, **no list-read endpoint** | `deploy/21_publication_fleet.sql` |
| `account_health_events` (append-only reason/observed_at history) | Table real, **no read endpoint at all** | `deploy/21_publication_fleet.sql` |
| `platform_connections` (`operational_status`, `token_status`, `maturity`, `last_validated_at`, `last_error_code`/`summary`) | Table real, **no list-read endpoint** | `deploy/21_publication_fleet.sql` |
| `POST .../accounts/{account_id}/health` (`record_health`, `AccountHealthRequest`) | **Defined, real, write-only** — no corresponding read | `routers/publication.py`, `publication_contracts.py` |
| `POST .../accounts` (`create_account`, `FleetAccountRequest`) | **Defined, real, write-only** | `routers/publication.py` |
| `GET .../publications/{id}` (`get_publication`) | **Defined, real** — single publication job, not an account fleet read | `routers/publication.py` |
| A project-scoped list-read for `fleet_accounts`/`account_health_events`/`platform_connections` | Does not exist | **`backend-confirmation-required`** |
| Account Editions per account (count or list) | No list-read anywhere; only referenced by ID from other domains | **`backend-confirmation-required`** |
| A named "readiness" field | Does not exist; derived from `publishable` (Core) or the two-gate check in `reserve_calendar_slot_v6` (v6 schema) | **`backend-confirmation-required`** — which derivation the UI should use, or whether a real field should be added, is undecided |
| A real HTTP trigger for a fresh `account_health.assess` run | Does not exist (`parity_matrix.py`'s own note) | **`backend-confirmation-required`** |
| A real `/risk/run` → `legacy_risk_parity` wiring | Does not exist (still runs the legacy scorer end to end) | **`backend-confirmation-required`** |
| A real `control_surface_resolver` for `/control-surfaces/fleet` | Does not exist outside test fixtures | **`backend-confirmation-required`** |

## 9. Frontend acceptance / test plan for the next implementation PR

Once at least one real list-read exists (either a wired `control_surface_
resolver` for the existing `AccountFleet.jsx` binding, or a new read against
the v6 `fleet_accounts` schema — an explicit, owner-approved choice this plan
does not make), the minimum test set for the paired implementation PR:

1. Project/workspace scope reaches every read, and no request or list
   renders without it (the same pattern every prior binding plan's test
   section already requires).
2. Health/safety/risk render as the real enum values from §3, with the
   `safe`/`caution`/`high`/`stop` mapping (if surfaced) shown as the exact
   table in §3, never a re-derived or re-labeled tier invented client-side.
3. Every status is identifiable by text/attribute, not color alone
   (`data-health`/`data-safety` plus a visible label — `AccountFleet.jsx`'s
   existing pattern, pinned by a regression test the same way `StatusPill`
   tests already exist elsewhere).
4. `reasons[]` (or `account_health_events.reason_code`/`reason_summary` once
   readable) render as visible text next to the status they explain, with
   `unknown:<signal>` rendered distinctly from a real negative signal — an
   unassessed account must never look identical to a healthy one.
5. `deliberate_state_preserved` renders as its own distinguishable case
   (§3) — a regression test with a fixture in `PROTECTED_HEALTH`/
   `PROTECTED_SAFETY` confirms the UI shows "preserved by a deliberate
   decision," not a freshly computed verdict.
6. Honest empty (genuinely zero accounts in project scope) vs. `unavailable`
   (resolver/read failure) vs. `partial` (capped page, `next_cursor`
   present) — three distinguishable states, never conflated.
7. No control anywhere on this section performs a login, a publish, a
   platform-limit change, or exposes device/browser/telemetry data — a
   structural test scanning the rendered section for the absence of such
   controls, mirroring `MediaOperations.jsx`'s own "no `<video>`/`<audio>`/
   `<img>`, no publication calendar" regression test.
8. If any mutation is wired (e.g. `record_health`), it follows send-then-
   re-read with no optimistic local health flip, a fresh idempotency key per
   attempt, and an honest conflict/failure outcome distinguishable from
   success — the same pattern `ContentCalendar.jsx`'s lifecycle transitions
   already establish.
9. The legacy `Accounts.jsx` and its own tests continue to pass unmodified;
   nothing in the implementation PR touches it.
10. Full dashboard suite green, eslint clean, build + `check:v4-bundle`
    clean, CSS bundle hash unchanged (this plan and its paired
    implementation PR touch no CSS).
