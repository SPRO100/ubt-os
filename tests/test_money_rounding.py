"""Explicit rounding for fractional money.

The property that matters most: nothing is discarded silently. A share that
cannot be expressed in whole minor units must say so, whichever policy is in
force.
"""
from __future__ import annotations

from fractions import Fraction

import pytest

from ubt_os.api.money_contracts import Money
from ubt_os.core.money_rounding import (
    BPS_DENOMINATOR,
    InexactResult,
    RoundingPolicy,
    ShareResult,
    accumulated_drift,
    apply_share,
    split_amount,
)
from ubt_os.core.monetization import CalculationInput, MonetizationRegistry


def _money(amount: int, scale: int = 0, currency: str = "USD") -> Money:
    return Money(amount=amount, scale=scale, currency=currency)


# --- nothing is discarded silently ------------------------------------------


def test_an_inexact_share_reports_its_remainder() -> None:
    """33.33% of 100 is not 33; it is 33 and a third."""
    result = apply_share(_money(100), 3333)
    assert result.amount.amount == 33
    assert result.remainder == Fraction(33, 100)
    assert result.exact is False
    assert result.remainder_note == "rounded_down_by_33/100_minor_units"


def test_an_exact_share_reports_no_remainder() -> None:
    result = apply_share(_money(100), 5000)
    assert result.amount.amount == 50
    assert result.exact is True
    assert result.remainder_note is None


def test_a_zero_share_is_exact() -> None:
    result = apply_share(_money(100), 0)
    assert result.amount.amount == 0 and result.exact is True


def test_a_full_share_returns_the_whole_amount() -> None:
    result = apply_share(_money(100), BPS_DENOMINATOR)
    assert result.amount.amount == 100 and result.exact is True


# --- the default preserves the behaviour that existed before ----------------


def test_the_default_policy_is_floor_so_no_existing_number_changes() -> None:
    """Introducing this module must not move a single figure."""
    for amount in (1, 7, 99, 100, 12_345):
        for bps in (1, 333, 2500, 3333, 6667, 9999):
            expected = amount * bps // BPS_DENOMINATOR
            assert apply_share(_money(amount), bps).amount.amount == expected


# --- policies ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("policy", "expected"),
    [
        (RoundingPolicy.FLOOR, 33),
        (RoundingPolicy.HALF_UP, 33),
        (RoundingPolicy.HALF_EVEN, 33),
    ],
)
def test_a_third_rounds_the_same_way_under_every_nearest_policy(policy, expected) -> None:
    assert apply_share(_money(100), 3333, policy=policy).amount.amount == expected


def test_half_up_and_half_even_differ_exactly_on_a_half() -> None:
    half = _money(1)  # 50% of 1 minor unit is exactly one half
    assert apply_share(half, 5000, policy=RoundingPolicy.HALF_UP).amount.amount == 1
    assert apply_share(half, 5000, policy=RoundingPolicy.HALF_EVEN).amount.amount == 0
    # 50% of 3 is 1.5; half-even goes to the even neighbour, which is 2
    assert apply_share(_money(3), 5000, policy=RoundingPolicy.HALF_EVEN).amount.amount == 2


def test_half_up_rounds_a_clear_majority_upwards() -> None:
    assert apply_share(_money(100), 6667, policy=RoundingPolicy.HALF_UP).amount.amount == 67
    assert apply_share(_money(100), 6667, policy=RoundingPolicy.FLOOR).amount.amount == 66


def test_exact_only_refuses_rather_than_inventing_precision() -> None:
    """The same instinct compare_costs already had for exchange rates."""
    with pytest.raises(InexactResult):
        apply_share(_money(100), 3333, policy=RoundingPolicy.EXACT_ONLY)
    assert apply_share(_money(100), 5000, policy=RoundingPolicy.EXACT_ONLY).amount.amount == 50


def test_a_negative_amount_floors_towards_negative_infinity() -> None:
    """Floor must keep meaning floor; truncation towards zero is a different rule."""
    assert apply_share(_money(-100), 3333, policy=RoundingPolicy.FLOOR).amount.amount == -34


# --- currency and scale are preserved ---------------------------------------


@pytest.mark.parametrize("currency", ["USDT", "USD", "RUB"])
def test_the_currency_survives_the_share(currency: str) -> None:
    result = apply_share(_money(100, currency=currency), 2500)
    assert result.amount.currency == currency


def test_the_scale_is_not_quietly_changed_to_hide_the_rounding() -> None:
    result = apply_share(_money(100, scale=2), 3333)
    assert result.amount.scale == 2


def test_an_out_of_range_share_is_refused() -> None:
    for bps in (-1, BPS_DENOMINATOR + 1):
        with pytest.raises(ValueError):
            apply_share(_money(100), bps)


# --- splitting --------------------------------------------------------------


def test_a_split_returns_what_is_left_rather_than_hiding_it() -> None:
    """Who gets the leftover is a business decision, not a rounding detail."""
    parts, leftover = split_amount(_money(100), (3333, 3333, 3333))
    assert [part.amount for part in parts] == [33, 33, 33]
    assert leftover.amount == 1


def test_an_exact_split_leaves_nothing() -> None:
    parts, leftover = split_amount(_money(100), (5000, 5000))
    assert [part.amount for part in parts] == [50, 50]
    assert leftover.amount == 0


def test_a_partial_split_leaves_the_undistributed_share() -> None:
    parts, leftover = split_amount(_money(100), (2500,))
    assert parts[0].amount == 25 and leftover.amount == 75


def test_weights_beyond_the_whole_are_refused() -> None:
    with pytest.raises(ValueError):
        split_amount(_money(100), (6000, 6000))
    with pytest.raises(ValueError):
        split_amount(_money(100), ())


# --- drift ------------------------------------------------------------------


def test_repeated_rounding_drift_can_be_measured_before_it_happens() -> None:
    """A third lost a thousand times is not a rounding detail."""
    drift = accumulated_drift(_money(100), 3333, 1000)
    assert drift == Fraction(330)


def test_an_exact_share_never_drifts() -> None:
    assert accumulated_drift(_money(100), 5000, 1_000_000) == 0


def test_a_negative_application_count_is_refused() -> None:
    with pytest.raises(ValueError):
        accumulated_drift(_money(100), 3333, -1)


# --- the monetization registry uses it --------------------------------------


def _revenue_share(registry: MonetizationRegistry, revenue: Money, share_bps: int):
    return registry.calculate(
        "REV_SHARE",
        CalculationInput(revenue=revenue, share_bps=share_bps, occurred_at="2026-01-01T00:00:00Z"),
        source_event_id="event-1",
    )


def test_the_registry_reports_the_rounding_it_performed() -> None:
    result = _revenue_share(MonetizationRegistry(), _money(100), 3333)
    assert result.revenue is not None and result.revenue.amount == 33
    assert result.rounding_note == "rounded_down_by_33/100_minor_units"


def test_an_exact_registry_calculation_carries_no_note() -> None:
    result = _revenue_share(MonetizationRegistry(), _money(100), 5000)
    assert result.revenue is not None and result.revenue.amount == 50
    assert result.rounding_note is None


def test_the_registry_policy_is_configurable_without_a_code_change() -> None:
    registry = MonetizationRegistry(rounding_policy=RoundingPolicy.HALF_UP)
    assert registry.rounding_policy is RoundingPolicy.HALF_UP
    result = _revenue_share(registry, _money(100), 6667)
    assert result.revenue is not None and result.revenue.amount == 67


def test_the_registry_default_is_unchanged_from_before() -> None:
    assert MonetizationRegistry().rounding_policy is RoundingPolicy.FLOOR
    result = _revenue_share(MonetizationRegistry(), _money(100), 6667)
    assert result.revenue is not None and result.revenue.amount == 66


def test_a_share_result_is_immutable() -> None:
    result = apply_share(_money(100), 2500)
    assert isinstance(result, ShareResult)
    with pytest.raises(AttributeError):
        result.amount = _money(1)  # type: ignore[misc]
