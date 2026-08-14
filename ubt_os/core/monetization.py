"""Provider-neutral, versioned monetization contracts for the Core."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ubt_os.api.money_contracts import Money, compare_costs
from ubt_os.core.money_rounding import RoundingPolicy, apply_share


class MonetizationModelKey(StrEnum):
    CPL = "CPL"
    CPA = "CPA"
    CPS = "CPS"
    REVENUE_SHARE = "REV_SHARE"
    CPC = "CPC"
    CPM = "CPM"
    FIXED_REWARD = "FIXED_REWARD"
    DIRECT_LEAD = "DIRECT_LEAD"
    MARGIN = "MARGIN"
    SUBSCRIPTION = "SUBSCRIPTION"
    CUSTOM = "CUSTOM"


class CalculationStatus(StrEnum):
    CALCULATED = "calculated"
    UNKNOWN = "unknown"
    PARTIAL = "partial"
    CORRECTION = "correction"
    REVERSAL = "reversal"


@dataclass(frozen=True, slots=True)
class MonetizationModelSpec:
    key: MonetizationModelKey
    version: int
    calculation_kind: str
    attribution_requirements: tuple[str, ...]
    supports_revenue: bool
    supports_cost: bool


@dataclass(frozen=True, slots=True)
class CalculationInput:
    quantity: int = 1
    unit_amount: Money | None = None
    revenue: Money | None = None
    cost: Money | None = None
    attribution_complete: bool = True
    occurred_at: str | None = None
    sale: bool = False
    click: bool = False
    impressions: int | None = None
    direct_lead: bool = False
    custom_config: dict[str, object] | None = None
    correction_of: str | None = None
    reversal_of: str | None = None
    share_bps: int | None = None


@dataclass(frozen=True, slots=True)
class CalculationResult:
    status: CalculationStatus
    revenue: Money | None = None
    cost: Money | None = None
    profit: Money | None = None
    reason: str | None = None
    source_event_id: str | None = None
    #: What rounding discarded, when the calculation was not exact. A share of
    #: 33.33% is not a whole number of minor units, and a result that reports
    #: only the rounded figure hides the difference instead of accounting for
    #: it. `None` means the calculation was exact.
    rounding_note: str | None = None


_SPECS = {
    MonetizationModelKey.CPL: ("unit_amount", ("source_event_id", "occurred_at"), True, True),
    MonetizationModelKey.CPA: ("unit_amount", ("source_event_id", "occurred_at"), True, True),
    MonetizationModelKey.CPS: ("unit_amount", ("source_event_id", "occurred_at", "sale"), True, True),
    MonetizationModelKey.REVENUE_SHARE: ("revenue_share", ("source_event_id", "occurred_at", "revenue"), True, True),
    MonetizationModelKey.CPC: ("unit_amount", ("source_event_id", "occurred_at", "click"), True, True),
    MonetizationModelKey.CPM: ("cpm", ("source_event_id", "occurred_at", "impressions"), True, True),
    MonetizationModelKey.FIXED_REWARD: ("unit_amount", ("source_event_id", "occurred_at"), True, True),
    MonetizationModelKey.DIRECT_LEAD: ("unit_amount", ("source_event_id", "occurred_at", "direct_lead"), True, True),
    MonetizationModelKey.MARGIN: ("margin", ("source_event_id", "occurred_at", "revenue", "cost"), True, True),
    MonetizationModelKey.SUBSCRIPTION: ("subscription", ("source_event_id", "occurred_at", "revenue"), True, True),
    MonetizationModelKey.CUSTOM: ("custom", ("source_event_id", "occurred_at", "custom_config"), True, True),
}


def _spec(key: MonetizationModelKey) -> MonetizationModelSpec:
    kind, requirements, revenue, cost = _SPECS[key]
    return MonetizationModelSpec(key, 1, kind, requirements, revenue, cost)


class MonetizationRegistry:
    """Closed, versioned registry; providers cannot add model semantics."""

    def __init__(self, *, test_only: bool = False, rounding_policy: RoundingPolicy = RoundingPolicy.FLOOR) -> None:
        self.test_only = test_only
        #: Chosen explicitly rather than implied by an operator. FLOOR is the
        #: default because it is what this registry already did; the owner can
        #: change it before real financial operation without a code change.
        self.rounding_policy = rounding_policy
        self._models = {key.value: _spec(key) for key in _SPECS}

    @property
    def model_keys(self) -> tuple[str, ...]:
        return tuple(self._models)

    def resolve(self, key: str) -> MonetizationModelSpec:
        try:
            return self._models[key.strip().upper()]
        except KeyError:
            raise LookupError("Monetization model is not registered") from None

    @staticmethod
    def _partial(reason: str, source_event_id: str | None) -> CalculationResult:
        return CalculationResult(CalculationStatus.PARTIAL, reason=reason, source_event_id=source_event_id)

    def calculate(self, key: str, event: CalculationInput, *, source_event_id: str | None = None) -> CalculationResult:
        try:
            spec = self.resolve(key)
        except LookupError:
            return CalculationResult(CalculationStatus.UNKNOWN, reason="unknown_monetization_model", source_event_id=source_event_id)
        if event.correction_of:
            return CalculationResult(CalculationStatus.CORRECTION, reason="correction_of_previous_event", source_event_id=event.correction_of)
        if event.reversal_of:
            return CalculationResult(CalculationStatus.REVERSAL, reason="reversal_of_previous_event", source_event_id=event.reversal_of)
        if not event.attribution_complete or not source_event_id or not event.occurred_at:
            return self._partial("attribution_incomplete", source_event_id)
        required = set(spec.attribution_requirements)
        evidence = {
            "sale": event.sale,
            "click": event.click,
            "impressions": event.impressions is not None,
            "direct_lead": event.direct_lead,
            "custom_config": event.custom_config is not None,
        }
        missing = sorted(item for item in required if item in evidence and not evidence[item])
        if missing:
            return self._partial(f"attribution_evidence_missing:{missing[0]}", source_event_id)
        if event.quantity <= 0:
            return self._partial("quantity_missing", source_event_id)
        if event.revenue and event.cost and event.revenue.currency != event.cost.currency:
            comparison = compare_costs(event.revenue, event.cost)
            return self._partial(comparison.uncertainty[0], source_event_id)

        if spec.calculation_kind in {"revenue_share", "subscription", "margin"} and event.revenue is None:
            return self._partial("revenue_missing", source_event_id)
        if spec.calculation_kind == "margin" and event.cost is None:
            return self._partial("cost_missing", source_event_id)
        if spec.calculation_kind == "custom" and event.unit_amount is None and event.revenue is None:
            return self._partial("custom_config_missing", source_event_id)
        if spec.calculation_kind not in {"revenue_share", "subscription", "margin", "custom"} and event.unit_amount is None and event.revenue is None:
            return self._partial("amount_missing", source_event_id)

        revenue = event.revenue
        if revenue is None and event.unit_amount is not None:
            multiplier = event.quantity
            if spec.calculation_kind == "cpm":
                impressions = event.impressions if event.impressions is not None else event.quantity
                multiplier = impressions // 1000
                if impressions < 1000:
                    return self._partial("impressions_below_cpm_unit", source_event_id)
            revenue = Money(amount=event.unit_amount.amount * multiplier, scale=event.unit_amount.scale, currency=event.unit_amount.currency)
        rounding_note: str | None = None
        if spec.calculation_kind == "revenue_share":
            if event.share_bps is None or not 0 <= event.share_bps <= 10_000:
                return self._partial("share_rate_missing", source_event_id)
            assert revenue is not None
            # Same arithmetic as before — FLOOR keeps every existing number —
            # but the remainder is now reported instead of vanishing.
            share = apply_share(revenue, event.share_bps, policy=self.rounding_policy)
            revenue = share.amount
            rounding_note = share.remainder_note
        profit = None
        if spec.calculation_kind == "margin" and revenue is not None and event.cost is not None:
            if revenue.scale != event.cost.scale:
                return self._partial("mixed_scale_requires_normalization", source_event_id)
            profit = Money(amount=revenue.amount - event.cost.amount, scale=revenue.scale, currency=revenue.currency)
        return CalculationResult(CalculationStatus.CALCULATED, revenue=revenue, cost=event.cost, profit=profit, source_event_id=source_event_id, rounding_note=rounding_note)


PRODUCTION_MONETIZATION_REGISTRY = MonetizationRegistry()


def test_registry() -> MonetizationRegistry:
    return MonetizationRegistry(test_only=True)
