"""Provider-neutral, versioned monetization contracts for the Core."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ubt_os.api.money_contracts import Money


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
    correction_of: str | None = None
    reversal_of: str | None = None


@dataclass(frozen=True, slots=True)
class CalculationResult:
    status: CalculationStatus
    revenue: Money | None = None
    cost: Money | None = None
    reason: str | None = None
    source_event_id: str | None = None


_REQUIRED_KEYS = (
    MonetizationModelKey.CPL,
    MonetizationModelKey.CPA,
    MonetizationModelKey.CPS,
    MonetizationModelKey.REVENUE_SHARE,
    MonetizationModelKey.CPC,
    MonetizationModelKey.CPM,
    MonetizationModelKey.FIXED_REWARD,
    MonetizationModelKey.DIRECT_LEAD,
    MonetizationModelKey.MARGIN,
    MonetizationModelKey.SUBSCRIPTION,
    MonetizationModelKey.CUSTOM,
)


def _spec(key: MonetizationModelKey) -> MonetizationModelSpec:
    return MonetizationModelSpec(
        key=key,
        version=1,
        attribution_requirements=("source_event_id", "occurred_at"),
        supports_revenue=True,
        supports_cost=True,
    )


class MonetizationRegistry:
    """Closed registry; production code can only resolve declared model keys."""

    def __init__(self, *, test_only: bool = False) -> None:
        self.test_only = test_only
        self._models = {key.value: _spec(key) for key in _REQUIRED_KEYS}

    @property
    def model_keys(self) -> tuple[str, ...]:
        return tuple(self._models)

    def resolve(self, key: str) -> MonetizationModelSpec:
        normalized = key.strip().upper()
        try:
            return self._models[normalized]
        except KeyError:
            raise LookupError("Monetization model is not registered") from None

    def calculate(
        self,
        key: str,
        event: CalculationInput,
        *,
        source_event_id: str | None = None,
    ) -> CalculationResult:
        try:
            spec = self.resolve(key)
        except LookupError:
            return CalculationResult(
                status=CalculationStatus.UNKNOWN,
                reason="unknown_monetization_model",
                source_event_id=source_event_id,
            )
        if event.correction_of:
            return CalculationResult(
                status=CalculationStatus.CORRECTION,
                reason="correction_of_previous_event",
                source_event_id=event.correction_of,
            )
        if event.reversal_of:
            return CalculationResult(
                status=CalculationStatus.REVERSAL,
                reason="reversal_of_previous_event",
                source_event_id=event.reversal_of,
            )
        if not event.attribution_complete:
            return CalculationResult(
                status=CalculationStatus.PARTIAL,
                reason="attribution_incomplete",
                source_event_id=source_event_id,
            )
        if event.quantity <= 0:
            return CalculationResult(
                status=CalculationStatus.PARTIAL,
                reason="quantity_missing",
                source_event_id=source_event_id,
            )
        if spec.supports_revenue and event.revenue is None and event.unit_amount is None:
            return CalculationResult(
                status=CalculationStatus.PARTIAL,
                reason="amount_missing",
                source_event_id=source_event_id,
            )
        revenue = event.revenue
        if revenue is None and event.unit_amount is not None:
            revenue = Money(
                amount=event.unit_amount.amount * event.quantity,
                scale=event.unit_amount.scale,
                currency=event.unit_amount.currency,
            )
        return CalculationResult(
            status=CalculationStatus.CALCULATED,
            revenue=revenue,
            cost=event.cost if spec.supports_cost else None,
            source_event_id=source_event_id,
        )


PRODUCTION_MONETIZATION_REGISTRY = MonetizationRegistry()


def test_registry() -> MonetizationRegistry:
    """Return an isolated fake registry for contract tests only."""
    return MonetizationRegistry(test_only=True)
