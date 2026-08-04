from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from ubt_os.api.money_contracts import Money
from ubt_os.core.attribution_economics_core import (
    AttributionDisposition,
    AttributionEvent,
    AttributionEventType,
    AttributionLedger,
    CaptureState,
    BoundedRedirector,
    EconomicsEvent,
    EconomicsLedger,
    EconomicsStatus,
    LeadCapture,
    OpexCategory,
    RedirectRequest,
    SourceCatalog,
    deterministic_source_catalog,
)
from ubt_os.core.monetization import MonetizationRegistry
from ubt_os.core.source_adapters import SourceCapability, SourceKind
from ubt_os.core.source_adapters import NormalizationState, SourceRecord


NOW = datetime.now(UTC)
KEY = b"r5-test-signing-key-32-bytes-long!!"


def _event(event_id: str, event_type: AttributionEventType = AttributionEventType.CLICK, **kwargs):
    return AttributionEvent(
        event_id=event_id,
        event_type=event_type,
        occurred_at=kwargs.pop("occurred_at", NOW),
        workspace_id=kwargs.pop("workspace_id", "w1"),
        project_id=kwargs.pop("project_id", "p1"),
        market_id=kwargs.pop("market_id", "unknown"),
        campaign_id=kwargs.pop("campaign_id", "c1"),
        source_id=kwargs.pop("source_id", "s1"),
        offer_id=kwargs.pop("offer_id", "o1"),
        **kwargs,
    )


def test_attribution_lineage_window_and_last_qualified_click() -> None:
    ledger = AttributionLedger(signing_key=KEY)
    old = _event("click-old", occurred_at=NOW - timedelta(days=31))
    recent = _event(
        "click-new",
        occurred_at=NOW - timedelta(hours=2),
        click_id="cid",
        disposition=AttributionDisposition.LAST_QUALIFIED_CLICK,
    )
    assert ledger.append(old).accepted
    assert ledger.append(recent).accepted
    assert ledger.resolve_attribution(
        project_id="p1", workspace_id="w1", market_id="unknown", occurred_at=NOW, campaign_id="c1", source_id="s1", offer_id="o1", window_days=30
    ) == recent
    assert recent.disposition is AttributionDisposition.LAST_QUALIFIED_CLICK


def test_duplicate_replay_paid_reversal_and_project_isolation() -> None:
    ledger = AttributionLedger(signing_key=KEY)
    paid = _event("paid", AttributionEventType.PAID, amount=Money(amount=10, scale=0, currency="USD"))
    assert ledger.append(paid).accepted
    assert ledger.append(paid).duplicate
    reversal = _event("reverse", AttributionEventType.REVERSAL, reversal_of="paid", amount=Money(amount=10, scale=0, currency="USD"))
    assert ledger.append(reversal).accepted
    cross = _event("cross", AttributionEventType.REVERSAL, project_id="p2", reversal_of="paid")
    assert ledger.append(cross).reason == "project_scope_mismatch"
    cross_workspace = _event("cross-workspace", AttributionEventType.REVERSAL, workspace_id="w2", reversal_of="paid")
    assert ledger.append(cross_workspace).reason == "project_scope_mismatch"
    correction = _event("correction", AttributionEventType.CONVERSION, correction_of="paid")
    assert ledger.append(correction).accepted
    cross_correction = _event("cross-correction", AttributionEventType.CONVERSION, market_id="m2", correction_of="paid")
    assert ledger.append(cross_correction).reason == "project_scope_mismatch"
    assert ledger.resolve_attribution_result(
        project_id="p1", workspace_id="w1", market_id="unknown", occurred_at=NOW, campaign_id="c1", source_id="s1", offer_id="o1", window_days=30
    ).disposition is AttributionDisposition.UNKNOWN
    non_paid = _event("non-paid", AttributionEventType.CONVERSION)
    assert ledger.append(non_paid).accepted
    assert ledger.append(_event("bad-reverse", AttributionEventType.REVERSAL, reversal_of="non-paid", amount=None)).reason == "reversal_target_not_paid"


@pytest.mark.parametrize(
    "capture_type",
    [AttributionEventType.INBOUND_MESSAGE_RECEIVED, AttributionEventType.APPLICATION_RECEIVED],
)
def test_typed_lead_capture_requires_verified_signature(capture_type: AttributionEventType) -> None:
    ledger = AttributionLedger(signing_key=KEY)
    capture = LeadCapture(
        capture_id=capture_type.value,
        capture_type=capture_type,
        occurred_at=NOW,
        workspace_id="w1",
        project_id="p1",
        market_id="m1",
        campaign_id="c1",
        source_id="s1",
        offer_id="o1",
        contact_reference="contact-hash",
        signed=True,
        nonce="lead-nonce",
        expires_at=NOW + timedelta(minutes=5),
    )
    assert ledger.capture_lead(capture).state is CaptureState.UNKNOWN
    signed = replace(capture, signature=ledger.sign_lead(capture))
    result = ledger.capture_lead(signed)
    assert result.state is CaptureState.ACCEPTED
    assert result.event is not None and result.event.disposition is AttributionDisposition.DIRECT


def test_redirect_is_bounded_allowlisted_and_non_blocking() -> None:
    ledger = AttributionLedger(signing_key=KEY)
    redirector = BoundedRedirector(ledger, allowed_hosts=frozenset({"example.test"}), signing_key=KEY)
    request = RedirectRequest(
        event_id="click-1",
        target_url="https://example.test/offer",
        allowed_hosts=frozenset({"example.test"}),
        occurred_at=NOW,
        workspace_id="w1",
        project_id="p1",
        market_id="m1",
        campaign_id="c1",
        source_id="s1",
        offer_id="o1",
        click_id="cid",
        utm=(("utm_source", "source"), ("ignored", "x")),
        signed=True,
    )
    request = replace(request, signature=redirector.sign(request))
    result = redirector.capture(request)
    assert result.accepted and result.location == "https://example.test/offer?utm_source=source" and result.event_id is None
    assert redirector.capture(replace(request, utm=(("utm_source", "tampered"),))).reason == "signed_input_required"
    assert redirector.capture(replace(request, expires_at=NOW + timedelta(minutes=1))).reason == "signed_input_required"
    denied = redirector.capture(replace(request, target_url="https://evil.test"))
    assert denied.reason == "target_host_not_allowlisted"
    assert redirector.capture(replace(request, signed=False)).reason == "signed_input_required"
    replay_request = replace(request, nonce="n1")
    replay = redirector.capture(replace(replay_request, signature=redirector.sign(replay_request)))
    assert replay.accepted
    replay_again = replace(replay_request, event_id="click-2")
    replay_again = replace(replay_again, signature=redirector.sign(replay_again))
    assert redirector.capture(replay_again).reason == "replay_detected"
    expired = replace(request, event_id="expired", expires_at=NOW - timedelta(seconds=1))
    expired = replace(expired, signature=redirector.sign(expired))
    assert redirector.capture(expired).reason == "signature_expired"


def test_r5_signing_keys_and_bounded_lead_inputs() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        AttributionLedger(signing_key=b"short")
    with pytest.raises(ValueError, match="32 bytes"):
        BoundedRedirector(AttributionLedger(signing_key=KEY), allowed_hosts=frozenset({"example.test"}), signing_key=b"short")
    with pytest.raises(ValueError, match="metadata"):
        LeadCapture(
            capture_id="lead",
            capture_type=AttributionEventType.INBOUND_MESSAGE_RECEIVED,
            occurred_at=NOW,
            workspace_id="w1",
            project_id="p1",
            market_id="m1",
            campaign_id="c1",
            source_id="s1",
            offer_id="o1",
            contact_reference="contact",
            metadata=(("k", "x" * 257),),
        )


def test_r5_ledgers_have_bounded_storage_and_pagination() -> None:
    attribution = AttributionLedger(signing_key=KEY, max_events=1)
    assert attribution.append(_event("one")).accepted
    assert attribution.append(_event("two")).reason == "event_store_full"
    economics = EconomicsLedger(max_events=1)
    fields = {"workspace_id": "w1", "market_id": "m1", "campaign_id": "c1", "source_id": "s1", "offer_id": "o1"}
    assert economics.append(EconomicsEvent("one", "p1", NOW, Money(amount=1, scale=0, currency="USD"), "revenue", **fields)).accepted
    assert economics.append(EconomicsEvent("two", "p1", NOW, Money(amount=1, scale=0, currency="USD"), "revenue", **fields)).reason == "event_store_full"


@pytest.mark.parametrize("currency", ["USDT", "USD", "RUB"])
def test_currency_storage_and_profit_totals_are_explicit(currency: str) -> None:
    ledger = EconomicsLedger()
    fields = {"workspace_id": "w1", "market_id": "m1", "campaign_id": "c1", "source_id": "s1", "offer_id": "o1"}
    assert ledger.append(EconomicsEvent("rev-" + currency, "p1", NOW, Money(amount=500, scale=0, currency=currency), "revenue", **fields)).accepted
    assert ledger.append(EconomicsEvent("cost-" + currency, "p1", NOW, Money(amount=2, scale=0, currency=currency), "cost", **fields)).accepted
    totals = ledger.totals("p1", workspace_id="w1", market_id="m1")[currency]
    assert totals.profit == Money(amount=498, scale=0, currency=currency)


def test_owner_time_and_global_opex_are_not_allocated_by_default() -> None:
    ledger = EconomicsLedger()
    fields = {"workspace_id": "w1", "market_id": "m1", "campaign_id": "c1", "source_id": "s1", "offer_id": "o1"}
    assert ledger.append(EconomicsEvent("owner", "p1", NOW, Money(amount=100, scale=0, currency="USD"), "cost", opex_category=OpexCategory.OWNER_TIME, **fields)).accepted
    assert ledger.append(EconomicsEvent("server", "p1", NOW, Money(amount=25, scale=0, currency="USD"), "cost", opex_category=OpexCategory.SERVER_RUNTIME, allocate_to_project=False, **fields)).accepted
    assert ledger.totals("p1", workspace_id="w1", market_id="m1") == {}
    assert ledger.totals("p1", workspace_id="w1", market_id="m1", include_global_opex=True)["USD"].cost == Money(amount=25, scale=0, currency="USD")


def test_same_project_ids_are_isolated_by_workspace_and_market() -> None:
    ledger = EconomicsLedger()
    ledger.append(EconomicsEvent("w1", "p1", NOW, Money(amount=10, scale=0, currency="USD"), "revenue", workspace_id="w1", market_id="m1", campaign_id="c1", source_id="s1", offer_id="o1"))
    ledger.append(EconomicsEvent("w2", "p1", NOW, Money(amount=99, scale=0, currency="USD"), "revenue", workspace_id="w2", market_id="m2", campaign_id="c1", source_id="s1", offer_id="o1"))
    assert ledger.totals("p1", workspace_id="w1", market_id="m1")["USD"].revenue == Money(amount=10, scale=0, currency="USD")
    assert ledger.totals("p1", workspace_id="w2", market_id="m2")["USD"].revenue == Money(amount=99, scale=0, currency="USD")


def test_source_catalog_fallback_and_all_kinds() -> None:
    assert SourceCatalog.choose_capability(frozenset({SourceCapability.API, SourceCapability.CSV})) is SourceCapability.API
    assert SourceCatalog.choose_capability(frozenset({SourceCapability.S2S_POSTBACK, SourceCapability.WEBHOOK})) is SourceCapability.S2S_POSTBACK
    assert SourceCatalog.all_source_kinds() == frozenset(SourceKind)
    adapter = deterministic_source_catalog().resolve("DETERMINISTIC-SOURCE")
    assert adapter.health().value == "healthy"
    assert adapter.normalize_event({"external_id": "u", "state": "unavailable"}).state.value == "unavailable"
    assert adapter.normalize_event({"external_id": "p", "state": "partial"}).state.value == "partial"
    assert adapter.normalize_event({"external_id": "u", "state": "unknown", "error_code": "source_unknown"}).state.value == "unknown"
    record = SourceRecord(
        state=NormalizationState.COMPLETE,
        external_id="offer",
        terms_snapshot={"version": 1},
        assets=({"url": "https://example.test/a"},),
    )
    with pytest.raises(TypeError):
        record.terms_snapshot["version"] = 2


def test_monetization_registry_is_provider_neutral_and_versioned() -> None:
    registry = MonetizationRegistry()
    assert len(registry.model_keys) == 11
    for key in registry.model_keys:
        assert registry.resolve(key).version == 1
    assert registry.resolve("CPL").version == 1
    with pytest.raises(LookupError):
        registry.resolve("whop")


def test_unknown_partial_correction_reversal_are_honest() -> None:
    ledger = EconomicsLedger()
    fields = {"workspace_id": "w1", "market_id": "m1", "campaign_id": "c1", "source_id": "s1", "offer_id": "o1"}
    assert ledger.append(EconomicsEvent("e1", "p1", NOW, Money(amount=1, scale=0, currency="RUB"), "revenue", **fields)).accepted
    assert ledger.append(EconomicsEvent("e2", "p1", NOW, Money(amount=1, scale=0, currency="RUB"), "revenue", status=EconomicsStatus.REVERSAL, reversal_of="e1", **fields)).accepted
    assert ledger.append(EconomicsEvent("e2", "p1", NOW, Money(amount=2, scale=0, currency="RUB"), "revenue", **fields)).reason == "event_id_conflict"
    assert ledger.totals("p1", workspace_id="w1", market_id="m1")["RUB"].revenue == Money(amount=0, scale=0, currency="RUB")
    assert ledger.append(EconomicsEvent("bad", "p1", NOW, Money(amount=1, scale=0, currency="RUB"), "other", **fields)).reason == "unknown_economics_kind"
    assert ledger.append(EconomicsEvent("unknown", "p1", NOW, Money(amount=1, scale=0, currency="RUB"), "revenue", status=EconomicsStatus.UNKNOWN, **fields)).reason == "unknown_economics_status"
    assert ledger.append(EconomicsEvent("bad-reversal", "p1", NOW, Money(amount=2, scale=0, currency="RUB"), "revenue", status=EconomicsStatus.REVERSAL, reversal_of="e1", **fields)).reason == "reversal_amount_mismatch"
    assert ledger.append(EconomicsEvent("bad-correction", "p1", NOW, Money(amount=2, scale=0, currency="USD"), "revenue", status=EconomicsStatus.CORRECTION, correction_of="e1", **fields)).reason == "correction_amount_mismatch"
    assert ledger.append(EconomicsEvent("good-correction", "p1", NOW, Money(amount=2, scale=0, currency="RUB"), "revenue", status=EconomicsStatus.CORRECTION, correction_of="e1", **fields)).accepted
