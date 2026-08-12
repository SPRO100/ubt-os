"""Provider-neutral, read-only Profit Center projection."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem
from ubt_os.api.money_contracts import BASE_CURRENCY_CODES, normalize_currency_code


_DECIMAL_SCALE = 6
_FRESHNESS_WINDOW = timedelta(days=1)
_SOURCE_TABLES = (
    "conversion_events",
    "attribution_results",
    "payout_events",
    "cost_events",
    "content_cost_events",
    "exchange_rates",
    "project_economics_snapshots",
)


def _timestamp(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _freshness(value: datetime | None, *, now: datetime) -> str:
    if value is None:
        return "unknown"
    return "fresh" if now - value <= _FRESHNESS_WINDOW else "stale"


def _amount(value: Any, *, scale: int) -> int | None:
    try:
        decimal = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not decimal.is_finite() or decimal < 0:
        return None
    factor = Decimal(10) ** scale
    scaled = decimal * factor
    if scaled != scaled.to_integral_value():
        return None
    return int(scaled)


def _currency(value: Any) -> str | None:
    try:
        code = normalize_currency_code(value)
    except (TypeError, ValueError):
        return None
    return code if code in BASE_CURRENCY_CODES else None


def _source(
    table: str,
    rows: list[dict[str, Any]],
    *,
    now: datetime,
    reason: str | None = None,
    complete: bool = True,
) -> dict[str, Any]:
    times = [
        value
        for row in rows
        for value in (_timestamp(row.get("captured_at")), _timestamp(row.get("occurred_at")), _timestamp(row.get("created_at")))
        if value is not None
    ]
    latest = max(times) if times else None
    return {
        "source_table": table,
        "source_ids": tuple(str(row["id"]) for row in rows if row.get("id"))[:200],
        "source_count": len(rows),
        "captured_at": latest,
        "occurred_at": latest,
        "freshness": _freshness(latest, now=now),
        "completeness": "complete" if complete else "partial",
        "reason": reason,
    }


def _aggregate(
    rows: list[dict[str, Any]],
    *,
    amount_key: str,
    scale: int,
    table: str,
    now: datetime,
    signed: bool = False,
    event_filter: Any = None,
) -> tuple[dict[str, int], dict[str, Any], set[str]]:
    totals: dict[str, int] = defaultdict(int)
    uncertainty: set[str] = set()
    included: list[dict[str, Any]] = []
    for row in rows:
        if event_filter is not None and not event_filter(row):
            continue
        code = _currency(row.get("currency"))
        if code is None:
            uncertainty.add("unsupported_or_missing_currency")
            continue
        amount = _amount(row.get(amount_key), scale=scale)
        if amount is None:
            uncertainty.add("amount_scale_unrepresentable")
            continue
        direction = str(row.get("direction") or "credit").lower()
        if signed and (
            direction in {"debit", "reversal"}
            or str(row.get("event_kind") or "").lower() == "reversal"
        ):
            amount = -amount
        totals[code] += amount
        included.append(row)
    complete = not uncertainty
    provenance = _source(table, included, now=now, complete=complete, reason=next(iter(uncertainty), None))
    return dict(totals), provenance, uncertainty


def _money(amount: int, currency: str, *, scale: int, source_count: int) -> dict[str, Any]:
    return {"amount": amount, "scale": scale, "currency": currency, "source_count": source_count}


class ProfitCenterStore:
    """Read existing event sources; never writes, fetches FX or calls providers."""

    def __init__(self, data_client: Any) -> None:
        self._data_client = data_client

    async def _read(
        self,
        table: str,
        *,
        workspace_id: UUID,
        project_id: UUID,
        period_start: datetime,
        period_end: datetime,
        trace_id: str,
        occurred_column: str = "occurred_at",
        select: str = "*",
        project_scoped: bool = True,
    ) -> tuple[list[dict[str, Any]], bool]:
        params = [
            ("select", select),
            ("workspace_id", f"eq.{workspace_id}"),
            (occurred_column, f"gte.{period_start.isoformat()}"),
            (occurred_column, f"lt.{period_end.isoformat()}"),
            ("limit", "10000"),
        ]
        if project_scoped:
            params.insert(2, ("project_id", f"eq.{project_id}"))
        try:
            return await self._data_client.rows(table, params, trace_id=trace_id), True
        except (ApiProblem, KeyError, TimeoutError, ConnectionError):
            return [], False

    async def project_profit_center(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID,
        period_start: datetime,
        period_end: datetime,
        trace_id: str,
    ) -> dict[str, Any]:
        if period_end <= period_start:
            raise ApiProblem(422, "invalid_profit_period", "Profit Center period is invalid")
        now = datetime.now(UTC)
        sources: dict[str, tuple[list[dict[str, Any]], bool]] = {}
        for table, column in (
            ("conversion_events", "occurred_at"),
            ("attribution_results", "computed_at"),
            ("payout_events", "occurred_at"),
            ("cost_events", "occurred_at"),
            ("content_cost_events", "created_at"),
            ("exchange_rates", "observed_at"),
            ("project_economics_snapshots", "captured_at"),
        ):
            sources[table] = await self._read(
                table,
                workspace_id=workspace_id,
                project_id=project_id,
                period_start=period_start,
                period_end=period_end,
                trace_id=trace_id,
                occurred_column=column,
                project_scoped=table != "exchange_rates",
            )

        conversion_rows, conversion_available = sources["conversion_events"]
        attribution_rows, attribution_available = sources["attribution_results"]
        payout_rows, payout_available = sources["payout_events"]
        cost_rows, cost_available = sources["cost_events"]
        content_rows, content_available = sources["content_cost_events"]
        fx_rows, fx_available = sources["exchange_rates"]
        snapshot_rows, snapshot_available = sources["project_economics_snapshots"]

        conversion_uncertainty: set[str] = set()
        total = attributed = unknown = pending = reversed_count = 0
        for row in conversion_rows:
            status = str(row.get("status") or "").lower()
            if status == "reversed":
                reversed_count += 1
            elif status == "pending":
                pending += 1
            else:
                total += 1
        total = len(conversion_rows)
        for row in attribution_rows:
            status = str(row.get("attribution_status") or "").lower()
            if status == "attributed":
                attributed += 1
            elif status in {"attribution_unknown", "source_conflict"}:
                unknown += 1
        if attribution_rows and total and attributed + unknown > total:
            conversion_uncertainty.add("attribution_scope_incomplete")
        conversion_status = "unavailable" if not conversion_available or not attribution_available else ("empty" if not conversion_rows else ("partial" if conversion_uncertainty or not attribution_rows else "ready"))
        conversion_block = {
            "status": conversion_status,
            "total": total,
            "attributed": attributed,
            "attribution_unknown": unknown,
            "pending": pending,
            "reversed": reversed_count,
            "coverage": (attributed / (attributed + unknown)) if attributed + unknown else None,
            "provenance": (
                _source("conversion_events", conversion_rows, now=now),
                _source("attribution_results", attribution_rows, now=now),
            ),
            "uncertainty": tuple(sorted(conversion_uncertainty)),
        }

        revenue_totals, revenue_source, revenue_uncertainty = _aggregate(
            conversion_rows,
            amount_key="value_amount",
            scale=_DECIMAL_SCALE,
            table="conversion_events",
            now=now,
            event_filter=lambda row: str(row.get("status") or "").lower() in {"approved", "paid"},
        )
        if any(
            str(row.get("value_amount") or "").strip()
            for row in conversion_rows
            if str(row.get("status") or "").lower() in {"approved", "paid"}
        ):
            # Conversion value is an observed event value, not a settled
            # payout. Keep it separate and prevent it from becoming a silent
            # profit claim.
            revenue_uncertainty.add("conversion_value_not_settled_payout")
        payout_totals, payout_source, payout_uncertainty = _aggregate(
            payout_rows,
            amount_key="amount",
            scale=_DECIMAL_SCALE,
            table="payout_events",
            now=now,
            signed=True,
            event_filter=lambda row: str(row.get("status") or "").lower() in {"confirmed", "reversed"},
        )
        cost_totals, cost_source, cost_uncertainty = _aggregate(
            cost_rows,
            amount_key="amount",
            scale=_DECIMAL_SCALE,
            table="cost_events",
            now=now,
            signed=True,
            event_filter=lambda row: (
                str(row.get("event_kind") or "source").lower() == "source"
                and str(row.get("status") or "incurred").lower() in {"incurred", "credited"}
            ),
        )
        content_totals, content_source, content_uncertainty = _aggregate(
            content_rows,
            amount_key="amount_minor",
            scale=0,
            table="content_cost_events",
            now=now,
            signed=True,
            event_filter=lambda row: str(row.get("event_kind") or "incurred").lower() == "incurred",
        )
        if any(
            str(row.get("status") or "").lower() in {"estimated", "committed", "voided"}
            for row in cost_rows
        ):
            cost_uncertainty.add("forecast_or_voided_cost_excluded")
        if any(
            str(row.get("event_kind") or "").lower() != "source"
            for row in cost_rows
        ):
            cost_uncertainty.add("adjustment_sign_unavailable")
        if any(
            str(row.get("event_kind") or "").lower() in {"adjustment", "allocated"}
            for row in content_rows
        ):
            content_uncertainty.add("adjustment_or_allocation_not_in_actual_total")

        def block(
            totals: dict[str, int],
            available: bool,
            source: dict[str, Any],
            uncertainty: set[str],
            *,
            scale: int,
        ) -> dict[str, Any]:
            status = "unavailable" if not available else ("partial" if uncertainty else ("empty" if not totals else "ready"))
            return {
                "status": status,
                "amounts": tuple(
                    _money(amount, currency, scale=scale, source_count=source["source_count"])
                    for currency, amount in sorted(totals.items())
                ),
                "provenance": (source,),
                "uncertainty": tuple(sorted(uncertainty)),
            }

        revenue_block = block(revenue_totals, conversion_available, revenue_source, revenue_uncertainty, scale=_DECIMAL_SCALE)
        payout_block = block(payout_totals, payout_available, payout_source, payout_uncertainty, scale=_DECIMAL_SCALE)
        cost_block = block(cost_totals, cost_available, cost_source, cost_uncertainty, scale=_DECIMAL_SCALE)
        content_block = block(content_totals, content_available, content_source, content_uncertainty, scale=0)

        all_currencies = set(payout_totals) | set(cost_totals) | set(content_totals)
        mixed_currency = len(all_currencies) > 1
        uncertainty: set[str] = set().union(revenue_uncertainty, payout_uncertainty, cost_uncertainty, content_uncertainty)
        if mixed_currency:
            uncertainty.add("mixed_currency_requires_exchange_rate")
        # The current migration-22 exchange_rates table has no confirmation
        # column.  We therefore accept a rate only when an adapter explicitly
        # supplies both confirmed=true and a snapshot_id; ordinary rows remain
        # honest unavailable evidence.
        confirmed_fx = [
            row for row in fx_rows
            if row.get("confirmed") is True and row.get("snapshot_id") and _timestamp(row.get("observed_at"))
        ]
        if mixed_currency and confirmed_fx:
            uncertainty.discard("mixed_currency_requires_exchange_rate")
            # A confirmed pair is evidence, but this contract deliberately
            # has no owner-selected reporting currency.  Do not silently
            # choose one and fabricate a cross-currency total.
            uncertainty.add("mixed_currency_target_not_declared")
        elif mixed_currency:
            uncertainty.add("mixed_currency_requires_exchange_rate")
        if fx_available and fx_rows and not confirmed_fx and mixed_currency:
            uncertainty.add("exchange_rate_confirmation_unavailable")
        if not fx_available and mixed_currency:
            uncertainty.add("exchange_rate_source_unavailable")

        currencies = sorted(all_currencies)
        profit_amounts: list[dict[str, Any]] = []
        for currency in currencies:
            # Payout/cost totals were already scaled by ``_DECIMAL_SCALE``;
            # content_cost_events are explicit minor units at scale zero and
            # are aligned only at this same-currency boundary.
            payout = payout_totals.get(currency, 0)
            cost = cost_totals.get(currency, 0)
            content = content_totals.get(currency, 0) * (10 ** _DECIMAL_SCALE)
            profit_amounts.append(_money(payout - cost - content, currency, scale=_DECIMAL_SCALE, source_count=0))
        profit_status = "unavailable" if not payout_available or not cost_available or not content_available else ("partial" if uncertainty else ("empty" if not profit_amounts else "ready"))
        profit_block = {
            "status": profit_status,
            "amounts": tuple(profit_amounts),
            "provenance": (payout_source, cost_source, content_source),
            "uncertainty": tuple(sorted(uncertainty)),
        }

        ratios: dict[str, Any] = {}
        for name, numerator_totals in (("roi", {item["currency"]: item["amount"] for item in profit_amounts}), ("roas", payout_totals)):
            common = sorted(set(numerator_totals) & set(cost_totals))
            if len(common) != 1 or mixed_currency or not common:
                ratios[name] = {"status": "unavailable", "uncertainty": tuple(sorted(uncertainty or {"incomparable_currency_or_period"}))}
                continue
            currency = common[0]
            denominator = cost_totals[currency]
            if denominator <= 0:
                ratios[name] = {"status": "unavailable", "uncertainty": ("non_positive_denominator",)}
                continue
            numerator = numerator_totals[currency]
            ratios[name] = {
                "status": "available",
                "numerator": _money(numerator, currency, scale=_DECIMAL_SCALE, source_count=0),
                "denominator": _money(denominator, currency, scale=_DECIMAL_SCALE, source_count=0),
                "value": numerator / denominator,
                "uncertainty": (),
            }

        source_available = {
            "conversion_events": conversion_available,
            "attribution_results": attribution_available,
            "payout_events": payout_available,
            "cost_events": cost_available,
            "content_cost_events": content_available,
            "exchange_rates": fx_available,
            "project_economics_snapshots": snapshot_available,
        }
        all_sources_empty = all(not rows for rows, _ in sources.values())
        unavailable_count = sum(not available for available in source_available.values())
        overall = "unavailable" if unavailable_count == len(source_available) else ("empty" if all_sources_empty and unavailable_count == 0 else ("partial" if unavailable_count or uncertainty else "ready"))
        snapshot_provenance = _source("project_economics_snapshots", snapshot_rows, now=now)
        if snapshot_rows:
            latest_snapshot = max(snapshot_rows, key=lambda row: _timestamp(row.get("captured_at")) or datetime.min.replace(tzinfo=UTC))
            if str(latest_snapshot.get("confidence") or "").lower() != "high":
                uncertainty.add("snapshot_confidence_not_high")
            if _freshness(_timestamp(latest_snapshot.get("captured_at")), now=now) == "stale":
                uncertainty.add("snapshot_stale")
        return {
            "status": overall,
            "workspace_id": workspace_id,
            "project_id": project_id,
            "period_start": period_start,
            "period_end": period_end,
            "revenue": revenue_block,
            "payouts": payout_block,
            "costs": cost_block,
            "content_costs": content_block,
            "profit": profit_block,
            "conversions": conversion_block,
            "roi": ratios["roi"],
            "roas": ratios["roas"],
            "provenance": tuple(
                (
                    revenue_source,
                    payout_source,
                    cost_source,
                    content_source,
                    _source("exchange_rates", confirmed_fx or fx_rows, now=now),
                    snapshot_provenance,
                )
            ),
            "uncertainty": tuple(sorted(uncertainty)),
            "availability": {name: "available" if available else "unavailable" for name, available in source_available.items()},
            "generated_at": now,
            "audit": {"source": "read_only", "actor_id": None, "occurred_at": None},
        }
