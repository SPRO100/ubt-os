"""Explicit rounding for fractional money calculations.

A revenue share of 33.33% on 100 units is not 33 units. It is 33 units plus a
remainder, and the difference between saying so and not saying so is the
difference between an accounting system and a plausible-looking one.

`monetization` computed shares with `amount * bps // 10_000` — floor division,
silently. Nothing recorded that a remainder existed, so a share that was
rounded down a thousand times lost a thousand fractions with no trace.
Meanwhile `compare_costs` in the money contracts refuses to compare two
amounts when the exact result would need rounding. The instinct was already
right in one place and absent in the other.

This module supplies the missing half: a rounding policy is chosen
explicitly, the remainder is always reported, and repeated rounding can be
audited rather than discovered later as a discrepancy.

The default is `FLOOR`, which preserves the behaviour that existed before this
module, so introducing it changes no number. What changes is that the
remainder is no longer invisible.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction

from ubt_os.api.money_contracts import Money

BPS_DENOMINATOR = 10_000


class RoundingPolicy(StrEnum):
    #: Truncate towards negative infinity. The historical behaviour.
    FLOOR = "floor"
    #: Round halves away from zero. What most people mean by "round".
    HALF_UP = "half_up"
    #: Round halves to the nearest even unit. Repeated application does not
    #: drift upwards, which matters when a share is applied many times.
    HALF_EVEN = "half_even"
    #: Refuse to produce a number when the result is not exact.
    EXACT_ONLY = "exact_only"


class InexactResult(ValueError):
    """Raised when EXACT_ONLY was asked for and the result is not exact."""


@dataclass(frozen=True, slots=True)
class ShareResult:
    """A rounded amount together with what rounding discarded."""

    amount: Money
    #: Exact difference between the true value and the reported amount, in
    #: minor units of `amount.scale`. Positive means the reported amount is
    #: lower than the true value.
    remainder: Fraction
    policy: RoundingPolicy

    @property
    def exact(self) -> bool:
        return self.remainder == 0

    @property
    def remainder_note(self) -> str | None:
        """A short reason for a report, or None when nothing was discarded."""
        if self.exact:
            return None
        direction = "down" if self.remainder > 0 else "up"
        return f"rounded_{direction}_by_{abs(self.remainder)}_minor_units"


def _round(value: Fraction, policy: RoundingPolicy) -> int:
    if value.denominator == 1:
        return int(value)
    if policy is RoundingPolicy.EXACT_ONLY:
        raise InexactResult(f"exact result required but {value} is fractional")
    if policy is RoundingPolicy.FLOOR:
        # Fraction floor division truncates towards negative infinity, which
        # is what // did before and what this must keep doing.
        return value.numerator // value.denominator
    if policy is RoundingPolicy.HALF_UP:
        floor = value.numerator // value.denominator
        fractional = value - floor
        if fractional > Fraction(1, 2):
            return floor + 1
        if fractional < Fraction(1, 2):
            return floor
        # exactly one half: away from zero
        return floor + 1 if value > 0 else floor
    # HALF_EVEN
    floor = value.numerator // value.denominator
    fractional = value - floor
    if fractional > Fraction(1, 2):
        return floor + 1
    if fractional < Fraction(1, 2):
        return floor
    return floor if floor % 2 == 0 else floor + 1


def apply_share(
    revenue: Money,
    share_bps: int,
    *,
    policy: RoundingPolicy = RoundingPolicy.FLOOR,
) -> ShareResult:
    """Take `share_bps` basis points of `revenue`, reporting the remainder.

    The scale and currency are preserved: a share of an amount is an amount in
    the same currency, and changing the scale here would hide the rounding
    inside a precision change.
    """
    if not 0 <= share_bps <= BPS_DENOMINATOR:
        raise ValueError("share_bps must be between 0 and 10000")
    exact = Fraction(revenue.amount * share_bps, BPS_DENOMINATOR)
    rounded = _round(exact, policy)
    return ShareResult(
        amount=Money(amount=rounded, scale=revenue.scale, currency=revenue.currency),
        remainder=exact - rounded,
        policy=policy,
    )


def split_amount(
    total: Money,
    weights_bps: tuple[int, ...],
    *,
    policy: RoundingPolicy = RoundingPolicy.FLOOR,
) -> tuple[tuple[Money, ...], Money]:
    """Split a total across weights, returning the parts and what is left.

    The leftover is returned rather than quietly attached to one party.
    Distributing it is a business decision — largest-remainder, first-party,
    house-keeps-it — and this module will not make that choice silently.
    """
    if not weights_bps or sum(weights_bps) > BPS_DENOMINATOR:
        raise ValueError("weights must be non-empty and must not exceed 10000 bps")
    parts = tuple(apply_share(total, weight, policy=policy).amount for weight in weights_bps)
    distributed = sum(part.amount for part in parts)
    return parts, Money(amount=total.amount - distributed, scale=total.scale, currency=total.currency)


def accumulated_drift(
    revenue: Money,
    share_bps: int,
    applications: int,
    *,
    policy: RoundingPolicy = RoundingPolicy.FLOOR,
) -> Fraction:
    """How much a repeated share loses to rounding over `applications` events.

    Exists so the cost of a policy can be measured before it is chosen, rather
    than found in a reconciliation months later.
    """
    if applications < 0:
        raise ValueError("applications cannot be negative")
    return apply_share(revenue, share_bps, policy=policy).remainder * applications
