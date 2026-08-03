"""R1 typed monetization registry contract tests."""
from __future__ import annotations

import pytest

from ubt_os.api.money_contracts import Money
from ubt_os.core.monetization import (
    CalculationInput,
    CalculationStatus,
    MonetizationModelKey,
    MonetizationRegistry,
)


ALL_MODELS = tuple(item.value for item in MonetizationModelKey)


@pytest.mark.parametrize("model_key", ALL_MODELS)
def test_every_required_model_has_typed_calculation(model_key: str) -> None:
    registry = MonetizationRegistry()
    result = registry.calculate(
        model_key,
        CalculationInput(
            quantity=2,
            unit_amount=Money(amount=10, scale=0, currency="USD"),
        ),
        source_event_id="evt-1",
    )
    assert result.status is CalculationStatus.CALCULATED
    assert result.revenue == Money(amount=20, scale=0, currency="USD")


def test_unknown_and_partial_states_are_explicit() -> None:
    registry = MonetizationRegistry()
    assert registry.calculate("NOT_REGISTERED", CalculationInput()).status is CalculationStatus.UNKNOWN
    assert (
        registry.calculate(
            "CPL", CalculationInput(attribution_complete=False)
        ).status
        is CalculationStatus.PARTIAL
    )


def test_corrections_and_reversals_are_not_recomputed_as_new_revenue() -> None:
    registry = MonetizationRegistry()
    correction = registry.calculate(
        "CPS", CalculationInput(correction_of="evt-original")
    )
    reversal = registry.calculate(
        "CPS", CalculationInput(reversal_of="evt-original")
    )
    assert correction.status is CalculationStatus.CORRECTION
    assert reversal.status is CalculationStatus.REVERSAL


def test_registry_is_closed_and_provider_neutral() -> None:
    registry = MonetizationRegistry()
    assert set(registry.model_keys) == set(ALL_MODELS)
    with pytest.raises(LookupError):
        registry.resolve("some_affiliate_sdk")
