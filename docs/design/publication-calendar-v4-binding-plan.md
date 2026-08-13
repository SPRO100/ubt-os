# Publication Calendar V4 Binding Plan

Status: **DESIGN-ONLY — NO PRODUCTION IMPLEMENTATION**
Sole source of calendar logic: PR #153 /
`docs/design/publication-calendar-domain-design.md` (`codex/publication-calendar-domain-design`,
merged into `codex/repository-first-core` at `fda5cb3`)

This document maps PR #153's provider-neutral publication-calendar contract to
a future **Content & Calendar** Dashboard V4 section. It adds no route,
schema, migration, worker, provider adapter, CSS, mock calendar, or Dashboard
component. Every field and endpoint below is either cited directly from PR
#153 or explicitly marked `backend-confirmation-required` — nothing here is
invented to fill a gap.

## 1. What already exists today (reconciliation)

Two calendar-shaped things already exist in the repository, and neither is
PR #153's contract:

- `dashboard/src/v4/sections/ContentPipeline.jsx` already renders a
  "Календарь публикаций" table bound to `canonical.calendar()`
  (`dashboard/src/v4/canonicalClient.js`), which calls
  `GET /api/v1/workspaces/{workspace_id}/control-surfaces/calendar?project_id=...`.
  That route is `control_surfaces_core.py`'s `calendar_view()` — the same
  join PR #153 §1 lists as an "existing Core source" (`CalendarSlot` +
  `PublicationRecord` + `ContentArtifact`, read-only). Its response shape is
  `{slots: [{slot_id, scheduled_at, account_id, platform, artifact_id,
  state}]}` — flat, no master/edition split, no timezone/DST fields, no
  approval, no media-operation link.
- `ubt_os/core/publication_core.py`'s `CalendarSlot`/`PublicationState` are
  the underlying Core types PR #153 §2.3 says remain "the implementation
  vocabulary" that a future mapper must translate from.

PR #153 §3 defines a **different, not-yet-implemented** endpoint —
`GET /api/v1/workspaces/{workspace_id}/projects/{project_id}/publication-calendar`
— with a materially richer contract (master schedule, Account Edition
copies/overrides, MSK display, approval, media-operation and publication
linkage, audit). Its URL shape (`/workspaces/{id}/projects/{id}/...`) already
matches the newer `mediaOperations`/`projectToday` route family in
`canonicalClient.js`, not the older `control-surfaces/*?project_id=` family
`calendar()` uses today.

Per this task's instruction, this plan targets **only** the PR #153 contract.
Whether the future Content & Calendar section replaces
`ContentPipeline.jsx`'s existing calendar card outright, or the two coexist
during a migration window, is an owner/backend decision this design-only plan
does not make: `backend-confirmation-required`.

## 2. Future section structure

Two cards, following the existing `Card`/`Envelope`/`StateBlock` pattern
(`dashboard/src/v4/ui.jsx`, `dashboard/src/v4/states.jsx`) — the same honesty
machinery `MediaOperations.jsx` and every other V4 section already use, no
new primitive:

- **Master Schedule** (wide list): one row per `MasterScheduleEntry` —
  `content_lineage_ref`, `desired_local_datetime` + IANA timezone,
  `policy_version`, `approval_ref` summary, and the count of
  `account_edition_overrides`.
- **Account Edition Schedule** (wide list, filterable by selected master
  entry): one row per `items[]` entry from PR #153 §3's read contract —
  `account_id`, `account_edition_ref`, effective local time, state, approval,
  media-operation link, publication link, audit.

Both are read-only in this plan. No create/approve/pause/resume/reschedule/
cancel control is designed here — PR #153 §3 explicitly does not authorize
implementing those mutations, so no decision-style control (the
`Decisions`/`Recommendation` approve-revise-reject pattern, or
`MediaOperations.jsx`'s create form) belongs in the next implementation PR's
scope. See §7.

## 3. Time display: MSK to the owner, IANA/DST preserved

- The section's primary displayed timestamp is `owner_moscow_datetime`
  (PR #153 §2.2, `Europe/Moscow`) — bound **verbatim from the server field**,
  never computed client-side from `scheduled_at_utc` + `timezone`. This
  matches the "send, then re-read" / no-client-side-authority discipline
  already used everywhere else in this codebase (`V4Root.jsx`'s
  `createMediaOperation`, `decideRecommendation`): the server owns the
  projection, the UI only renders it.
- Secondary/detail display: the entry's own `local_datetime` and `timezone`
  (e.g. the account's own IANA zone), so an operator can see both "when the
  owner sees it" and "when the account's audience sees it" without the UI
  doing timezone math.
- `dst_resolution` (`not_applicable|fold_0|fold_1|rejected`) renders as
  visible text, not an icon or color alone (WCAG 1.4.1, the same rule
  `MediaOperations.jsx`'s `StatusPill` already follows). `rejected` is an
  error condition — a nonexistent local time PR #153 §2.2 says must never be
  silently shifted — and must render with the same honesty as any other
  failure, not folded into a generic label.
- `scheduled_at_utc` is available for machine-readable use (e.g. `<time
  dateTime=...>`) but is not the primary human-facing value; MSK is.

## 4. State machine: planned / approved / scheduled / paused / published / failed

| `state` | Russian label (draft) | Notes for the UI |
|---|---|---|
| `planned` | Запланировано | No `approval` yet is expected and must render as "нет одобрения", not blank |
| `approved` | Одобрено | `approval.{approval_id,actor,occurred_at,policy_version}` must all be present when state is `approved` or later — if any is null, that is a contract violation to surface honestly (see below), not a rendering gap to paper over |
| `scheduled` | Запланировано к публикации | Same approval requirement as `approved` |
| `paused` | Приостановлено | Reachable from `planned`/`approved`/`scheduled` only; PR #153 §2.3 says resume out of `paused` requires "owner-authorized resume/review" — this plan designs no resume control (§2) |
| `published` | Опубликовано | **Must never render without `publication.platform_post_id` present and non-null** (PR #153 §2.3 and §4: "`published` requires a provider-confirmed normalized post ID... A remote request ID, local success response, fixture, or mock cannot satisfy it") |
| `failed` | Ошибка | Show alongside any available `media_operation.status`/error, same as `MediaOperations.jsx`'s per-item error rendering |

If the API ever returns `state: "published"` with `publication.platform_post_id`
absent, the UI's honest response is to treat that row as a data-integrity
anomaly, not to trust the label — render it through the same `unavailable`/
error path used elsewhere, never as a green success. Whether the backend
contract *can* even produce that combination is
`backend-confirmation-required` — PR #153 states the invariant but does not
say whether it is enforced at the read-model layer, the DB, or only by
convention.

PR #153's `items[].state` enum (§3) is exactly the six values above — it does
**not** include the provider/runtime substates `queued`, `processing`,
`pending_confirmation` that §2.3 says "must not be presented as published."
Those substates, when they need to be shown at all, come through the
already-defined `media_operation.status` field instead, which reuses the
existing PR #151 registry vocabulary `MediaOperations.jsx` already renders
(`queued|running|retry_wait|succeeded|failed|cancelled|unavailable`) — no new
status vocabulary needed here.

## 5. Approval and slot conflict

- **Approval** is fully defined for the read path: PR #153 §3's `approval`
  object (`approval_id`, `actor`, `occurred_at`, `policy_version`) renders as
  a summary line per entry, exactly as given — never inventing an actor or
  timestamp when the object is `null` (consistent with §4's "No actor or
  timestamp may be synthesized for a missing event").
- **Conflict is not part of the read-list item shape.** PR #153 §4 defines
  `calendar_conflict` as the typed error a **mutation** (`create-master`,
  `set-edition-override`, `reschedule`, ...) returns when slot uniqueness
  `(project, account, effective instant)` is violated — it is a write-path
  error shape, not a field on `GET .../publication-calendar`'s response
  items. Since this plan is read-only (§2, §7) and mutations are outside
  PR #153's authorized scope, there is nothing to bind a conflict indicator
  to on the list view today.
  - The exact shape of a **read-time** conflict signal (e.g. a `conflicts: []`
    field per item, or no read-time surfacing at all until an approve/
    reschedule mutation is attempted) is `backend-confirmation-required` —
    PR #153 does not define one.
  - The UI must not infer conflicts client-side by comparing
    `scheduled_at_utc`/`account_id` across rows itself. Slot uniqueness is a
    server invariant (§4); a client-side guess could disagree with the
    server's own effective-instant/policy computation and would misrepresent
    a real invariant as a UI opinion.
  - When mutations are designed and implemented in a later, separately
    authorized PR, `calendar_conflict` (carrying the conflicting entry
    reference) is already the typed error shape a future approve/schedule
    action's outcome banner should render — the same distinct,
    non-overlapping outcome pattern `MediaOperations.jsx`'s
    succeeded/duplicate/failed banners already establish.

## 6. Empty / partial / unavailable states

PR #153 §3's top-level `status` enum (`ready|empty|partial|unavailable`) maps
directly onto the existing `DataState` values in
`dashboard/src/v4/contracts.js` (`'ready'`, `'empty'`, `'partial'`,
`'unavailable'` are already exact string matches) — the future
`canonicalClient.js` method needs no new vocabulary, only the same
envelope-mapping pattern `mediaOperations()` already follows.

- `empty`: an authorized project genuinely has no entries in the requested
  window (PR #153 §3). Renders through `Envelope`/`StateBlock` exactly like
  `MediaOperations`'s empty registry — no fabricated row, no calendar grid
  standing in for "nothing scheduled."
- `partial`: PR #153 §3 requires partial to "include a machine-readable
  reason" — a **stricter** requirement than the existing `mediaOperations()`
  contract, whose partial state is inferred structurally from
  `freshness.complete === false` with no separate reason field. The future
  client method must map PR #153's partial reason into `envelope()`'s
  `reason` param (rendered as `StateBlock`'s `data-reason`), the same way
  every other `unavailable` mapping in `canonicalClient.js` already does.
- `unavailable`: PR #153's example JSON shows only `"unavailable": null` for
  the ready/empty/partial cases; the **shape of a populated `unavailable`
  value** (a bare string reason? an object with a code?) is not specified
  beyond prose ("authorization, source, or runtime-unavailable reasons").
  `backend-confirmation-required`.
- Bounded pagination (`limit`, max 500 per §3) means a full page is not
  automatically `partial` — only an incomplete/missing join is. The exact
  UI treatment of "more rows exist beyond `limit`" (a "load more" affordance
  vs. a static "showing the first N" note, matching `MediaOperations.jsx`'s
  existing "Список неполный (лимит: N)" line) is a UI choice for the
  implementation PR, not a new contract need.

## 7. What must not be shown before worker/platform integration

Directly from PR #153 §5 ("Honest availability boundary") and §7 (non-scope):

- No real post, platform capability, worker delivery, remote retry, provider
  rate limit, platform post ID, or real-time freshness can be proven
  repository-only — so the UI must not fabricate any of them: no optimistic
  "posting…" progress indicator tied to a worker that does not exist yet, no
  estimated time-to-publish countdown, no auto-refresh polling that implies
  live worker activity unless `freshness.as_of`/`complete` genuinely justify
  it.
- `publication.remote_request_id`/`platform_post_id`/`post_url` are rendered
  only when present and are never synthesized or guessed from a `scheduled`
  or `approved` state.
- No mutation control (approve, pause, resume, reschedule, cancel, or
  create-master/set-edition-override) belongs in the next implementation
  PR. PR #153 §3 is explicit that it "does not authorize implementing them,"
  and §7 excludes routes, workers, cron, platform adapters, and publishing
  from this design's scope entirely. The next implementation PR is
  **read-only**: it binds `GET .../publication-calendar` and renders it
  honestly; it adds no button whose click has a side effect.
- No calendar UI may present a capped/partial page, an `unavailable` read, or
  a repository-only test as evidence of a real publication — consistent with
  the governing spec's E1/E2/E3/E4 split (`docs/governance/
  repository-first-governing-spec.md`): this UI work can close E1 (repository
  evidence for the read model) and nothing above it.

## 8. Field/endpoint map for the UI

| UI need | PR #153 status | Source |
|---|---|---|
| Endpoint path | Defined | §3: `GET /api/v1/workspaces/{workspace_id}/projects/{project_id}/publication-calendar` |
| Query params (`from`, `to`, `subproject_id`, `account_id`, `limit`) | Defined | §3 |
| HTTP auth/transport binding (session cookie vs. bearer; whether it joins the closed `ROUTES` map in `canonicalClient.js` the same way `mediaOperations` does) | `backend-confirmation-required` | Not stated in #153 (Core/API-shape only, not transport) |
| `status` (`ready\|empty\|partial\|unavailable`) | Defined | §3 |
| `workspace_id`, `project_id` (top level) | Defined | §3 |
| `items[].entry_id`, `master_entry_id`, `account_id`, `account_edition_ref` | Defined | §3 |
| `items[].content_lineage.{artifact_id,stage,parent_id}` | Defined | §3 |
| `items[].state` | Defined (6-value enum) | §3, §2.3 |
| `items[].scheduled_at_utc`, `timezone`, `local_datetime`, `owner_moscow_datetime`, `dst_resolution` | Defined | §3, §2.2 |
| `items[].approval.{approval_id,actor,occurred_at,policy_version}` | Defined | §3, §2.3 |
| `items[].media_operation.{operation_id,status,updated_at}` | Defined (status reuses PR #151 vocabulary) | §3, PR #151 |
| `items[].publication.{remote_request_id,platform_post_id,post_url}` | Defined | §3 |
| `items[].audit.{created_at,updated_at,last_actor}` | Defined | §3 |
| `freshness.{as_of,complete}` | Defined | §3 |
| Populated `unavailable` value shape | `backend-confirmation-required` | §3 shows only the `null` case |
| Read-time slot-conflict signal on a list item | `backend-confirmation-required` | §4 defines `calendar_conflict` only as a mutation-error shape (see §5 above) |
| Partial-state machine-readable reason field name | `backend-confirmation-required` | §3 requires it exist but does not name the field |
| Mutation endpoints (`create-master`, `set-edition-override`, `approve`, `pause`, `resume`, `reschedule`, `cancel`) | Named but explicitly **not authorized** for implementation | §3 |
| Relationship to the existing `control-surfaces/calendar` route/card | `backend-confirmation-required` | Not addressed by #153; see §1 |

## 9. Frontend acceptance / test plan for the next implementation PR

Once the backend contract above is fully resolved (all
`backend-confirmation-required` rows closed) and a real, guarded
implementation PR adds the endpoint, the following is the minimum test set
for the paired Dashboard V4 implementation PR — mirroring the two-tier
(fixture-driven `CanonicalV4App.test.jsx` + client-mocked `V4Root.test.jsx`)
pattern already established for `MediaOperations.jsx`:

1. Renders the Master Schedule and Account Edition lists from real `items[]`
   data — type, state, approval, media-operation and publication fields
   shown as given, never fabricated.
2. `owner_moscow_datetime` is bound verbatim from the server field; no
   client-side timezone arithmetic is exercised or asserted anywhere in the
   component.
3. `dst_resolution: "rejected"` renders as visible text, distinguishable
   without relying on color (structural/text assertion, not a CSS check).
4. `published` never renders without a non-null `platform_post_id` present
   in the fixture; a fixture that sets `state: "published"` with a null
   `platform_post_id` is treated as the anomaly case once §4's decision
   lands (either rendered as an integrity failure, or excluded from this
   plan's UI scope entirely — resolved before writing this test).
5. `paused` items show no publish/approve affordance (there is none in this
   read-only scope to begin with — a regression test that no such control
   exists).
6. Approval is rendered only when the `approval` object is present; a
   `planned` item with `approval: null` shows an explicit "no approval yet"
   state, not blank space.
7. Honest `empty` (genuinely no entries in window), `partial` (with its
   reason once named), and `unavailable` (with its resolved shape) states
   through `Envelope`/`StateBlock` — no calendar grid or table row rendered
   in any of the three.
8. No create/approve/pause/resume/reschedule/cancel control is present
   anywhere in the section — a structural test asserting the read-only
   scope, the same kind of assertion `MediaOperations.jsx`'s "no `<video>`/
   `<audio>`/`<img>`, no publication calendar" test already makes for its own
   section.
9. No network/client-side conflict inference: a fixture with two entries at
   the same `account_id`/`scheduled_at_utc` renders both rows as given by the
   server, without the client adding, removing, or flagging either one on
   its own.
10. `testOnlyPublicationCalendar()`-style fixture (following
    `testOnlyFixtures.js`'s existing `testOnlyMediaOperations()` convention)
    drives the presentational tier; a client-mocked integration tier
    (following `V4Root.test.jsx`'s `clientWith()`/`SCOPED_SESSION` pattern)
    proves the real scope (`workspace_id`/`project_id`) reaches the request
    and that no request/no section renders without project scope.
11. Full dashboard suite green, eslint clean, build + `check:v4-bundle`
    clean, CSS bundle hash unchanged (this design-only plan and its paired
    implementation PR touch no CSS).
