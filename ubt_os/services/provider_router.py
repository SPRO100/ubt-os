"""Deterministic minimum-sufficient provider routing for Phase 7."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


class ProviderRouteUnavailable(LookupError):
    """No healthy provider satisfies the declared constraints."""


@dataclass(frozen=True, slots=True)
class ProviderCandidate:
    provider_id: str
    provider_key: str
    category: str
    price_per_unit: Decimal
    currency: str
    quality_score: Decimal
    latency_ms: int
    success_rate: Decimal
    supported_formats: frozenset[str]
    health: str
    maturity: str
    approval_threshold_amount: Decimal | None = None
    max_units: Decimal | None = None


@dataclass(frozen=True, slots=True)
class ProviderRouteRequest:
    category: str
    output_format: str
    units: Decimal
    currency: str
    minimum_quality: Decimal
    minimum_success_rate: Decimal
    maximum_latency_ms: int | None = None
    budget: Decimal | None = None
    allow_canary: bool = False


@dataclass(frozen=True, slots=True)
class ProviderRouteDecision:
    provider_id: str
    provider_key: str
    estimated_amount: Decimal
    currency: str
    approval_required: bool
    rationale: tuple[str, ...]


def route_provider(
    candidates: list[ProviderCandidate],
    request: ProviderRouteRequest,
) -> ProviderRouteDecision:
    """Choose the cheapest candidate meeting every non-negotiable constraint."""
    if request.units <= 0:
        raise ValueError("Provider units must be positive")

    eligible: list[tuple[Decimal, ProviderCandidate]] = []
    accepted_maturity = {"STABLE"}
    if request.allow_canary:
        accepted_maturity.add("CANARY")
    for candidate in candidates:
        amount = candidate.price_per_unit * request.units
        if (
            candidate.category != request.category
            or candidate.currency != request.currency
            or candidate.health != "healthy"
            or candidate.maturity not in accepted_maturity
            or request.output_format not in candidate.supported_formats
            or candidate.quality_score < request.minimum_quality
            or candidate.success_rate < request.minimum_success_rate
            or (
                request.maximum_latency_ms is not None
                and candidate.latency_ms > request.maximum_latency_ms
            )
            or (
                candidate.max_units is not None
                and request.units > candidate.max_units
            )
            or (request.budget is not None and amount > request.budget)
        ):
            continue
        eligible.append((amount, candidate))

    if not eligible:
        raise ProviderRouteUnavailable(
            "No healthy provider satisfies the routing constraints"
        )

    amount, selected = min(
        eligible,
        key=lambda item: (
            item[0],
            -item[1].quality_score,
            item[1].latency_ms,
            item[1].provider_key,
        ),
    )
    threshold = selected.approval_threshold_amount
    return ProviderRouteDecision(
        provider_id=selected.provider_id,
        provider_key=selected.provider_key,
        estimated_amount=amount,
        currency=selected.currency,
        approval_required=threshold is not None and amount >= threshold,
        rationale=(
            "all_required_constraints_satisfied",
            "minimum_estimated_cost",
            "deterministic_tiebreak",
        ),
    )
