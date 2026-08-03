"""Shared, provider-neutral money contracts for canonical API surfaces."""
from __future__ import annotations

import re
from fractions import Fraction
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

_CURRENCY_PATTERN = re.compile(r"^[A-Z0-9]{3,12}$")


def normalize_currency_code(value: Any) -> str:
    """Normalize a currency/settlement code without assuming fiat decimals."""
    if not isinstance(value, str):
        raise TypeError("Currency code must be text")
    normalized = value.strip().upper()
    if not _CURRENCY_PATTERN.fullmatch(normalized):
        raise ValueError("Currency code must be 3-12 uppercase letters or digits")
    return normalized


CurrencyCode = Annotated[
    str,
    BeforeValidator(normalize_currency_code),
    Field(
        min_length=3,
        max_length=12,
        pattern=_CURRENCY_PATTERN.pattern,
        description="Uppercase bounded currency or settlement-asset code",
    ),
]
BASE_CURRENCY_CODES: tuple[str, ...] = ("USDT", "USD", "RUB")


class Money(BaseModel):
    """An exact amount with an explicit base-10 scale.

    ``amount`` is an integer in units of ``10 ** -scale``.  The contract
    deliberately does not infer a two-decimal precision for fiat or USDT.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    amount: int
    scale: int = Field(ge=0, le=18)
    currency: CurrencyCode

    @classmethod
    def from_minor_units(cls, amount: int, currency: str, *, scale: int = 0) -> "Money":
        return cls(amount=amount, scale=scale, currency=currency)


class ExchangeRateSnapshot(BaseModel):
    """A confirmed, immutable rate required before cross-currency comparison."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    base_currency: CurrencyCode
    quote_currency: CurrencyCode
    numerator: int = Field(gt=0)
    denominator: int = Field(gt=0)
    snapshot_id: str = Field(min_length=1, max_length=200)
    confirmed: bool = False

    @model_validator(mode="after")
    def validate_pair(self) -> "ExchangeRateSnapshot":
        if self.base_currency == self.quote_currency:
            raise ValueError("Exchange-rate pairs must use different currencies")
        if not self.confirmed:
            raise ValueError("Exchange-rate snapshot must be confirmed")
        return self


class MoneyComparison(BaseModel):
    """Honest result of comparing costs without inventing a conversion rate."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    comparable: bool
    cost_score: int | None = None
    uncertainty: tuple[str, ...] = ()


def compare_costs(
    left: Money,
    right: Money,
    *,
    exchange_rate: ExchangeRateSnapshot | None = None,
) -> MoneyComparison:
    """Compare same-currency amounts, or exclude mixed currency from scoring."""
    if left.currency == right.currency:
        target_scale = max(left.scale, right.scale)
        left_amount = left.amount * 10 ** (target_scale - left.scale)
        right_amount = right.amount * 10 ** (target_scale - right.scale)
        return MoneyComparison(comparable=True, cost_score=right_amount - left_amount)
    if exchange_rate is None:
        return MoneyComparison(
            comparable=False,
            uncertainty=("mixed_currency_requires_exchange_rate",),
        )
    if {
        left.currency,
        right.currency,
    } != {exchange_rate.base_currency, exchange_rate.quote_currency}:
        return MoneyComparison(
            comparable=False,
            uncertainty=("exchange_rate_pair_mismatch",),
        )
    # Convert only with an owner/provider-confirmed snapshot.  The exact
    # rational result is required; silently rounding would invent precision.
    def major(value: Money) -> Fraction:
        return Fraction(value.amount, 10 ** value.scale)

    left_major = major(left)
    right_major = major(right)
    if left.currency == exchange_rate.base_currency and right.currency == exchange_rate.quote_currency:
        converted_left = left_major * Fraction(exchange_rate.numerator, exchange_rate.denominator)
        delta = right_major - converted_left
    elif right.currency == exchange_rate.base_currency and left.currency == exchange_rate.quote_currency:
        converted_right = right_major * Fraction(exchange_rate.numerator, exchange_rate.denominator)
        delta = converted_right - left_major
    else:
        return MoneyComparison(comparable=False, uncertainty=("exchange_rate_pair_mismatch",))
    if delta.denominator != 1:
        return MoneyComparison(comparable=False, uncertainty=("exchange_rate_requires_rounding",))
    return MoneyComparison(comparable=True, cost_score=delta.numerator)


def format_money(value: Money) -> str:
    """Render an amount without fabricating precision or major units."""
    if value.scale == 0:
        return f"{value.amount} minor units ({value.currency})"
    return f"{value.amount} × 10^-{value.scale} {value.currency}"
