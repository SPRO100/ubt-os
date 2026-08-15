# Project Profit Center — Canonical Core Design

Status: **DESIGN-ONLY — repository evidence, no implementation**
Baseline: `codex/repository-first-core` at `d366c6eb60415952ef95abebd69f9cd35c485b32`

This document is a code-derived design boundary for a future project-scoped
Profit Center. It does not create a new ledger, migration, route, provider
integration, exchange-rate job, or Dashboard surface.

## 1. What exists today

The durable finance/attribution schema is `deploy/22_attribution_economics.sql`:

| Concern | Existing source | Facts and limits |
| --- | --- | --- |
| Conversion events | `conversion_events` | `workspace_id`, `project_id`, optional campaign, event status, optional `value_amount`/currency, occurred/received timestamps, idempotency and supersession. A conversion value is not automatically a settled payout. |
| Attribution | `attribution_results` | Project-scoped result, model/status, window, source-reported attribution, explanation and computed timestamp. `attribution_unknown` and `source_conflict` remain first-class outcomes. |
| Settled/reversed revenue | `payout_events` | Project-scoped append-only accrual/payment/reversal/adjustment events with amount, currency, status, supersession and idempotency. This is the strongest existing revenue source; no provider is assumed. |
| Lead/conversion counts | `lead_events`, `click_events`, `conversion_events` | Events are project-scoped, but attribution can be unknown and corrections/reversals exist. Counts must retain those states. |
| General costs | `cost_events` | Optional project/campaign links, action/job/content/provider references, amount/currency, status, event kind, source allocation and an optional `exchange_rate_snapshot`. `project_id IS NULL` means workspace-level cost and must not be silently allocated to a project. |
| Content costs | `content_cost_events` in `deploy/20_content_v3.sql` | Project-scoped lineage cost by component (video, TTS, rendering, review, etc.) with `amount_minor` and `currency`. Its current `CHAR(3)` currency constraint is not sufficient for `USDT`; it is a known future migration boundary, not changed here. |
| Derived snapshot | `project_economics_snapshots` | Project/period/base-currency aggregate with revenue, cost, net, counts, coverage, missing-events JSON, confidence and captured time. It is a derived snapshot, not the event ledger. Existing `/today` reads it and exposes separate money rows. |
| FX evidence | `exchange_rates` | Workspace-scoped observed rate with source key, timestamp and idempotency. A row is evidence only when its source/confirmation policy is satisfied; C1 does not fetch or invent rates. |
| Provider estimates | `provider_catalog`, `provider_benchmarks` | Catalog/benchmark estimates and quality/latency fields. They are not settled provider spend. |

Existing route/model surfaces are not all canonical Profit Center sources:

- `GET /api/v1/workspaces/{workspace_id}/projects/{project_id}/today` returns
  the typed KPI/Evidence blocks from `project_economics_snapshots`, including
  separate currency rows and honest missing-source states.
- `GET /api/v1/workspaces/{workspace_id}/projects/{project_id}/overview`
  returns the older `Project360Response` (`ProjectCosts.by_currency` and
  conversion summaries) through the server-composed RPC snapshot.
- The control-surface `/profit-center` contract and
  `EconomicsLedger`/`AttributionLedger` projection are provider-neutral pure
  read/test contracts. They are not a durable source of truth and must not be
  mistaken for stored production finance.
- `deploy/revenue_schema.sql` and `ubt_os/utils/attribution.py` are legacy
  revenue/ROI paths. They remain untouched and cannot silently outrank the
  project-scoped v7 ledger.

## 2. Canonical ownership and scope

The future Profit Center reads immutable event sources first and may expose a
snapshot only with explicit provenance:

1. `payout_events` for settled/reversed revenue;
2. `cost_events` and `content_cost_events` for recorded costs;
3. `conversion_events` + `attribution_results` + `lead_events` for counts and
   attribution coverage;
4. `project_economics_snapshots` for a captured, derived period view.

Every returned item carries `workspace_id` and `project_id`. The query must
enforce both columns, verify project membership, and apply the existing
workspace RLS boundary. A workspace-only cost (`project_id IS NULL`) is shown
as unallocated/partial and is never divided among projects by assumption.

The current finance tables do not carry a canonical `subproject_id`. A future
subproject view may filter only through an existing, auditable relation (for
example a content lineage reference); it must not infer a subproject from a
campaign, account, provider, or free-form metadata. Without such a relation,
subproject Profit Center remains `unavailable`.

## 3. Money and currency contract

The typed contract reuses `ubt_os.api.money_contracts`:

```text
Money { amount: integer, scale: 0..18, currency: CurrencyCode }
CurrencyCode: 3..12 uppercase alphanumeric characters
Base currencies: USDT, USD, RUB
```

`amount` is an integer at the explicit `10^-scale`; no two-decimal or USDT
precision is inferred. The read model returns `revenue`, `cost` and `profit`
as separate `Money` values per currency. Same-currency totals may be added
after explicit scale alignment. Different currencies are never summed,
compared, or used for ROI/ROAS unless a confirmed, immutable
`ExchangeRateSnapshot` exists for that exact pair and period. Otherwise the
response includes `mixed_currency_requires_exchange_rate`, keeps each currency
separate, and marks the calculation partial/unavailable.

Existing numeric sources that do not carry a trustworthy scale must not be
rendered as major units. They remain unavailable for a precise Money value or
are represented with an explicitly documented scale supplied by their source
contract. No exchange rate is downloaded or fabricated in this phase.

## 4. Proposed typed project read model (future)

The single future BFF contract should extend the existing project-scoped read
boundary rather than create a parallel Dashboard API:

```text
ProjectProfitCenterRead {
  status: ready | empty | partial | unavailable
  workspace_id, project_id
  period: { start, end, timezone }
  money_by_currency: [{ currency, revenue, cost, profit }]
  conversions: {
    total, attributed, attribution_unknown, pending, reversed,
    coverage: number | null
  }
  roi: { state: available | unavailable, value: rational | null,
         reason: string | null }
  roas: { state: available | unavailable, value: rational | null,
          reason: string | null }
  provenance: [{ source_table, source_ids, captured_at, occurred_at,
                 freshness, completeness }]
  uncertainty: [string]
}
```

`profit` is `revenue - cost` only within one currency/scale. ROI/ROAS are
available only when the denominator, attribution scope, currency and period
are complete and a confirmed FX snapshot is present when required. A zero,
missing, mixed-currency, reversed-only, stale, or partial denominator returns
an honest unavailable reason—not `0`, `100%`, or a green chart.

## 5. Security, audit and freshness

- Read access requires the existing authenticated workspace role and a
  project-scope check. The data query repeats both workspace and project
  predicates so a service-role adapter cannot widen the result accidentally.
- Source rows remain append-only where migration 22 defines history triggers;
  corrections/reversals are represented by their own event/supersedes rows.
- Every aggregate includes source IDs, source table, period, latest source
  timestamp, capture time, completeness and confidence. Freshness is measured
  from source timestamps, never from request time.
- Missing table/source, invalid scope, invalid currency/scale, stale evidence,
  attribution conflict, and incomplete allocation are distinct uncertainty
  reasons. Empty means a valid scoped project has no events; unavailable means
  the source or authorization boundary cannot produce a trustworthy result.
- Any future mutation/refresh must be idempotent and audited with actor,
  occurred_at, source references and exact input period. This design adds no
  mutation.

## 6. Delivery boundaries

### Repository-only / E1

- typed contract and validation for USDT/USD/RUB and explicit amount/scale;
- pure aggregation of saved fixture-free event rows without cross-currency
  mixing;
- project/workspace scope, RLS query predicates and fail-closed errors;
- empty/partial/unavailable and attribution-unknown/reversal behavior;
- provenance/freshness/completeness calculations;
- contract, property and security tests against existing migrations and read
  adapters.

### E2 staging

- PostgreSQL 16 migration/RLS execution and guarded rollback;
- real isolated project data, source freshness and end-to-end BFF responses;
- reconciliation that event totals, snapshot totals and scope agree.

### E3 provider/runtime

- real affiliate/payment/provider cost ingestion;
- signed postbacks/webhooks, exchange-rate evidence and real provider
  settlement/corrections;
- runtime throughput, retention and actual spending measurements.

No phase may claim E2/E3 from mocks, fixtures, manually inserted rows or this
document.

## 7. Future migration and rollback strategy

Prefer no new table: first reconcile existing migration-22 sources and expose a
read-only contract. If a migration is proven necessary, it must be additive,
project/workspace-scoped, preserve append-only history, include named RLS
policies, and ship with a guarded rollback that refuses destructive removal
when rows/history exist. Do not rewrite legacy `revenue_schema.sql`, infer
subprojects, or backfill currency scales without owner-approved source
evidence.

## 8. Targeted test plan

1. Same-currency USDT, USD and RUB totals with explicit scales.
2. Mixed currencies remain separate and return
   `mixed_currency_requires_exchange_rate`.
3. Confirmed FX snapshot permits only the exact pair/period; absent,
   unconfirmed, stale or mismatched snapshots remain unavailable.
4. Revenue status/reversal and cost status/event-kind corrections are
   reflected without mutating history.
5. Attribution counts cover attributed, unknown, pending and reversed events.
6. Project/workspace isolation rejects cross-project and cross-workspace reads;
   workspace-only costs are not allocated.
7. Empty project, source outage, stale/partial snapshot, invalid scale and
   incomplete provenance produce distinct honest states.
8. Content/provider costs are linked only through real IDs; no provider call or
   vendor assumption is introduced.
9. RLS/policy/static migration checks and, when available, PostgreSQL 16
   migration/rollback tests.

This is a design boundary only. Production code, migrations, Dashboard, FX
automation, providers, credentials, workers and external APIs remain out of
scope.
