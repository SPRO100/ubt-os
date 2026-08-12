# Project Economics Input — Dashboard V4 Binding Plan

Status: **DESIGN-ONLY — no Dashboard code, CSS, backend, migration, fixture,
provider, credential, worker, staging or deploy change is part of this
document.**

Baseline: `codex/repository-first-core` at
`c707f69420e9a5076f1ce8d8762323c165e8320e` — this branch was rebased onto
that commit after PR #174 merged (base `00c82f93f929647487dacae144a48ad6b787e2f0`,
merge commit `c707f69`).

Bound against: PR #174,
<https://github.com/SPRO100/ubt-os/pull/174>, now **merged**
(`merged_at: 2026-08-12T14:08:47Z`, head commit
`126f6a1cffc22fae80b49e4cde9164ed222a172e`, equivalent in content to the
draft head `55eacea6557a56d3d63d6d35e1d83b0ce3accff9` this plan was
originally written against — the file trees for every path cited below are
byte-identical between the two). Everything below is read directly from that
PR's diff (`ubt_os/api/economics_input_contracts.py`,
`ubt_os/api/routers/economics_inputs.py`, `ubt_os/services/economics_inputs.py`,
`deploy/37_project_economics_manual_inputs.sql`,
`tests/test_project_economics_input_core.py`) plus the unchanged, pre-existing
`ubt_os/services/attribution.py`, `ubt_os/api/money_contracts.py`, and
`ubt_os/api/dependencies.py`. No route, payload field, operation type,
correction/reversal shape, error code, or money format below is assumed —
each is cited to the file it comes from. It is now the real, current
contract in the base branch, not a draft; if it changes in a later PR, this
plan must be re-derived from the new diff, not patched from memory.

This plan produces no code. It exists so that whichever round eventually
implements the Profit Center V4 manual-input UI has an exact, pre-verified
contract to bind against instead of re-deriving it under time pressure.

---

## 1. What PR #174 actually adds

Four new **POST-only, owner-only, project-scoped** routes, all under one
router with no feature-flag dependency (`ubt_os/api/routers/economics_inputs.py`):

| Route | Backing operation | New RPC (migration 37)? |
| --- | --- | --- |
| `POST /api/v1/workspaces/{workspace_id}/projects/{project_id}/economics/inputs/conversions` | `attribution_store.ingest_conversion` → `ingest_conversion_v7` | **No** — reuses the pre-existing Phase 7 attribution RPC |
| `POST /api/v1/workspaces/{workspace_id}/projects/{project_id}/economics/inputs/payouts` | `economics_input_store.record_payout` → `record_manual_payout_v1` | Yes |
| `POST /api/v1/workspaces/{workspace_id}/projects/{project_id}/economics/inputs/costs` | `economics_input_store.record_cost` → `record_manual_cost_v1` | Yes |
| `POST /api/v1/workspaces/{workspace_id}/projects/{project_id}/economics/inputs/content-costs` | `economics_input_store.record_content_cost` → `record_manual_content_cost_v1` | Yes |

**There is no GET, list, or history route in PR #174.** Nothing in the diff
reads back a project's manual-input history; the only "read" this PR performs
is the read-after-write Profit Center call inside `_response()`. This single
fact governs the audit/history and non-owner sections below — it is not a gap
this plan can design around, it is a hard boundary on what the Dashboard can
honestly show today.

Also notable, because it breaks the pattern every other v4 router in this
session has followed: `app.include_router(economics_inputs.router, prefix="/api/v1",
tags=["economics-inputs"])` in `ubt_os/api/app.py` carries **no**
`Depends(require_..._enabled)` dependency, and the router itself
(`router = APIRouter(dependencies=[Depends(require_trusted_origin)])`) adds
only the trusted-origin check. Compare this to the existing
`projectProfitCenter` read, which is gated by
`require_dashboard_v3_enabled`/`require_attribution_v7_enabled` (404 when
either flag is off). Section 6 covers what this means for 404 handling: today
a bare 404 from this router can only be the shared scope guard, never a
disabled-feature signal — but if a flag dependency is added before this ships,
that assumption must be re-verified, not carried over from this document.

### 1.1 Design doc vs. implementation: one deliberate divergence

The accepted design (`project-economics-input-and-reconciliation-design.md`,
§2) states: *"There is deliberately no direct owner-entered payout endpoint in
the current Core... Adding a manual payout/reconciliation command requires a
separate typed contract, owner gate, conversion linkage, and audit review;
this design does not silently add one."* PR #174 **is** that separate typed
contract — `ManualPayoutInput` / `record_manual_payout_v1` — and it has since
been reviewed and merged (§ baseline above). This plan bound to PR #174 while
it was still a draft, ahead of the design doc's more conservative original
baseline; that bet is now settled in the merged code, but the payout form
remains the one section of this plan with no earlier design-doc counterpart
to fall back on if it is ever revisited.

---

## 2. Four separate owner-only forms — one per operation, no shared "generic entry" form

Each operation type has its own Pydantic contract
(`ubt_os/api/economics_input_contracts.py`), its own required-field set, and
its own append-only correction rule. They must not be collapsed into one
polymorphic form: the fields genuinely differ (see 2.4 for the sharpest
divergence — `content-costs`' integer minor units vs. the other three's
decimal `amount`).

### 2.1 Conversion — `ManualConversionInput`

| Field | Type / constraint |
| --- | --- |
| `period_start`, `period_end` | tz-aware datetimes, `period_end > period_start` (`EconomicsPeriod` base) |
| `definition_id` | UUID — must reference a real conversion definition in scope |
| `event_key` | `^[A-Z][A-Z0-9_]{1,99}$` |
| `external_event_id` | 1–300 chars |
| `source_key` | `^[a-z][a-z0-9_.-]{1,79}$` |
| `status` | `pending \| qualified \| approved \| paid \| rejected \| cancelled \| reversed` |
| `value_amount` | `Decimal ≥ 0`, optional — **must be supplied together with `currency`** (both or neither) |
| `currency` | `CurrencyCode`, optional, paired with `value_amount` |
| `amount_scale` | int, default `6`, `0–6` |
| `occurred_at` | datetime |
| `supersedes_id` | UUID, optional |
| `source_reference` | ≤500 chars, optional |
| `correction_reason` | ≤500 chars, optional — **required if `supersedes_id` is set** |
| `event_data` | free `dict`, merged server-side with `source_kind: "manual"`, `source_reference`, `correction_reason`, `amount_scale` |

This route calls the **pre-existing** `ingest_conversion_v7` RPC
(`ubt_os/services/attribution.py::AttributionStore.ingest_conversion`), not a
migration-37 function. That RPC's own SQL is not part of PR #174's diff and
was not re-read for this plan — before finalizing the conversion form's exact
predecessor/lineage validation, re-verify `ingest_conversion_v7` directly
(likely in an earlier `deploy/22_*.sql`-family migration). Do not assume it
enforces the same `supersedes_id`/`correction_reason` semantics as the three
migration-37 functions just because the contract-level Pydantic rule looks the
same.

### 2.2 Payout — `ManualPayoutInput`

| Field | Type / constraint |
| --- | --- |
| `period_start`, `period_end` | same `EconomicsPeriod` rule |
| `conversion_event_id` | UUID — RPC verifies it exists in `conversion_events` for this workspace/project (`record_manual_payout_v1`) |
| `amount` | `Decimal ≥ 0` |
| `currency` | `CurrencyCode`, **required** |
| `amount_scale` | int, **required, no default**, `0–6` |
| `event_kind` | `payment \| reversal \| adjustment`, default `payment` |
| `direction` | `credit \| debit`, default `credit` |
| `status` | `pending \| confirmed \| reversed`, default `confirmed` |
| `occurred_at` | datetime |
| `supersedes_id` | UUID, optional |
| `source_reference` | ≤500 chars, optional |
| `correction_reason` | ≤500 chars, optional — required if `supersedes_id` is set; also **`event_kind == "reversal"` requires `supersedes_id`** (Pydantic-level, `validate_correction`) |

RPC-level rules (`record_manual_payout_v1`, migration 37) go further than the
Pydantic contract and must be mirrored in client-side validation copy, not
re-invented:

- the predecessor row (`supersedes_id`) must belong to the **same**
  `conversion_event_id` and the **same** `currency` as the new row, or the RPC
  raises `manual payout predecessor is invalid`;
- a `reversal` additionally requires the predecessor's `status = 'confirmed'`,
  or the RPC raises `manual payout reversal requires confirmed predecessor`;
- reusing an `Idempotency-Key` for the **same workspace but a different
  project** raises `manual payout idempotency conflict` (a `RAISE EXCEPTION`,
  not the idempotency-store's own 409 — see §5.3).

### 2.3 Regular cost — `ManualCostInput`

| Field | Type / constraint |
| --- | --- |
| `period_start`, `period_end` | same `EconomicsPeriod` rule |
| `operation` | `^[a-z][a-z0-9_.-]{1,79}$` |
| `units` | `Decimal > 0` |
| `unit` | `^[a-z][a-z0-9_.-]{1,39}$` |
| `amount` | `Decimal ≥ 0` |
| `currency` | `CurrencyCode`, required |
| `amount_scale` | int, default `6`, `0–6` |
| `status` | `estimated \| committed \| incurred \| credited \| voided` |
| `event_kind` | `source \| adjustment`, default `source` |
| `source_event_id` | UUID, optional — **forbidden when `event_kind == "source"`**, **required when `event_kind == "adjustment"`** |
| `occurred_at` | datetime |
| `source_reference` | ≤500 chars, optional |
| `correction_reason` | ≤500 chars, optional — **required when `event_kind == "adjustment"`** |
| `metadata` | free `dict` |

The router (`create_cost`) always sets `exchange_rate_snapshot = {}`,
`base_amount = None`, `base_currency = None` on the payload regardless of what
the form sends — see §7.

### 2.4 Content cost — `ManualContentCostInput`

| Field | Type / constraint |
| --- | --- |
| `period_start`, `period_end` | same `EconomicsPeriod` rule |
| `entity_type` | `blueprint \| master \| revision \| platform_variant \| account_edition \| experiment` |
| `entity_id` | UUID — RPC verifies it via `assert_content_entity_v5` |
| `event_kind` | `incurred \| adjustment`, default `incurred` |
| `component` | `research \| copy_generation \| image_generation \| video_generation \| tts \| rendering \| adaptation \| human_review \| other` |
| `provider` | ≤100 chars, optional, free text (§7 — not validated against a real catalog) |
| `model` | ≤100 chars, optional, free text |
| `quantity` | `float > 0`, default `1` |
| `unit` | `^[a-z][a-z0-9_.-]{1,39}$`, default `"operation"` |
| **`amount_minor`** | **`int ≥ 0`** — not `Decimal`; see below |
| `currency` | `CurrencyCode`, required |
| **`amount_scale`** | int, default **`0`**, range **`0–18`** — not `0–6` |
| `occurred_at` | datetime |
| `source_event_id` | UUID, optional — same forbidden/required-by-`event_kind` rule as cost |
| `source_reference` | ≤500 chars, optional |
| `correction_reason` | ≤500 chars, optional — required for `adjustment` |
| `metadata` | free `dict` |

**This is the sharpest divergence in the whole surface.** Conversion, payout,
and cost all take a `Decimal amount` with `amount_scale` bounded `0–6`.
Content cost takes an **integer `amount_minor`** with `amount_scale` bounded
`0–18`. The form for content cost must present a minor-units integer input
(e.g. "amount in the smallest unit of the given scale," not a decimal-point
field), and the client must never silently coerce a decimal amount into
`amount_minor` by multiplying by a guessed power of ten — the operator enters
the integer and the scale directly, exactly as the contract demands. A shared
`AmountField` component across all four forms would be wrong for this reason;
content cost needs its own.

---

## 3. Correction and reversal use the same form as the original operation — never a fifth form

There is no dedicated "correction" or "reversal" screen. Each of the four
forms above already carries the fields a correction needs
(`event_kind`/`supersedes_id` or `source_event_id`, plus `correction_reason`),
and the backend enforces "correction requires a reason and a valid
predecessor" per-operation, not through a separate endpoint:

- **Conversion**: set `supersedes_id` + `correction_reason`; the conversion's
  own lifecycle `status` (which can itself be `reversed`/`cancelled`/`rejected`)
  carries the reversal meaning — there is no separate `event_kind` field here.
- **Payout**: set `event_kind = "reversal"` (or `"adjustment"`) +
  `supersedes_id` + `correction_reason`. A `reversal` is rejected unless the
  predecessor is `confirmed`, same conversion, same currency.
- **Cost**: set `event_kind = "adjustment"` + `source_event_id` +
  `correction_reason`. A `source` cost must never carry `source_event_id`.
- **Content cost**: identical shape to cost, `event_kind = "adjustment"` +
  `source_event_id` + `correction_reason`.

The UI implication: each form's "I am correcting/reversing an existing entry"
toggle reveals the same form's own `event_kind`/`supersedes_id`/
`source_event_id` + `correction_reason` fields, pre-filled with nothing
guessed — the operator must supply (or paste) the predecessor id themselves,
the same "free-typed, lightly validated, never looked up automatically"
convention already used for the Account Edition binding form's
`account_edition_id` field (branch `claude/account-edition-v4-binding`) — no
list route exists here either to offer a picker from.

---

## 4. Money and currency: what the UI must and must not do

### 4.1 The currency mismatch this plan must flag, not resolve

`ubt_os/api/money_contracts.py`'s `CurrencyCode` accepts **any** code
matching `^[A-Z0-9]{3,12}$` — `BASE_CURRENCY_CODES = ("USDT", "USD", "RUB")`
is a *named default tuple*, not an enum the field is restricted to. The
Dashboard's own `dashboard/src/v4/contracts.js` defines
`CURRENCY_CODES = Object.freeze(['USDT', 'USD', 'RUB'])` and both
`formatMoney()` and `totalsByCurrency()` treat that array as the closed set of
currencies they know how to render/group. **This is a real, unresolved
mismatch**, not something this plan can paper over: a manual input entered in
a fourth currency (e.g. a token symbol up to 12 characters) is fully legal to
the backend and will be legal to submit through the future form, but the
existing money-formatting helpers do not have a defined behavior for it.

This plan does not decide how to close that gap (extending `CURRENCY_CODES`,
adding a "recognized vs. raw" formatting fallback, or something else) — that
is an implementation-round decision requiring its own review. What it does
fix is what the future form must **not** do in the meantime:

- must not restrict the currency field to the three known codes when the
  backend accepts more — that would silently prevent a legal submission;
- must not invent a formatting/grouping behavior for an unrecognized code —
  if `totalsByCurrency()` (or whatever replaces it) cannot group a code, the
  raw `amount`/`scale`/`currency` triple must still display, uncombined, with
  its own reason;
- the currency input must validate client-side against the real backend
  pattern (`^[A-Z0-9]{3,12}$`, matching `_CURRENCY_PATTERN` exactly), not a
  looser or stricter one.

### 4.2 No mixed-currency totals, ever

Every one of the four forms is single-currency per submission (`currency` is
one field, not a list). The risk is not inside one form — it is the Dashboard
combining *results across submissions or across forms* into one number. The
binding must:

- never sum a payout in one currency with a cost in another into a single
  "impact" figure, in the confirmation banner or anywhere else;
- when showing more than one just-submitted record in the same session (see
  §8), group them by currency exactly as `totalsByCurrency()` already does
  for the read side, and carry the same `mixed_currency_requires_exchange_rate`
  uncertainty marker rather than inventing a blended total;
- treat the response's own `profit_center` block (§5) as the only server-
  computed aggregate ever shown — it already groups by currency (established
  in this session's Profit Center V4 binding round) and must not be
  recombined client-side.

### 4.3 Minor units and scale are mandatory, explicit fields — never inferred

Every operation requires `currency` and an explicit `amount_scale` (payout: no
default, must be typed; the other three default but remain editable). The
form must show the scale as its own field next to the amount — `amount` (or
`amount_minor` for content cost) is meaningless without it — and must never
assume "2 decimal places" the way a generic fiat input widget would. This
mirrors the existing `formatMoney()`/`Money` contract discipline: an integer
amount times an explicit `10^-scale`, nothing implied.

---

## 5. Send-then-re-read through Profit Center

### 5.1 What the response itself already contains

Every one of the four routes returns the identical shape
(`EconomicsInputResponse`, `ubt_os/api/economics_input_contracts.py`):

```text
{ operation: "conversion" | "payout" | "cost" | "content_cost",
  record: <raw RPC row, untyped dict>,
  profit_center: <ProjectProfitCenter body> }
```

`profit_center` here is **not** the dashboard's currently-displayed Profit
Center — it is `profit_center_store.project_profit_center(...)` called with
**this input's own `period_start`/`period_end`** (`_response()` in
`economics_inputs.py`), which the operator typed into the same form. If the
operator is entering a cost for a period different from whatever the Profit
Center section currently shows, these two numbers legitimately differ and
must never be conflated.

### 5.2 Two independent, honest re-reads, never one derived from the other

1. **Show the response's own `profit_center`**, labeled explicitly as "for
   the period you just entered" (using the form's own `period_start`/
   `period_end`, echoed back verbatim) — this is a real, server-computed,
   non-optimistic number, safe to display immediately.
2. **Separately re-fetch the currently-selected Profit Center period** through
   the existing, already-implemented `projectProfitCenter` read
   (`canonicalClient.js`) and `onSetProfitCenterPeriod`/`projectProfitCenter`
   state in `V4Root.jsx` — unconditionally, after every terminal outcome
   (succeeded or failed alike, since the true current state must always be
   re-shown, matching the exact discipline this session already applied to
   Account Edition bind/unbind). If the two periods happen to be the same,
   this second read will naturally reflect the just-submitted record through
   the normal read path; the client must not shortcut that by assuming the
   first read already covers it.

Neither read may be replaced by a locally-patched number. `record` itself is
shown as the literal server response (see also §8 on how long it may stay
visible), not reformatted as if it were a well-known display shape — `record: dict[str, Any]` is untyped at the
contract level, so the display must render it defensively (known field names
where recognizable, an honest "additional fields" fallback otherwise), the
same posture already used for Account Edition binding's raw item fields.

### 5.3 Idempotency has two layers with different failure shapes

- **Idempotency-store layer** (`execute_audited_idempotent`, shared with every
  other v4 mutation this session, including Account Edition bind/unbind):
  same key + same payload → replays the original durable result; same key +
  different payload → `409 idempotency_conflict`; a still-in-flight duplicate
  → `409 request_in_progress`. The `Idempotency-Key` header itself is
  required, 8–200 chars, pattern `^[A-Za-z0-9._:-]+$` (`IdempotencyKey`
  annotation in `economics_inputs.py`). Every existing v4 mutation method in
  `canonicalClient.js` (including Account Edition bind/unbind) validates only
  the **length** bounds client-side, never the character pattern — the
  pattern is enforced server-side by FastAPI's `Header(pattern=...)`. The
  future implementation should decide, as a conscious choice rather than an
  accident, whether to add the pattern check client-side too (this router's
  own contract asks for it explicitly) or keep the established length-only
  convention for consistency with every sibling method — do not silently
  diverge per-route.
- **RPC layer, payout/cost/content-cost only** (migration 37): reusing the
  same key across **different projects in the same workspace** is a separate,
  additional guard inside the SQL function itself
  (`RAISE EXCEPTION 'manual payout idempotency conflict'` etc.) — this is a
  generic `P0001` exception with no dedicated mapper in this diff, so it
  surfaces through the shared RPC-exception fallback as **`422
  dashboard_data_mutation_rejected`**, not a 409. The UI must not describe
  this the same way it describes the idempotency-store's 409 — they are both
  "you already used this key," but arrive as different HTTP statuses with
  different bodies, and conflating them in copy would be inaccurate.

---

## 6. Loading, validation, and error states

Extending the 4-state outcome pattern already established this session
(sending / succeeded / conflict / denied / failed) to fit this domain's two
distinct rejection paths:

| Outcome | Trigger | Notes |
| --- | --- | --- |
| `sending` | request in flight | submit disabled, `aria-busy="true"`, matches every other v4 mutation form |
| client-side validation | before submit | mirrors each form's own Pydantic constraints (table in §2) so the operator gets instant feedback; **the server's own 422 remains the actual authority** — this is a UX aid only, never a substitute, same posture as the Account Edition ID UUID-shape check |
| `succeeded` | 2xx | shows the real `record` + the input-period `profit_center` (§5.2 item 1) |
| `denied` | `401 session_required` (missing/invalid `ubt_access` cookie) · `403 owner_required` (`_owner_scope`, before any write) · `403 untrusted_origin` (`require_trusted_origin`, router-level) · `404` (`project_scope_not_found`/`workspace_not_found` from the shared `require_project_scope` guard, remapped via the same `asScopeGuardedAccessState` pattern already used everywhere else — a bare 404 here is always a scope boundary, never a benign empty result, because there is no "read" on this router to be honestly empty) | never retried automatically; shown with the real reason |
| `conflict` | `409 idempotency_conflict` / `409 request_in_progress` (idempotency-store layer, §5.3) | a fresh key must be generated to retry `idempotency_conflict`; `request_in_progress` implies polling/retrying later, never immediately resubmitting the same key |
| `rejected` | `422 dashboard_data_mutation_rejected` (generic RPC-exception fallback — covers every one of the field/lineage/predecessor/cross-project-key-reuse failures listed per-operation in §2 and §5.3, all indistinguishable at this layer) | never invents a more specific client-side code than the backend gives — same discipline as Account Edition bind/unbind's 422 handling |
| `failed` | `502 economics_input_invalid_response` (store received an unexpected RPC row count) · `503 project_scope_unavailable` (domain_store lacks `require_project_scope`) · `503 security_audit_unavailable` (durable audit write failed) · any other 5xx | genuine backend failure, distinct from a validation rejection; never silently retried |

---

## 7. What must stay unavailable pending future provider adapters

- **No FX anywhere on this path.** `create_cost` hard-codes
  `payload["exchange_rate_snapshot"] = {}`, `payload["base_amount"] = None`,
  `payload["base_currency"] = None` regardless of what the form sends, even
  though `cost_events` has columns for all three. A future form must not
  expose an "auto-convert" control, a computed base-currency preview, or any
  field implying this router does FX work — it does not, by design
  (`test_no_fx_or_fabricated_profit_is_created_by_input_routes` pins
  `record_exchange_rate`/`create_exchange_rate` absent from the router
  source).
- **`provider`/`model` on content cost are free text, not a catalog lookup.**
  Nothing in PR #174 validates these against `provider_catalog` (the existing
  table `AttributionStore.list_provider_candidates` reads). Until a provider
  adapter/catalog validation exists on this specific route, render them as
  plain text inputs — no dropdown implying a known, validated set of
  providers.
- **`source_kind` is always forced to `'manual'`** on cost/content-cost by
  this router (`metadata["source_kind"] = "manual"` in both `create_cost` and
  `create_content_cost`). No submission through this surface can ever produce
  a `provider_adapter`, `system`, or `reconciliation`-sourced row. Any future
  "reconciliation status" (`matched`/`partial`/`conflict`/`missing`/
  `unavailable`, per the accepted design doc §4) is **not** produced by this
  PR at all — do not add a reconciliation-status column or badge to the
  manual-input UI; it would be fabricated.
- **No feature-flag gate on this router today** (§1). If one is added before
  this ships, the client's 404 handling must be re-verified against it —
  until then, treat every 404 from these four routes as the shared scope
  guard, never a flag signal.
- **No history/audit read** — covered in full in §8, repeated here because it
  is also, functionally, a "wait for a future adapter" case: the durable audit
  trail (`security_audit_events`) is written on every attempt but has no
  dashboard-facing read route yet.

---

## 8. Audit and history: no fabricated entries

**PR #174 adds no GET/list route for these four operation types.** This is
the single most consequential fact for this section, and it does not change
based on how the UI is built — there is nothing to read.

What is real and durable, and what is not:

- Real, durable, server-side: the RPC row itself (`payout_events`,
  `cost_events`, `content_cost_events`, or the conversion RPC's own table),
  and a `security_audit_events` row per attempt (`requested`/`succeeded`/
  `failed`, via `execute_audited_idempotent`). Neither is exposed to the
  Dashboard by any route in this PR.
- Not real, must never be presented as if it were: any client-side list that
  survives a page reload, or any list assembled by remembering more than the
  current browser tab's own in-memory submissions.

Binding decision, to be re-confirmed (not silently overridden) whenever this
is implemented:

1. **Do not build a "history" or "audit" tab for manual inputs in this
   round.** There is no honest way to populate one.
2. The only thing that may be shown after a submission is that submission's
   own server-confirmed `record` (§5.2), for as long as the operator stays on
   the page — never labeled "history" or "audit log," since it is neither
   durable nor authoritative, and never persisted to local storage (a reload
   must lose it, not fake continuity with a backend that has no memory of the
   session either).
3. If a future PR adds a real read/list route for these tables, that is the
   point to add a history view — bound directly to that route, following the
   same "read the real contract first" discipline this document itself
   follows.

---

## 9. Read-only view for non-owner

Because there is no list/history route at all (§8), "read-only for a
non-owner" cannot mean "sees a read-only table of past entries" — nobody, not
even the owner, can see one through this surface. The honest non-owner state
is:

- the four input forms are not rendered at all (mirrors the exact
  "only rendered when the already-fetched real workspace role says owner"
  pattern from Account Edition binding and Project Brain's lesson-promotion
  form this session — the server's own `403 owner_required` remains the
  actual authority; the client-side role check is a UX hint that avoids
  offering a control that would be refused);
- a plain message, matching the established phrasing convention: *"Недоступно
  для вашей роли (\<role\>): ввод финансовых событий вручную разрешён только
  владельцу воркспейса."* — and, since even the owner cannot browse past
  manual entries today, no separate "read-only history" fallback is offered
  in its place, because none exists;
- the existing, already-unrestricted Profit Center aggregate
  (`projectProfitCenter`) is completely unaffected by any of this — every
  workspace member, owner or not, continues to see it exactly as they do
  today. "Read-only for non-owner" therefore resolves to: *sees the same
  Profit Center numbers as always, sees no manual-input forms, sees no
  manual-input history — because no one can, yet.*

---

## 10. Explicit non-goals (binding, not aspirational)

- **No FX import.** No control may imply currency conversion, a computed
  base-currency preview, or an "apply today's rate" action. §7 is the source
  of truth for why: the backend hard-codes null FX fields on this path.
- **No automatic calculation beyond the one read-after-write the response
  itself performs.** The client must not poll, must not speculatively
  recompute `profit_center`, and must not derive a number the server did not
  return (§4.2, §5.2).
- **No optimistic success.** Every outcome shown is the server's own
  response; a pending submit shows `sending` and nothing else — no
  provisional "added" row, no client-generated id treated as if it were the
  server's `record.id`.
- **No cross-currency totals**, anywhere in this feature (§4.2).
- **No fabricated history/audit** (§8) and **no fabricated non-owner
  read-only list** (§9).

---

## 11. Future BFF client methods — only what PR #174's real routes justify

Exactly four new `canonicalClient.js` methods, one per real POST route, named
to match the established `createManual*`/`create*` convention already used
for calendar/media create dispatches this session. **No `list`, `get`, or
`history` method is proposed** — adding one now would mean building a client
for a route that does not exist, which the task instructions explicitly rule
out.

```text
createManualConversion({ workspaceId, projectId, periodStart, periodEnd,
  definitionId, eventKey, externalEventId, sourceKey, status,
  valueAmount, currency, amountScale, occurredAt,
  supersedesId, sourceReference, correctionReason, eventData,
  idempotencyKey, signal })
  → POST .../economics/inputs/conversions

createManualPayout({ workspaceId, projectId, periodStart, periodEnd,
  conversionEventId, amount, currency, amountScale,
  eventKind, direction, status, occurredAt,
  supersedesId, sourceReference, correctionReason,
  idempotencyKey, signal })
  → POST .../economics/inputs/payouts

createManualCost({ workspaceId, projectId, periodStart, periodEnd,
  operation, units, unit, amount, currency, amountScale, status,
  eventKind, sourceEventId, occurredAt,
  sourceReference, correctionReason, metadata,
  idempotencyKey, signal })
  → POST .../economics/inputs/costs

createManualContentCost({ workspaceId, projectId, periodStart, periodEnd,
  entityType, entityId, eventKind, component, provider, model,
  quantity, unit, amountMinor, currency, amountScale, occurredAt,
  sourceEventId, sourceReference, correctionReason, metadata,
  idempotencyKey, signal })
  → POST .../economics/inputs/content-costs
```

Each method, when implemented, should:

- validate required scope (`workspaceId`, `projectId`) and the
  `Idempotency-Key` length bounds (8–200 chars) client-side before sending,
  matching every existing v4 mutation method's precedent — and make a
  conscious decision (§5.3) on whether to also enforce the router's
  character pattern (`^[A-Za-z0-9._:-]+$`) client-side, since no existing
  method in this file does today;
- route the response through `asScopeGuardedAccessState` for 404 remap, the
  same guard every other project-scoped mutation in this file already uses;
- map the `EconomicsInputResponse{operation, record, profit_center}` body
  into an envelope carrying both `record` (untyped, displayed defensively)
  and `profit_center` (reusing the existing `projectProfitCenter` response
  mapping logic rather than re-implementing it, since it is the identical
  shape) — never collapsing the two into one value.

This list is exhaustive for what PR #174 (merged as commit `126f6a1`, folded
into baseline `c707f69420e9a5076f1ce8d8762323c165e8320e`) currently justifies.
If a later PR changes these routes, fields, or status codes before the
frontend implementation round starts, this section (and the tables in §2)
must be re-derived from that new diff, not from this document's cached
description.

---

## 12. Test plan (for the future implementation round)

Per form (×4 — conversion, payout, cost, content-cost), repository-only,
deterministic, no real provider/credential:

1. **Owner submit, happy path** → `succeeded` outcome; the rendered `record`
   and input-period `profit_center` match the mocked response exactly, not a
   locally reconstructed value.
2. **Non-owner** → form is not rendered at all; a direct-call test asserts the
   create handler is never invoked even if attempted.
3. **Client-side validation**, one test per constraint category from §2's
   tables (regex patterns, required-together pairs, `event_kind`-conditional
   requirements) — not just "shows some error."
4. **Correction/reversal**, both the happy path (predecessor + reason
   supplied) and the rejection (predecessor without a reason, or a reversal
   without a predecessor where the contract requires one).
5. **Cross-project/cross-workspace scope mismatch** → 404 remapped to denied,
   asserting no data leaks across scope.
6. **401 / 403 (`owner_required`, `untrusted_origin`) / 409
   (`idempotency_conflict`, `request_in_progress`) / 422** — one test per
   code per form, or a shared parametrized block run against all four.
7. **Idempotent replay**: same key + same payload → identical record returned,
   no assumption of a second row or a second side effect.
8. **Send-then-re-read**: assert the currently-selected Profit Center period
   is re-fetched after every terminal outcome — succeeded and failed alike —
   mirroring the exact re-read-regardless-of-outcome test already written for
   Account Edition bind/unbind this session.
9. **Currency discipline**: a currency outside `{USDT, USD, RUB}` still
   submits successfully (backend allows it) but is never summed into a
   cross-currency total; two different-currency records shown together in the
   same session stay in separate, labeled groups.
10. **No optimistic UI**: assert no local record/list state changes before
    the server response resolves.
11. **No fabricated history**: a dedicated test asserting the manual-input
    section renders no history/audit table at all — this pins §8's decision
    so a future change cannot silently add a fake one without failing an
    explicit, named test.
12. **No fixture leakage, no legacy route calls, no `mutate()` calls** — same
    guard pattern (`no-fixture-leak.test.js`, bundle guard, explicit
    `client.mutate`/legacy-route assertions) as every prior v4 binding round
    this session.

None of this closes E2/E3/E4. Repository-only tests against deterministic
fakes are evidence for Repository/Core E1 work only; real financial truth,
provider adapters, and production readiness remain governed by
`docs/governance/repository-first-governing-spec.md` and the Deferred
Infrastructure Register, unchanged by this document. Production remains
`NO-GO`.
