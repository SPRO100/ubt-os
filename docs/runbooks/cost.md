# Cost runbook

Status: repository evidence only (E1).

## Scope

Recording, correcting, and reading provider/publication cost, and the
profit/attribution figures derived from it (`ubt_os/core/
attribution_economics_core.py`'s `EconomicsLedger`, `cost_events` /
`content_cost_events`, `ubt_os/api/money_contracts.py`'s `Money`).

## Principle

Money in this repository is always an explicit `Money(amount, scale,
currency)` triple — an integer amount at a stated base-10 scale, never a
bare float (`ubt_os/core/control_surfaces_core.py`'s `_rescale` converts
between scales explicitly rather than assuming one). The parity-matrix
audit's `/system/emergency-pause` correction and the white-pilot stop-rule
work (PR #102) both independently ran into the same hazard from opposite
directions: comparing two money-shaped values that use different implicit
scales silently produces a wrong verdict. Never compare or sum two amounts
without confirming their scale and currency agree first.

## Procedure — recording a cost

1. Append a `cost_events` (or `content_cost_events`) row scoped to the
   correct `workspace_id`/`project_id`, with an explicit `currency` and
   amount at a stated scale.
2. Never edit or delete a previously recorded cost event. `EconomicsLedger.
   append()` is the only write path in the Core layer, and
   `_add_profit_totals`'s own docstring names the reason: re-deriving
   revenue or cost from raw events after the fact is exactly the class of
   bug an append-only ledger is meant to prevent.

## Procedure — correcting a wrong cost entry

1. Append a **reversal event** for the wrong amount (same absolute value,
   opposite sign or an explicit reversal event kind, per whatever the
   ledger's schema for `event_kind` supports), then append the correct
   entry as a new event.
2. Do not update the original row. The audit trail must show that a
   correction happened and why, not present a silently-fixed number as if
   it had always been right.

## Verification

- `profit_center_view` / `GET /control-surfaces/profit-center` reports
  profit **per currency**, never summed across currencies — a mixed-
  currency total would silently assume an exchange rate nobody confirmed.
  `compare_costs` in `ubt_os/api/money_contracts.py` returns an explicit
  uncertainty marker (`mixed_currency_requires_exchange_rate`) rather than
  guessing, and `alerts_core.py`'s `budget_threshold_alert` raises that
  same uncertainty as part of the alert instead of silently treating an
  incomparable spend as under budget.
- Rounding remainders from `MonetizationRegistry.calculate()` are computed
  per call but nothing durable stores them yet — the Profit Center screen
  deliberately reports this card as unserved rather than claiming "every
  calculation was exact" (see PR #90, PR #95).

## Rollback

There is no rollback in the usual sense — cost events are append-only by
design, so "undoing" one is always a new reversal event, never a delete.
If a whole ledger needs to be excluded from a report while a correction is
investigated, that is a read-side filter (e.g. by date range or event id
range), not a write against the ledger itself.
