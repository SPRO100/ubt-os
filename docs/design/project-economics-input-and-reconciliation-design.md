# Project Economics Input and Reconciliation Design

Status: design-only; no new runtime contract or migration is introduced by this document.

## 1. Code-derived baseline

The existing Profit Center is a read-only projection at
`GET /api/v1/workspaces/{workspace_id}/projects/{project_id}/profit-center`.
It reads the following persisted sources with workspace/project filters (the
`exchange_rates` table is workspace-scoped):

| Source | Current meaning | Existing write boundary |
| --- | --- | --- |
| `conversion_events` | observed conversion value and lifecycle status | authenticated manual conversion route and signed/provider adapter postback; `ingest_conversion_v7` creates attribution and may create a payout record for the event lifecycle |
| `attribution_results` | attribution decision and explanation for a conversion | produced by the attribution flow; no independent manual edit in the current API |
| `payout_events` | accrual/payment/reversal linked to a conversion | no standalone payout HTTP route; rows are created by the conversion lifecycle today, so a future provider/reconciliation command must be explicit |
| `cost_events` | regular source, allocation, or adjustment cost | authenticated project cost route backed by `record_cost_event_v7`; provider/action/job/content references are optional but scope-checked |
| `content_cost_events` | content operation costs in integer minor units | authenticated Content V3 content-cost route backed by `record_content_cost_v5`; allocations reference a source event |
| `project_economics_snapshots` | captured aggregate for a period, base currency, coverage and confidence | authenticated economics snapshot route backed by `capture_project_economics_v7`; it is a snapshot, not a replacement for event history |
| `exchange_rates` | workspace rate observation with source and observed time | authenticated owner-only exchange-rate route backed by `record_exchange_rate_v7`; C1 does not fetch rates automatically |

The existing contracts accept `USDT`, `USD`, and `RUB` through the shared
currency model. Amount representation is not uniform across legacy tables:
`conversion_events`, `payout_events`, and `cost_events` use decimal values at
their declared precision, while `content_cost_events.amount_minor` is an
integer at scale zero. Any future input contract must expose `amount`,
`currency`, and explicit `scale`/minor-unit semantics instead of pretending
that all sources have two decimal places.

## 2. Canonical input boundaries

The future input surface must remain provider-neutral and project-scoped.
Each command carries `workspace_id` and `project_id` from the authenticated
route, never from an editable cross-project field. The server verifies the
workspace role, project membership, and every referenced campaign, conversion,
job, creative, provider, or source event before writing. Missing scope is a
fail-closed 404/403, not an empty success.

### Owner-enterable repository inputs

Initially, only explicitly supported, audited operations may be entered by an
owner (or the existing stricter policy role):

1. A manual conversion through the existing conversions route, including its
   external event reference, occurred time, status, optional value/currency,
   provenance, and idempotency key.
2. A regular project cost through the existing costs route, with operation,
   units, amount, currency, explicit exchange-rate snapshot, occurred time,
   and optional in-scope linkage to an action, job, campaign, creative, or
   provider.
3. A content cost through the existing Content V3 route, with entity lineage,
   component, quantity/unit, integer minor amount, currency, source-event
   lineage for allocations, and idempotency.
4. A workspace exchange-rate observation through the existing owner-only
   route. This is a declared observation, not permission to download a rate.

There is deliberately no direct owner-entered payout endpoint in the current
Core. Payouts remain linked to conversion lifecycle records. Adding a manual
payout/reconciliation command requires a separate typed contract, owner gate,
conversion linkage, and audit review; this design does not silently add one.
Snapshots are generated through the existing snapshot operation and must not
be used to overwrite event history.

### Provider-only inputs

Signed postbacks, polling imports, partner payout statements, advertising
platform spend, video/TTS/provider invoices, and any external attribution
evidence must arrive through provider-neutral adapters. Adapters must identify
their source, preserve the provider event reference, use the same idempotency
and scope checks, and never write credentials or raw secrets into economics
rows. A provider adapter cannot bypass owner policy for manual corrections.

## 3. Typed record envelope

Every future input command and persisted event must make these fields explicit:

```text
workspace_id, project_id, optional subproject_id,
record_id, record_kind, source_kind, source_reference,
occurred_at, received_at, created_by_type, created_by_id,
amount_minor, currency, scale, status, idempotency_key,
supersedes_id/source_event_id, correction_reason, provenance
```

`source_kind` distinguishes `manual`, `provider_adapter`, `system`, and
`reconciliation`. `source_reference` is an opaque safe reference, never a
credential. `occurred_at` is the business time; `received_at`/`created_at` is
the ingestion time. `confirmed`, `forecast`, `estimated`, `pending`, and
`unknown` are distinct states. A forecast or estimate cannot be silently
included in confirmed profit.

Subproject scope is optional only where the existing table permits it. A
project-wide record may not be projected as a subproject record. A workspace
rate has no project ownership and may be used only when its currency pair,
observation time, source, and freshness satisfy the read contract.

## 4. Corrections, reversals, and reconciliation

Financial history is append-only. Corrections create a new record with
`supersedes_id` (or the existing `source_event_id` lineage for allocations),
the reason, actor, and occurred time. No command updates an old amount,
currency, status, or provenance in place. A reversal is a new signed event;
it is not deletion and cannot be accepted without a valid predecessor.

The reconciliation service should produce a typed report, not mutate history:

- conversion ↔ attribution: every included conversion has at most one current
  attribution result; `attribution_unknown` and `source_conflict` remain
  visible;
- conversion ↔ payout: payout rows must reference the same scoped conversion;
  confirmed payout, conversion value, and forecast are separate facts;
- regular cost ↔ content cost: content costs remain separate from ordinary
  `cost_events`; allocation totals cannot exceed their source event;
- snapshots ↔ events: a snapshot records its period, base currency, coverage,
  missing-events object, confidence, and captured time. It is stale or partial
  when its inputs are stale/incomplete and never becomes an authority merely
  because it is newer.

Reconciliation outcomes are `matched`, `partial`, `conflict`, `missing`, or
`unavailable`, with source IDs and an audit trail. A conflict blocks a
confirmed aggregate rather than being resolved by a guessed amount.

## 5. Money and currency rules

- Supported base currencies are `USDT`, `USD`, and `RUB`; `CurrencyCode` must
  remain extensible.
- Store and return integer minor units plus explicit scale. Preserve the
  source scale when possible; `content_cost_events.amount_minor` currently
  has scale zero.
- Sum revenue, payout, regular cost, content cost, profit, ROI, and ROAS only
  within the same currency and comparable period/completeness boundary.
- Mixed currencies are returned as separate blocks. Without a confirmed,
  fresh, provenance-bearing FX snapshot, return
  `mixed_currency_requires_exchange_rate` (or a stricter equivalent) and no
  cross-currency total.
- A valid FX comparison must name the source rate ID/pair, observed time,
  freshness, scale/rounding policy, and target currency. No automatic FX
  lookup or invented precision is allowed.
- Conversion value is observed revenue-like evidence and is not a settled
  payout. Profit Center must keep it separate from confirmed payout and
  disclose the uncertainty.

## 6. Read-your-writes behavior

After an accepted input command, the API returns the durable record/result and
the caller re-reads the project Profit Center. The read model may remain
`partial` while attribution, payout, provider cost, or snapshot processing is
pending. It must not fabricate a zero, a chart, or a `ready` state while the
source is unavailable. `empty`, `partial`, `unavailable`, `conflict`, and
`stale` are distinct typed states with provenance and freshness.

## 7. Security, idempotency, and audit

All commands use the existing workspace role/project checks, composite foreign
keys/RLS, trusted-origin policy for browser mutations, and the audited
idempotency wrapper. Idempotency keys are scoped by operation, workspace,
project, actor/source, and request fingerprint. A replay returns the original
durable result; a different payload returns a typed conflict. Audit events are
append-only and include actor, operation, resource, outcome, trace, and durable
time. Any audit or scope dependency unavailable causes a fail-closed error.

Owner approval is required for manual financial corrections, reversal,
exchange-rate observations, and any promotion from forecast/partial to
confirmed. Provider adapters may ingest only within their registered scope and
must not self-approve corrections.

## 8. Repository-only test plan

Targeted tests should cover:

- owner/manual conversion and cost/content-cost commands with full scope;
- no standalone payout write until a dedicated contract exists;
- project/subproject/workspace isolation and cross-scope denial;
- all three currencies, integer minor units, explicit scales, and no implicit
  two-decimal formatting;
- mixed-currency no-FX, valid-FX, stale-FX, and target-currency omission;
- duplicate/replay, changed-payload idempotency conflict, supersedes/reversal;
- audit actor/time/outcome and fail-closed audit failure;
- reconciliation matched/partial/conflict/missing/unavailable;
- read-your-writes followed by Profit Center re-read;
- empty project, partial source failure, stale snapshot, and no fabricated
  values;
- static SQL checks for RLS, composite scope, append-only/guarded rollback,
  and no destructive history mutation.

No fixture, mock, or manually inserted row is runtime evidence for E2/E3/E4.

## 9. Runtime boundaries

Repository-only work can implement typed command contracts, validation,
reconciliation state machines, fake adapters, and deterministic tests. E2
requires an isolated staging database and real RLS/migration execution. E3
requires owner-approved partner/advertising accounts, provider adapters,
real payout and spend imports, and confirmed provider costs. Telegram,
workers, scheduling, credentials, external FX feeds, and production financial
truth remain unavailable until their Deferred Infrastructure Register gates are
closed. Production readiness remains `NO-GO`.
