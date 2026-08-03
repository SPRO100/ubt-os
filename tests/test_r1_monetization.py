"""R1 typed monetization registry contract tests."""
from __future__ import annotations

import pytest

from ubt_os.api.money_contracts import Money
from ubt_os.core.monetization import CalculationInput, CalculationStatus, MonetizationModelKey, MonetizationRegistry


ALL_MODELS = tuple(item.value for item in MonetizationModelKey)


@pytest.mark.parametrize("model_key", ALL_MODELS)
def test_every_required_model_has_distinct_typed_spec(model_key: str) -> None:
    registry = MonetizationRegistry()
    spec = registry.resolve(model_key)
    assert spec.version == 1
    assert spec.calculation_kind
    assert spec.attribution_requirements


def test_unit_models_calculate_quantity_and_revenue_models_require_revenue() -> None:
    registry = MonetizationRegistry()
    unit = registry.calculate("CPL", CalculationInput(quantity=2, unit_amount=Money(amount=10, scale=0, currency="USD"), occurred_at="2026-08-03T00:00:00Z"), source_event_id="evt-1")
    assert unit.status is CalculationStatus.CALCULATED
    assert unit.revenue == Money(amount=20, scale=0, currency="USD")
    assert registry.calculate("SUBSCRIPTION", CalculationInput(unit_amount=Money(amount=10, scale=0, currency="USD"), occurred_at="2026-08-03T00:00:00Z"), source_event_id="evt-1").reason == "revenue_missing"


def test_revenue_share_margin_and_cpm_have_model_specific_rules() -> None:
    registry = MonetizationRegistry()
    share = registry.calculate("REV_SHARE", CalculationInput(revenue=Money(amount=1000, scale=0, currency="USD"), share_bps=2500, occurred_at="2026-08-03T00:00:00Z"), source_event_id="evt-1")
    assert share.revenue == Money(amount=250, scale=0, currency="USD")
    margin = registry.calculate("MARGIN", CalculationInput(revenue=Money(amount=100, scale=0, currency="USD"), cost=Money(amount=40, scale=0, currency="USD"), occurred_at="2026-08-03T00:00:00Z"), source_event_id="evt-1")
    assert margin.profit == Money(amount=60, scale=0, currency="USD")
    cpm = registry.calculate("CPM", CalculationInput(quantity=2000, unit_amount=Money(amount=3, scale=0, currency="USD"), impressions=2000, occurred_at="2026-08-03T00:00:00Z"), source_event_id="evt-1")
    assert cpm.revenue == Money(amount=6, scale=0, currency="USD")


def test_unknown_partial_correction_reversal_and_mixed_currency_are_explicit() -> None:
    registry = MonetizationRegistry()
    assert registry.calculate("NOT_REGISTERED", CalculationInput(), source_event_id="evt").status is CalculationStatus.UNKNOWN
    assert registry.calculate("CPL", CalculationInput(attribution_complete=False), source_event_id="evt").status is CalculationStatus.PARTIAL
    assert registry.calculate("CPS", CalculationInput(correction_of="evt-original"), source_event_id="evt").status is CalculationStatus.CORRECTION
    assert registry.calculate("CPS", CalculationInput(reversal_of="evt-original"), source_event_id="evt").status is CalculationStatus.REVERSAL
    mixed = registry.calculate("MARGIN", CalculationInput(revenue=Money(amount=100, scale=0, currency="USD"), cost=Money(amount=100, scale=0, currency="RUB"), occurred_at="2026-08-03T00:00:00Z"), source_event_id="evt")
    assert mixed.reason == "mixed_currency_requires_exchange_rate"


def test_model_specific_attribution_evidence_is_required() -> None:
    registry = MonetizationRegistry()
    base = dict(unit_amount=Money(amount=10, scale=0, currency="USD"), occurred_at="2026-08-03T00:00:00Z")
    assert registry.calculate("CPS", CalculationInput(**base), source_event_id="evt").reason == "attribution_evidence_missing:sale"
    assert registry.calculate("CPC", CalculationInput(**base), source_event_id="evt").reason == "attribution_evidence_missing:click"
    assert registry.calculate("DIRECT_LEAD", CalculationInput(**base), source_event_id="evt").reason == "attribution_evidence_missing:direct_lead"
    assert registry.calculate("CUSTOM", CalculationInput(**base), source_event_id="evt").reason == "attribution_evidence_missing:custom_config"


def test_registry_is_closed_and_provider_neutral() -> None:
    registry = MonetizationRegistry()
    assert set(registry.model_keys) == set(ALL_MODELS)
    with pytest.raises(LookupError):
        registry.resolve("some_affiliate_sdk")
