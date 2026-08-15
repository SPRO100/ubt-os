"""Deterministic, provider-neutral reporting contracts for control surfaces.

The core intentionally consumes immutable repository snapshots.  Runtime
workers may later provide snapshots, but this module never performs I/O,
currency conversion, scheduling, or delivery.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Iterable

from ubt_os.api.money_contracts import BASE_CURRENCY_CODES, Money, compare_costs, format_money


class ReportPeriod(StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"
    ON_DEMAND = "on_demand"


class ReportConfidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass(frozen=True, slots=True)
class ReportRecord:
    record_id: str
    project_id: str
    occurred_at: datetime
    revenue: Money | None = None
    cost: Money | None = None
    conversion_count: int = 0
    source: str | None = None
    complete: bool = True


@dataclass(frozen=True, slots=True)
class ReportSnapshot:
    report_id: str
    project_id: str
    period: ReportPeriod
    record_count: int
    conversion_count: int
    revenue_by_currency: tuple[tuple[str, int], ...]
    cost_by_currency: tuple[tuple[str, int], ...]
    confidence: ReportConfidence
    missing_data: tuple[str, ...]
    uncertainty: tuple[str, ...]
    state: str
    coverage: float | None = None
    attribution_unknown: int = 0
    pending_conversions: int = 0
    sample_size: int = 0

    @property
    def no_data(self) -> bool:
        return self.record_count == 0


class ReportingCore:
    """Build reproducible reports from project-scoped canonical records."""

    def build(
        self,
        *,
        report_id: str,
        project_id: str,
        period: ReportPeriod,
        records: Iterable[ReportRecord],
        expected_sources: Iterable[str] = (),
        stale: bool = False,
        period_start: datetime | None = None,
        period_end: datetime | None = None,
    ) -> ReportSnapshot:
        source_records = tuple(records)
        if period_start is None and period_end is None and period in {ReportPeriod.DAILY, ReportPeriod.WEEKLY}:
            project_records = tuple(item for item in source_records if item.project_id == project_id)
            if project_records:
                anchor = max(item.occurred_at for item in project_records)
                if period == ReportPeriod.DAILY:
                    period_start = anchor.replace(hour=0, minute=0, second=0, microsecond=0)
                    period_end = period_start + timedelta(days=1)
                else:
                    period_start = (anchor - timedelta(days=anchor.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
                    period_end = period_start + timedelta(days=7)
        if period_start is not None and period_end is not None and period_end <= period_start:
            raise ValueError("report period must be positive")
        scoped = tuple(
            item
            for item in source_records
            if item.project_id == project_id
            and (period_start is None or item.occurred_at >= period_start)
            and (period_end is None or item.occurred_at < period_end)
        )
        missing = set(expected_sources) - {item.source for item in scoped if item.source}
        currencies = {money.currency for item in scoped for money in (item.revenue, item.cost) if money}
        unsupported = currencies - set(BASE_CURRENCY_CODES)
        if unsupported:
            missing.add("unsupported_currency_boundary")
        uncertainty: set[str] = set()
        revenues: dict[str, int] = {}
        costs: dict[str, int] = {}
        for item in scoped:
            if not item.complete:
                missing.add("incomplete_record")
            if item.revenue:
                revenues[item.revenue.currency] = revenues.get(item.revenue.currency, 0) + item.revenue.amount
            if item.cost:
                costs[item.cost.currency] = costs.get(item.cost.currency, 0) + item.cost.amount
        if len(currencies) > 1:
            uncertainty.add("mixed_currency_requires_exchange_rate")
        confidence = ReportConfidence.HIGH
        if missing or uncertainty or stale:
            confidence = ReportConfidence.LOW if (missing and stale) else ReportConfidence.MEDIUM
        state = "no_data" if not scoped else ("stale" if stale else ("partial" if missing or uncertainty else "ready"))
        return ReportSnapshot(
            report_id=report_id,
            project_id=project_id,
            period=period,
            record_count=len(scoped),
            conversion_count=sum(item.conversion_count for item in scoped),
            revenue_by_currency=tuple(sorted(revenues.items())),
            cost_by_currency=tuple(sorted(costs.items())),
            confidence=confidence,
            missing_data=tuple(sorted(missing)),
            uncertainty=tuple(sorted(uncertainty)),
            state=state,
            coverage=(sum(1 for item in scoped if item.complete) / len(scoped)) if scoped else None,
            attribution_unknown=sum(1 for item in scoped if not item.source),
            pending_conversions=sum(1 for item in scoped if not item.complete),
            sample_size=len(scoped),
        )

    @staticmethod
    def compare_costs(left: Money, right: Money) -> tuple[bool, int | None, tuple[str, ...]]:
        result = compare_costs(left, right)
        return result.comparable, result.cost_score, result.uncertainty

    @staticmethod
    def render_money(value: Money) -> str:
        return format_money(value)
