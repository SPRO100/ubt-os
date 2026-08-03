"""R1 currency, explicit money and honest comparison contracts."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from ubt_os.api.money_contracts import (
    BASE_CURRENCY_CODES,
    ExchangeRateSnapshot,
    Money,
    compare_costs,
    format_money,
)


@pytest.mark.parametrize("currency", BASE_CURRENCY_CODES)
def test_base_currency_codes_are_accepted(currency: str) -> None:
    assert Money(amount=1, scale=0, currency=currency).currency == currency


def test_currency_is_extensible_and_normalized() -> None:
    assert Money(amount=1, scale=8, currency=" xau ").currency == "XAU"


def test_invalid_currency_and_scale_fail_closed() -> None:
    with pytest.raises(ValidationError):
        Money(amount=1, scale=19, currency="USD")
    with pytest.raises(ValidationError):
        Money(amount=1, scale=0, currency="EU")


def test_explicit_scale_does_not_assume_two_decimals_or_usdt_precision() -> None:
    value = Money(amount=500, scale=0, currency="USDT")
    assert value.amount == 500
    assert value.scale == 0
    assert format_money(value) == "500 minor units (USDT)"
    fractional = Money(amount=123456, scale=6, currency="USDT")
    assert format_money(fractional) == "123456 × 10^-6 USDT"


def test_mixed_currency_cost_is_excluded_without_confirmed_snapshot() -> None:
    result = compare_costs(
        Money(amount=100, scale=0, currency="USD"),
        Money(amount=100, scale=0, currency="RUB"),
    )
    assert result.comparable is False
    assert result.cost_score is None
    assert result.uncertainty == ("mixed_currency_requires_exchange_rate",)


def test_same_currency_cost_is_comparable() -> None:
    result = compare_costs(
        Money(amount=100, scale=0, currency="USD"),
        Money(amount=125, scale=0, currency="USD"),
    )
    assert result.comparable is True
    assert result.cost_score == 25


def test_same_currency_different_scales_are_normalized_explicitly() -> None:
    result = compare_costs(
        Money(amount=100, scale=0, currency="USD"),
        Money(amount=1250, scale=1, currency="USD"),
    )
    assert result.comparable is True
    assert result.cost_score == 1150


def test_confirmed_snapshot_allows_only_exact_mixed_currency_comparison() -> None:
    snapshot = ExchangeRateSnapshot(
        base_currency="USD",
        quote_currency="RUB",
        numerator=90,
        denominator=1,
        snapshot_id="snapshot-1",
        confirmed=True,
    )
    result = compare_costs(
        Money(amount=1, scale=0, currency="USD"),
        Money(amount=90, scale=0, currency="RUB"),
        exchange_rate=snapshot,
    )
    assert result.comparable is True
    assert result.cost_score == 0


def test_unconfirmed_rate_cannot_be_used() -> None:
    with pytest.raises(ValidationError):
        ExchangeRateSnapshot(
            base_currency="USD",
            quote_currency="RUB",
            numerator=90,
            denominator=1,
            snapshot_id="test",
        )
