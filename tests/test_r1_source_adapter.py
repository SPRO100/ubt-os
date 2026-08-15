"""Source Adapter capability, metadata and deterministic fallback tests."""
from dataclasses import dataclass

import pytest

from ubt_os.api.money_contracts import Money
from ubt_os.core.source_adapters import (
    NormalizationState,
    SourceAdapterMetadata,
    SourceCapability,
    SourceHealth,
    SourceKind,
    SourceRecord,
    SourceAdapterRegistry,
    fake_source_registry,
    map_source_kind,
    select_ingestion_capability,
)


@dataclass
class FakeSourceAdapter:
    metadata: SourceAdapterMetadata

    def import_offers(self, cursor=None):
        return [SourceRecord(state=NormalizationState.COMPLETE, external_id="offer-1")]

    def sync(self, cursor=None):
        return self.import_offers(cursor)

    def normalize_event(self, payload):
        return SourceRecord(
            state=NormalizationState(payload.get("state", "complete")),
            external_id=payload["external_id"],
            currency=payload.get("currency"),
        )

    def health(self):
        return SourceHealth.HEALTHY

    def map_record(self, payload):
        return self.normalize_event(payload)

    def map_offer(self, payload):
        return {"external_id": payload["external_id"]}

    def map_campaign(self, payload):
        return {"external_id": payload["external_id"]}


def _metadata() -> SourceAdapterMetadata:
    return SourceAdapterMetadata(
        adapter_key="fake-source",
        schema_version=1,
        source_kinds=frozenset(SourceKind),
        capabilities=frozenset(SourceCapability),
        authentication_type="none",
        refresh_supported=False,
        rate_limit_per_minute=None,
        last_successful_sync="2026-08-03T00:00:00Z",
        last_error_code="E_NONE",
        last_normalized_error="",
    )


def test_metadata_and_all_source_kinds_are_typed() -> None:
    adapter = FakeSourceAdapter(_metadata())
    assert adapter.metadata.source_kinds == frozenset(SourceKind)
    assert adapter.metadata.capabilities == frozenset(SourceCapability)
    assert adapter.metadata.last_successful_sync == "2026-08-03T00:00:00Z"
    assert adapter.metadata.last_error_code == "E_NONE"
    assert adapter.metadata.last_normalized_error == ""
    assert adapter.health() is SourceHealth.HEALTHY
    assert adapter.normalize_event({"external_id": "e", "state": "partial"}).state is NormalizationState.PARTIAL
    assert adapter.normalize_event({"external_id": "u", "state": "unavailable"}).state is NormalizationState.UNAVAILABLE


def test_fallback_order_is_s2s_webhook_api_scheduled_csv_manual() -> None:
    assert select_ingestion_capability(frozenset({SourceCapability.API, SourceCapability.CSV})) is SourceCapability.API
    assert select_ingestion_capability(frozenset({SourceCapability.S2S_POSTBACK, SourceCapability.API})) is SourceCapability.S2S_POSTBACK
    assert select_ingestion_capability(frozenset({SourceCapability.SCHEDULED_IMPORT, SourceCapability.CSV})) is SourceCapability.SCHEDULED_IMPORT
    assert select_ingestion_capability(frozenset()) is None


def test_source_registry_is_closed_and_fake_isolated() -> None:
    registry = fake_source_registry()
    adapter = FakeSourceAdapter(_metadata())
    registry.register(adapter)
    assert registry.resolve("FAKE-SOURCE") is adapter
    with pytest.raises(ValueError):
        registry.register(adapter)
    with pytest.raises(LookupError):
        SourceAdapterRegistry().resolve("real-provider")
    with pytest.raises(RuntimeError):
        SourceAdapterRegistry().register(adapter)


def test_records_preserve_mapping_currency_corrections_and_source_kind() -> None:
    record = SourceRecord(
        state=NormalizationState.CORRECTION,
        external_id="e2",
        currency="usdt",
        status="accepted",
        correction_of="e1",
        mapping={"offer": "offer-1"},
    )
    assert record.currency == "USDT"
    assert record.mapping == {"offer": "offer-1"}
    rich = SourceRecord(
        state=NormalizationState.REVERSAL,
        external_id="e3",
        conversion=Money(amount=1, scale=0, currency="USD"),
        payout=Money(amount=2, scale=0, currency="USD"),
        reversal_of="e2",
        error_code="normalized_error",
    )
    assert rich.conversion is not None and rich.payout is not None
    assert rich.reversal_of == "e2" and rich.error_code == "normalized_error"
    assert map_source_kind("partner_network") is SourceKind.AFFILIATE_NETWORK
    assert map_source_kind("social_monetization") is SourceKind.SOCIAL_MONETIZATION
    assert map_source_kind("manual") is SourceKind.MANUAL
    assert map_source_kind("custom") is SourceKind.CUSTOM
    assert map_source_kind("other") is SourceKind.CUSTOM


@pytest.mark.parametrize(
    ("source_type", "expected"),
    [
        ("partner_network", SourceKind.AFFILIATE_NETWORK),
        ("advertiser", SourceKind.DIRECT_ADVERTISER),
        ("owned_business", SourceKind.OWN_BUSINESS),
        ("marketplace", SourceKind.MARKETPLACE),
        ("content_rewards", SourceKind.CONTENT_REWARDS),
        ("social_monetization", SourceKind.SOCIAL_MONETIZATION),
        ("manual", SourceKind.MANUAL),
        ("custom", SourceKind.CUSTOM),
    ],
)
def test_all_provider_neutral_source_kind_mappings(source_type: str, expected: SourceKind) -> None:
    assert map_source_kind(source_type) is expected
