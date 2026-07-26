"""Pure service tests for Phase 7 privacy, routing and adapter boundaries."""
from __future__ import annotations

from decimal import Decimal
from ipaddress import ip_network

import pytest

from ubt_os.api.settings import AttributionPrivacySettings, GatewaySettings
from ubt_os.services.attribution_adapters import (
    AttributionAdapterCapabilities,
    AttributionAdapterRegistry,
)
from ubt_os.services.attribution_privacy import AttributionPrivacy
from ubt_os.services.provider_router import (
    ProviderCandidate,
    ProviderRouteRequest,
    ProviderRouteUnavailable,
    route_provider,
)


def _candidate(
    key: str,
    price: str,
    *,
    quality: str = "90",
    maturity: str = "STABLE",
    threshold: str | None = None,
) -> ProviderCandidate:
    return ProviderCandidate(
        provider_id=f"00000000-0000-4000-8000-{int(price):012d}",
        provider_key=key,
        category="llm",
        price_per_unit=Decimal(price),
        currency="RUB",
        quality_score=Decimal(quality),
        latency_ms=100,
        success_rate=Decimal("0.99"),
        supported_formats=frozenset({"json"}),
        health="healthy",
        maturity=maturity,
        approval_threshold_amount=Decimal(threshold) if threshold else None,
    )


def test_privacy_hashes_are_scoped_and_never_embed_raw_identifiers():
    privacy = AttributionPrivacy(
        AttributionPrivacySettings(
            hash_key="x" * 32,
            trust_proxy_headers=False,
            internal_networks=(ip_network("10.0.0.0/8"),),
            allowed_source_keys=frozenset(),
        )
    )

    contact = privacy.contact_reference("+79990001122")
    keyword = privacy.keyword("TOUR-42")
    attribution = privacy.attribution_key("TOUR-42")

    assert len(contact) == len(keyword) == len(attribution) == 64
    assert len({contact, keyword, attribution}) == 3
    assert "+7999" not in contact
    assert privacy.client_address("203.0.113.5", "198.51.100.1") == "203.0.113.5"
    assert privacy.is_internal("10.2.3.4")
    assert not privacy.is_internal("203.0.113.5")
    assert privacy.is_bot("ExampleCrawler/1.0")
    assert privacy.referrer_origin("https://example.com/private?q=secret") == (
        "https://example.com"
    )


def test_provider_router_selects_minimum_sufficient_tier_and_marks_approval():
    decision = route_provider(
        [
            _candidate("expensive", "5", quality="99"),
            _candidate("minimum", "2", threshold="4"),
            _candidate("too_weak", "1", quality="20"),
            _candidate("canary", "1", maturity="CANARY"),
        ],
        ProviderRouteRequest(
            category="llm",
            output_format="json",
            units=Decimal("2"),
            currency="RUB",
            minimum_quality=Decimal("80"),
            minimum_success_rate=Decimal("0.95"),
        ),
    )

    assert decision.provider_key == "minimum"
    assert decision.estimated_amount == Decimal("4")
    assert decision.approval_required
    assert "minimum_estimated_cost" in decision.rationale


def test_provider_router_fails_closed_when_budget_is_insufficient():
    with pytest.raises(ProviderRouteUnavailable):
        route_provider(
            [_candidate("provider", "3")],
            ProviderRouteRequest(
                category="llm",
                output_format="json",
                units=Decimal("2"),
                currency="RUB",
                minimum_quality=Decimal("80"),
                minimum_success_rate=Decimal("0.95"),
                budget=Decimal("5"),
            ),
        )


def test_adapter_registry_is_explicit_and_has_no_keitaro_dependency():
    class Adapter:
        adapter_key = "canonical.s2s"
        capabilities = AttributionAdapterCapabilities(signed_postback=True)

        def normalize_conversion(self, payload: dict) -> dict:
            return payload

        def normalize_lead(self, payload: dict) -> dict:
            return payload

    registry = AttributionAdapterRegistry()
    adapter = Adapter()
    registry.register(adapter)

    assert registry.resolve("CANONICAL.S2S") is adapter
    with pytest.raises(ValueError):
        registry.register(adapter)
    with pytest.raises(LookupError):
        registry.resolve("keitaro")


def test_attribution_settings_require_key_and_validate_networks_and_sources():
    common = {
        "ATTRIBUTION_V7": "true",
        "ATTRIBUTION_HASH_KEY": "h" * 32,
        "ATTRIBUTION_SOURCE_KEYS": "canonical.s2s,telegram.bot",
        "TRACKING_INTERNAL_NETWORKS": "10.0.0.0/8,2001:db8::/32",
    }
    settings = GatewaySettings.from_env(common)
    assert settings.security.flags.attribution_v7
    assert settings.attribution_privacy.allowed_source_keys == {
        "canonical.s2s",
        "telegram.bot",
    }

    with pytest.raises(ValueError, match="ATTRIBUTION_HASH_KEY"):
        GatewaySettings.from_env({"ATTRIBUTION_V7": "true"})
    with pytest.raises(ValueError, match="CIDR"):
        GatewaySettings.from_env({**common, "TRACKING_INTERNAL_NETWORKS": "bad"})
    with pytest.raises(ValueError, match="adapter keys"):
        GatewaySettings.from_env({**common, "ATTRIBUTION_SOURCE_KEYS": "BAD KEY"})
