"""Repository-only attribution and economics core.

The module keeps tracking, source ingestion and economics deterministic and
provider-neutral.  Runtime adapters may feed these contracts later, but this
Core never performs redirects, network calls, payouts or rate lookups.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, Protocol, cast
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from ubt_os.api.money_contracts import CurrencyCode, Money, normalize_currency_code
from ubt_os.core.monetization import MonetizationRegistry
from ubt_os.core.source_adapters import (
    NormalizationState,
    SourceAdapter,
    SourceAdapterMetadata,
    SourceCapability,
    SourceHealth,
    SourceKind,
    SourceRecord,
    SourceAdapterRegistry,
    fake_source_registry,
    select_ingestion_capability,
)


class AttributionEventType(StrEnum):
    CLICK = "click"
    LEAD = "lead"
    INBOUND_MESSAGE_RECEIVED = "inbound_message_received"
    APPLICATION_RECEIVED = "application_received"
    CONVERSION = "conversion"
    PAID = "paid"
    PAYOUT = "payout"
    REVERSAL = "reversal"
    REVENUE = "revenue"
    COST = "cost"


class AttributionDisposition(StrEnum):
    LAST_QUALIFIED_CLICK = "last_qualified_click"
    DIRECT = "direct"
    UNKNOWN = "unknown"


class CaptureState(StrEnum):
    ACCEPTED = "accepted"
    UNKNOWN = "unknown"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class LeadCapture:
    capture_id: str
    capture_type: AttributionEventType
    occurred_at: datetime
    workspace_id: str
    project_id: str
    market_id: str
    campaign_id: str
    source_id: str
    offer_id: str
    contact_reference: str
    signed: bool = False
    signature: str | None = None
    nonce: str | None = None
    expires_at: datetime | None = None
    rate_key: str | None = None
    is_bot: bool = False
    is_internal: bool = False
    is_test: bool = False
    metadata: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if self.capture_type not in {
            AttributionEventType.INBOUND_MESSAGE_RECEIVED,
            AttributionEventType.APPLICATION_RECEIVED,
        }:
            raise ValueError("unsupported lead capture type")
        required = (self.capture_id, self.workspace_id, self.project_id, self.market_id, self.campaign_id, self.source_id, self.offer_id, self.contact_reference)
        if not all(value.strip() for value in required):
            raise ValueError("lead capture lineage is required")
        if any(len(value) > 256 for value in required) or (self.nonce is not None and len(self.nonce) > 128) or (self.rate_key is not None and len(self.rate_key) > 256):
            raise ValueError("lead capture field too long")
        if len(self.metadata) > 32 or any(len(key) > 64 or len(value) > 256 for key, value in self.metadata):
            raise ValueError("lead capture metadata too large")


@dataclass(frozen=True, slots=True)
class LeadCaptureResult:
    state: CaptureState
    event: AttributionEvent | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class AttributionEvent:
    event_id: str
    event_type: AttributionEventType
    occurred_at: datetime
    workspace_id: str
    project_id: str
    campaign_id: str
    source_id: str
    offer_id: str
    market_id: str
    subproject_id: str | None = None
    publication_id: str | None = None
    creative_revision_id: str | None = None
    platform_variant_id: str | None = None
    account_edition_id: str | None = None
    click_id: str | None = None
    disposition: AttributionDisposition = AttributionDisposition.UNKNOWN
    attribution_window_days: int = 30
    source_explanation: str | None = None
    amount: Money | None = None
    correction_of: str | None = None
    reversal_of: str | None = None
    is_bot: bool = False
    is_internal: bool = False
    is_test: bool = False
    metadata: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not all(
            value.strip()
            for value in (
                self.event_id,
                self.workspace_id,
                self.project_id,
                self.market_id,
                self.campaign_id,
                self.source_id,
                self.offer_id,
            )
        ):
            raise ValueError("event and scope lineage fields are required")
        if self.attribution_window_days < 0:
            raise ValueError("attribution window cannot be negative")
        object.__setattr__(self, "occurred_at", _as_utc(self.occurred_at))


@dataclass(frozen=True, slots=True)
class IngestResult:
    accepted: bool
    duplicate: bool = False
    reason: str | None = None
    event: AttributionEvent | EconomicsEvent | None = None


@dataclass(frozen=True, slots=True)
class AttributionResolution:
    disposition: AttributionDisposition
    event: AttributionEvent | None = None
    reason: str | None = None


class AttributionLedger:
    """Append-only, idempotent event store scoped by project."""

    def __init__(self, *, signing_key: bytes, max_events: int = 100_000) -> None:
        if len(signing_key) < 32:
            raise ValueError("signing key must be at least 32 bytes")
        if max_events <= 0:
            raise ValueError("max_events must be positive")
        self._events: dict[str, AttributionEvent] = {}
        self._signing_key = signing_key
        self._max_events = max_events
        self._lead_nonces: set[str] = set()
        self._lead_rates: dict[str, int] = {}

    @property
    def events(self) -> tuple[AttributionEvent, ...]:
        return tuple(self._events.values())

    def append(self, event: AttributionEvent) -> IngestResult:
        existing = self._events.get(event.event_id)
        if existing is not None:
            if existing == event:
                return IngestResult(accepted=True, duplicate=True, event=existing)
            return IngestResult(accepted=False, reason="event_id_conflict", event=existing)
        if len(self._events) >= self._max_events:
            return IngestResult(accepted=False, reason="event_store_full", event=event)
        if event.is_bot or event.is_internal or event.is_test:
            return IngestResult(accepted=False, reason="excluded_traffic", event=event)
        if event.event_type is AttributionEventType.REVERSAL:
            if event.correction_of or not event.reversal_of or event.reversal_of not in self._events:
                return IngestResult(accepted=False, reason="reversal_target_missing", event=event)
            original = self._events[event.reversal_of]
            if original.event_type not in {AttributionEventType.PAID, AttributionEventType.PAYOUT}:
                return IngestResult(accepted=False, reason="reversal_target_not_paid", event=event)
        elif event.reversal_of:
            return IngestResult(accepted=False, reason="reversal_type_mismatch", event=event)
        if event.correction_of and event.correction_of not in self._events:
            return IngestResult(accepted=False, reason="correction_target_missing", event=event)
        target_id = event.reversal_of or event.correction_of
        if target_id:
            original = self._events[target_id]
            if (
                original.workspace_id != event.workspace_id
                or original.project_id != event.project_id
                or original.market_id != event.market_id
                or original.subproject_id != event.subproject_id
                or original.campaign_id != event.campaign_id
                or original.source_id != event.source_id
                or original.offer_id != event.offer_id
            ):
                return IngestResult(accepted=False, reason="project_scope_mismatch", event=event)
            if event.event_type is AttributionEventType.REVERSAL and (
                original.amount is None or event.amount is None or original.amount != event.amount
            ):
                return IngestResult(accepted=False, reason="reversal_amount_mismatch", event=event)
        self._events[event.event_id] = event
        return IngestResult(accepted=True, event=event)

    def capture_lead(self, capture: LeadCapture) -> LeadCaptureResult:
        if not capture.signed or not capture.signature or not capture.nonce or not hmac.compare_digest(capture.signature, self.sign_lead(capture)):
            return LeadCaptureResult(CaptureState.UNKNOWN, reason="signed_capture_required")
        now = datetime.now(UTC)
        if (now - _as_utc(capture.occurred_at)).total_seconds() > 300 or _as_utc(capture.occurred_at) > now + timedelta(seconds=30):
            return LeadCaptureResult(CaptureState.UNKNOWN, reason="capture_expired")
        if capture.expires_at is not None and _as_utc(capture.expires_at) <= now:
            return LeadCaptureResult(CaptureState.UNKNOWN, reason="capture_expired")
        if capture.nonce and capture.nonce in self._lead_nonces:
            return LeadCaptureResult(CaptureState.UNKNOWN, reason="capture_replay")
        if len(self._lead_nonces) >= 10_000:
            return LeadCaptureResult(CaptureState.UNAVAILABLE, reason="capture_replay_store_full")
        rate_key = capture.rate_key or capture.project_id
        if rate_key not in self._lead_rates and len(self._lead_rates) >= 10_000:
            return LeadCaptureResult(CaptureState.UNAVAILABLE, reason="capture_rate_store_full")
        if self._lead_rates.get(rate_key, 0) >= 100:
            return LeadCaptureResult(CaptureState.UNAVAILABLE, reason="capture_rate_limited")
        if capture.is_bot or capture.is_internal or capture.is_test:
            return LeadCaptureResult(CaptureState.UNKNOWN, reason="excluded_capture")
        event = AttributionEvent(
            event_id=capture.capture_id,
            event_type=capture.capture_type,
            occurred_at=capture.occurred_at,
            workspace_id=capture.workspace_id,
            project_id=capture.project_id,
            market_id=capture.market_id,
            campaign_id=capture.campaign_id,
            source_id=capture.source_id,
            offer_id=capture.offer_id,
            disposition=AttributionDisposition.DIRECT,
            source_explanation="typed_signed_lead_capture",
            metadata=capture.metadata,
        )
        result = self.append(event)
        if result.accepted:
            if capture.nonce:
                self._lead_nonces.add(capture.nonce)
            self._lead_rates[rate_key] = self._lead_rates.get(rate_key, 0) + 1
            return LeadCaptureResult(CaptureState.ACCEPTED, event=event)
        if result.reason in {"excluded_traffic", "event_id_conflict"}:
            return LeadCaptureResult(CaptureState.UNKNOWN, reason=result.reason)
        return LeadCaptureResult(CaptureState.UNAVAILABLE, reason=result.reason)

    def sign_lead(self, capture: LeadCapture) -> str:
        payload = {
            "capture_id": capture.capture_id,
            "capture_type": capture.capture_type.value,
            "occurred_at": _as_utc(capture.occurred_at).isoformat(),
            "expires_at": _as_utc(capture.expires_at).isoformat() if capture.expires_at else None,
            "nonce": capture.nonce,
            "workspace_id": capture.workspace_id,
            "project_id": capture.project_id,
            "market_id": capture.market_id,
            "campaign_id": capture.campaign_id,
            "source_id": capture.source_id,
            "offer_id": capture.offer_id,
            "contact_reference": capture.contact_reference,
            "rate_key": capture.rate_key,
            "is_bot": capture.is_bot,
            "is_internal": capture.is_internal,
            "is_test": capture.is_test,
            "metadata": list(capture.metadata),
        }
        material = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return hmac.new(self._signing_key, material, hashlib.sha256).hexdigest()

    def by_project(
        self,
        project_id: str,
        *,
        workspace_id: str,
        market_id: str,
        subproject_id: str | None = None,
        offset: int = 0,
        limit: int = 1000,
    ) -> tuple[AttributionEvent, ...]:
        if offset < 0 or limit <= 0 or limit > 1000:
            raise ValueError("invalid attribution page")
        return tuple(
            item
            for item in self.events
            if item.project_id == project_id
            and (workspace_id is None or item.workspace_id == workspace_id)
            and item.market_id == market_id
            and (subproject_id is None or item.subproject_id == subproject_id)
        )[offset : offset + limit]

    def resolve_attribution(
        self,
        *,
        project_id: str,
        workspace_id: str,
        market_id: str,
        subproject_id: str | None = None,
        occurred_at: datetime,
        campaign_id: str,
        source_id: str,
        offer_id: str,
        window_days: int,
    ) -> AttributionEvent | None:
        cutoff = _as_utc(occurred_at) - timedelta(days=window_days)
        candidates = [
            item
            for item in self.events
            if item.event_type is AttributionEventType.CLICK
            and item.project_id == project_id
            and (workspace_id is None or item.workspace_id == workspace_id)
            and item.market_id == market_id
            and (subproject_id is None or item.subproject_id == subproject_id)
            and item.campaign_id == campaign_id
            and item.source_id == source_id
            and item.offer_id == offer_id
            and item.click_id
            and item.disposition is AttributionDisposition.LAST_QUALIFIED_CLICK
            and not item.is_bot
            and not item.is_internal
            and not item.is_test
            and cutoff <= item.occurred_at <= _as_utc(occurred_at)
        ]
        return max(candidates, key=lambda item: item.occurred_at) if candidates else None

    def resolve_attribution_result(self, **kwargs: Any) -> AttributionResolution:
        event = self.resolve_attribution(**kwargs)
        if event is None:
            project_id = kwargs.get("project_id")
            workspace_id = kwargs.get("workspace_id", "w1")
            market_id = kwargs.get("market_id")
            subproject_id = kwargs.get("subproject_id")
            campaign_id = kwargs.get("campaign_id")
            source_id = kwargs.get("source_id")
            offer_id = kwargs.get("offer_id")
            occurred_at = _as_utc(kwargs["occurred_at"])
            cutoff = occurred_at - timedelta(days=kwargs["window_days"])
            direct = next(
                (
                    item
                    for item in self.events
                    if item.project_id == project_id
                    and (workspace_id is None or item.workspace_id == workspace_id)
                    and item.market_id == market_id
                    and (subproject_id is None or item.subproject_id == subproject_id)
                    and item.campaign_id == campaign_id
                    and item.source_id == source_id
                    and item.offer_id == offer_id
                    and cutoff <= item.occurred_at <= occurred_at
                    and item.disposition is AttributionDisposition.DIRECT
                    and item.event_type
                    in {
                        AttributionEventType.LEAD,
                        AttributionEventType.INBOUND_MESSAGE_RECEIVED,
                        AttributionEventType.APPLICATION_RECEIVED,
                    }
                ),
                None,
            )
            if direct is not None:
                return AttributionResolution(AttributionDisposition.DIRECT, event=direct)
            return AttributionResolution(AttributionDisposition.UNKNOWN, reason="no_qualified_click")
        return AttributionResolution(AttributionDisposition.LAST_QUALIFIED_CLICK, event=event)


@dataclass(frozen=True, slots=True)
class RedirectRequest:
    event_id: str
    target_url: str
    allowed_hosts: frozenset[str]
    occurred_at: datetime
    workspace_id: str
    project_id: str
    market_id: str
    campaign_id: str
    source_id: str
    offer_id: str
    click_id: str | None = None
    utm: tuple[tuple[str, str], ...] = ()
    creative_revision_id: str | None = None
    platform_variant_id: str | None = None
    account_edition_id: str | None = None
    is_bot: bool = False
    is_internal: bool = False
    is_test: bool = False
    signed: bool = False
    link_active: bool = True
    target_status: str = "active"
    nonce: str | None = None
    rate_key: str | None = None
    signature: str | None = None
    expires_at: datetime | None = None

    def __post_init__(self) -> None:
        required = (self.event_id, self.workspace_id, self.project_id, self.market_id, self.campaign_id, self.source_id, self.offer_id)
        if not all(value.strip() for value in required):
            raise ValueError("redirect lineage is required")
        if any(len(value) > 256 for value in required) or len(self.target_url) > 2048:
            raise ValueError("redirect request field too long")
        if len(self.allowed_hosts) > 32 or any(not host or len(host) > 253 for host in self.allowed_hosts):
            raise ValueError("redirect allowlist too large")
        if len(self.utm) > 32 or any(len(key) > 64 or len(value) > 256 for key, value in self.utm):
            raise ValueError("redirect UTM too large")
        for value in (self.click_id, self.creative_revision_id, self.platform_variant_id, self.account_edition_id, self.nonce, self.rate_key, self.signature):
            if value is not None and len(value) > 256:
                raise ValueError("redirect request field too long")


@dataclass(frozen=True, slots=True)
class RedirectResult:
    accepted: bool
    location: str | None = None
    event: AttributionEvent | None = None
    event_id: str | None = None
    status_code: int = 307
    no_store: bool = True
    referrer_policy: str = "no-referrer"
    reason: str | None = None


class BoundedRedirector:
    """Builds an allowlisted redirect result without performing I/O."""

    def __init__(
        self,
        ledger: AttributionLedger,
        *,
        allowed_hosts: frozenset[str],
        signing_key: bytes,
        max_signature_age_seconds: int = 300,
        max_url_length: int = 2048,
        max_requests_per_key: int = 100,
    ) -> None:
        self._ledger = ledger
        self._allowed_hosts = frozenset(item.lower() for item in allowed_hosts)
        if len(signing_key) < 32:
            raise ValueError("signing key must be at least 32 bytes")
        self._signing_key = signing_key
        self._max_signature_age_seconds = max_signature_age_seconds
        self._max_url_length = max_url_length
        self._max_requests_per_key = max_requests_per_key
        self._nonces: set[str] = set()
        self._rate_counts: dict[str, int] = {}

    def capture(self, request: RedirectRequest) -> RedirectResult:
        parsed = urlsplit(request.target_url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in {"http", "https"} or not host:
            return RedirectResult(False, reason="target_url_invalid")
        if parsed.username or parsed.password:
            return RedirectResult(False, reason="target_url_credentials_forbidden")
        if any(item.lower() not in self._allowed_hosts for item in request.allowed_hosts):
            return RedirectResult(False, reason="request_allowlist_mismatch")
        if host not in self._allowed_hosts:
            return RedirectResult(False, reason="target_host_not_allowlisted")
        if not request.signed or not request.signature or not self.verify_signature(request):
            return RedirectResult(False, reason="signed_input_required")
        now = datetime.now(UTC)
        if request.expires_at is not None and _as_utc(request.expires_at) <= now:
            return RedirectResult(False, reason="signature_expired")
        if _as_utc(request.occurred_at) > now + timedelta(seconds=30):
            return RedirectResult(False, reason="future_timestamp")
        if (datetime.now(UTC) - _as_utc(request.occurred_at)).total_seconds() > self._max_signature_age_seconds:
            return RedirectResult(False, reason="signature_expired")
        if not request.link_active or request.target_status != "active":
            return RedirectResult(False, reason="link_inactive")
        if not request.click_id:
            return RedirectResult(False, reason="click_id_required")
        if request.nonce and request.nonce in self._nonces:
            return RedirectResult(False, reason="replay_detected")
        if len(self._nonces) >= 10_000:
            return RedirectResult(False, reason="replay_store_full")
        rate_key = request.rate_key or request.click_id
        if rate_key not in self._rate_counts and len(self._rate_counts) >= 10_000:
            return RedirectResult(False, reason="rate_store_full")
        if self._rate_counts.get(rate_key, 0) >= self._max_requests_per_key:
            return RedirectResult(False, reason="rate_limited")
        if len(request.target_url) > self._max_url_length:
            return RedirectResult(False, reason="target_url_too_long")
        if request.is_bot or request.is_internal or request.is_test:
            return RedirectResult(False, reason="excluded_traffic")
        safe_query = {"sub_id", "click_id"}
        query = [
            (key, value)
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if key.lower() in safe_query or key.lower().startswith("utm_")
        ]
        query.extend((key, value) for key, value in request.utm if key.lower().startswith("utm_"))
        if len(query) > 32:
            return RedirectResult(False, reason="query_too_large")
        location = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), ""))
        if len(location) > self._max_url_length:
            return RedirectResult(False, reason="redirect_location_too_long")
        event = AttributionEvent(
            event_id=request.event_id,
            event_type=AttributionEventType.CLICK,
            occurred_at=request.occurred_at,
            workspace_id=request.workspace_id,
            project_id=request.project_id,
            market_id=request.market_id,
            campaign_id=request.campaign_id,
            source_id=request.source_id,
            offer_id=request.offer_id,
            click_id=request.click_id,
            disposition=AttributionDisposition.LAST_QUALIFIED_CLICK,
            creative_revision_id=request.creative_revision_id,
            platform_variant_id=request.platform_variant_id,
            account_edition_id=request.account_edition_id,
            source_explanation="captured_signed_click",
            metadata=tuple(sorted((key.strip().lower(), value.strip()) for key, value in request.utm)),
        )
        result = self._ledger.append(event)
        if not result.accepted:
            return RedirectResult(False, reason=result.reason)
        if request.nonce:
            self._nonces.add(request.nonce)
        self._rate_counts[rate_key] = self._rate_counts.get(rate_key, 0) + 1
        return RedirectResult(True, location=location)

    def sign(self, request: RedirectRequest) -> str:
        return hmac.new(self._signing_key, self._signature_material(request), hashlib.sha256).hexdigest()

    def verify_signature(self, request: RedirectRequest) -> bool:
        expected = self.sign(request)
        return bool(request.signature) and hmac.compare_digest(request.signature or "", expected)

    @staticmethod
    def _signature_material(request: RedirectRequest) -> bytes:
        payload = {
            "event_id": request.event_id,
            "target_url": request.target_url,
            "allowed_hosts": sorted(request.allowed_hosts),
            "occurred_at": _as_utc(request.occurred_at).isoformat(),
            "workspace_id": request.workspace_id,
            "project_id": request.project_id,
            "market_id": request.market_id,
            "campaign_id": request.campaign_id,
            "source_id": request.source_id,
            "offer_id": request.offer_id,
            "click_id": request.click_id,
            "utm": sorted(request.utm),
            "creative_revision_id": request.creative_revision_id,
            "platform_variant_id": request.platform_variant_id,
            "account_edition_id": request.account_edition_id,
            "is_bot": request.is_bot,
            "is_internal": request.is_internal,
            "is_test": request.is_test,
            "signed": request.signed,
            "link_active": request.link_active,
            "target_status": request.target_status,
            "nonce": request.nonce,
            "rate_key": request.rate_key,
            "expires_at": _as_utc(request.expires_at).isoformat() if request.expires_at else None,
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


class SourceAdapterPort(Protocol):
    metadata: SourceAdapterMetadata

    def import_offers(self, cursor: str | None = None) -> list[SourceRecord]: ...

    def sync(self, cursor: str | None = None) -> list[SourceRecord]: ...

    def normalize_event(self, payload: dict[str, Any]) -> SourceRecord: ...

    def map_record(self, payload: dict[str, Any]) -> SourceRecord: ...

    def map_offer(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    def map_campaign(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    def health(self) -> SourceHealth: ...


class SourceCatalog:
    """Closed source registry with explicit capability fallback."""

    def __init__(self, *, test_only: bool = False) -> None:
        self._registry = SourceAdapterRegistry(test_only=test_only)

    def register(self, adapter: SourceAdapterPort) -> None:
        required = ("import_offers", "sync", "normalize_event", "map_record", "map_offer", "map_campaign", "health")
        if any(not callable(getattr(adapter, name, None)) for name in required):
            raise TypeError("source adapter does not conform to canonical contract")
        self._registry.register(cast(SourceAdapter, adapter))

    def resolve(self, key: str) -> SourceAdapterPort:
        return self._registry.resolve(key)

    @staticmethod
    def choose_capability(capabilities: frozenset[SourceCapability]) -> SourceCapability | None:
        return select_ingestion_capability(capabilities)

    @staticmethod
    def all_source_kinds() -> frozenset[SourceKind]:
        return frozenset(SourceKind)


@dataclass(frozen=True, slots=True)
class DeterministicSourceAdapter:
    """Test-only adapter exercising the complete SourceAdapter contract."""

    metadata: SourceAdapterMetadata = SourceAdapterMetadata(
        adapter_key="deterministic-source",
        schema_version=1,
        source_kinds=frozenset(SourceKind),
        capabilities=frozenset(SourceCapability),
        authentication_type="none",
        refresh_supported=False,
        rate_limit_per_minute=100,
        last_successful_sync="2026-08-04T00:00:00Z",
        last_error_code=None,
        last_normalized_error=None,
    )

    def import_offers(self, cursor: str | None = None) -> list[SourceRecord]:
        return [SourceRecord(state=NormalizationState.COMPLETE, external_id="offer-1", terms_snapshot={"version": 1})]

    def sync(self, cursor: str | None = None) -> list[SourceRecord]:
        return self.import_offers(cursor)

    def normalize_event(self, payload: dict[str, Any]) -> SourceRecord:
        return SourceRecord(
            state=NormalizationState(payload.get("state", "complete")),
            external_id=str(payload.get("external_id", "event-1")),
            currency=payload.get("currency"),
            error_code=payload.get("error_code"),
        )

    def map_record(self, payload: dict[str, Any]) -> SourceRecord:
        return self.normalize_event(payload)

    def map_offer(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {"external_id": str(payload.get("external_id", "offer-1")), "terms_snapshot": dict(payload.get("terms", {}))}

    def map_campaign(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {"external_id": str(payload.get("external_id", "campaign-1"))}

    def health(self) -> SourceHealth:
        return SourceHealth.HEALTHY


def deterministic_source_catalog() -> SourceCatalog:
    catalog = SourceCatalog(test_only=True)
    catalog.register(cast(SourceAdapterPort, DeterministicSourceAdapter()))
    return catalog


class EconomicsStatus(StrEnum):
    POSTED = "posted"
    CORRECTION = "correction"
    REVERSAL = "reversal"
    UNKNOWN = "unknown"


class OpexCategory(StrEnum):
    PROVIDER_USAGE = "provider_usage"
    SUBSCRIPTION = "subscription"
    SERVER_RUNTIME = "server_runtime"
    OTHER = "other"
    OWNER_TIME = "owner_time"


@dataclass(frozen=True, slots=True)
class EconomicsEvent:
    event_id: str
    project_id: str
    occurred_at: datetime
    amount: Money
    kind: str
    workspace_id: str
    market_id: str
    campaign_id: str
    source_id: str
    offer_id: str
    subproject_id: str | None = None
    publication_id: str | None = None
    creative_revision_id: str | None = None
    platform_variant_id: str | None = None
    account_edition_id: str | None = None
    status: EconomicsStatus = EconomicsStatus.POSTED
    source_event_id: str | None = None
    correction_of: str | None = None
    reversal_of: str | None = None
    opex_category: OpexCategory | None = None
    allocate_to_project: bool = True

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (self.event_id, self.workspace_id, self.project_id, self.market_id, self.campaign_id, self.source_id, self.offer_id, self.kind)):
            raise ValueError("economics scope and kind are required")
        object.__setattr__(self, "occurred_at", _as_utc(self.occurred_at))


@dataclass(frozen=True, slots=True)
class ProfitTotals:
    currency: CurrencyCode
    revenue: Money
    cost: Money
    profit: Money


class EconomicsLedger:
    """Append-only economics with honest, per-currency totals."""

    def __init__(self, *, max_events: int = 100_000) -> None:
        if max_events <= 0:
            raise ValueError("max_events must be positive")
        self._events: dict[str, EconomicsEvent] = {}
        self._superseded: set[str] = set()
        self._max_events = max_events

    @property
    def events(self) -> tuple[EconomicsEvent, ...]:
        return tuple(self._events.values())

    def append(self, event: EconomicsEvent) -> IngestResult:
        if not event.project_id.strip() or not event.workspace_id.strip():
            return IngestResult(False, reason="scope_required")
        if event.kind not in {"revenue", "payout", "cost"}:
            return IngestResult(False, reason="unknown_economics_kind")
        if event.status is EconomicsStatus.UNKNOWN:
            return IngestResult(False, reason="unknown_economics_status")
        if event.status is EconomicsStatus.CORRECTION and (not event.correction_of or event.reversal_of):
            return IngestResult(False, reason="correction_reference_required")
        if event.status is EconomicsStatus.REVERSAL and (not event.reversal_of or event.correction_of):
            return IngestResult(False, reason="reversal_reference_required")
        existing = self._events.get(event.event_id)
        if existing is not None:
            return IngestResult(existing == event, duplicate=existing == event, reason=None if existing == event else "event_id_conflict")
        if len(self._events) >= self._max_events:
            return IngestResult(False, reason="event_store_full")
        if event.status in {EconomicsStatus.CORRECTION, EconomicsStatus.REVERSAL}:
            target = event.correction_of or event.reversal_of
            if not target or target not in self._events:
                return IngestResult(False, reason="economics_target_missing")
            original = self._events[target]
            if (
                original.project_id != event.project_id
                or original.workspace_id != event.workspace_id
                or original.market_id != event.market_id
                or original.subproject_id != event.subproject_id
                or original.campaign_id != event.campaign_id
                or original.source_id != event.source_id
                or original.offer_id != event.offer_id
            ):
                return IngestResult(False, reason="project_scope_mismatch")
            if event.status is EconomicsStatus.REVERSAL and (
                original.kind != event.kind
                or original.amount.currency != event.amount.currency
                or original.amount != event.amount
            ):
                return IngestResult(False, reason="reversal_amount_mismatch")
            if event.status is EconomicsStatus.CORRECTION and (
                original.kind != event.kind
                or original.amount.currency != event.amount.currency
                or original.amount.scale != event.amount.scale
            ):
                return IngestResult(False, reason="correction_amount_mismatch")
            if event.status is EconomicsStatus.CORRECTION:
                self._superseded.add(target)
        if event.opex_category is OpexCategory.OWNER_TIME:
            object.__setattr__(event, "allocate_to_project", False)
        self._events[event.event_id] = event
        return IngestResult(True, event=event)

    def totals(
        self,
        project_id: str,
        *,
        workspace_id: str,
        market_id: str,
        subproject_id: str | None = None,
        include_global_opex: bool = False,
    ) -> dict[str, ProfitTotals]:
        grouped: dict[str, list[EconomicsEvent]] = {}
        for event in self.events:
            if event.project_id != project_id:
                continue
            if workspace_id is not None and event.workspace_id != workspace_id:
                continue
            if event.market_id != market_id:
                continue
            if subproject_id is not None and event.subproject_id != subproject_id:
                continue
            if event.event_id in self._superseded:
                continue
            if event.opex_category is OpexCategory.OWNER_TIME:
                continue
            if not event.allocate_to_project and not include_global_opex:
                continue
            grouped.setdefault(normalize_currency_code(event.amount.currency), []).append(event)
        result: dict[str, ProfitTotals] = {}
        for currency, events in grouped.items():
            scale = max(item.amount.scale for item in events)
            def signed(item: EconomicsEvent) -> int:
                return -1 if item.status is EconomicsStatus.REVERSAL else 1

            revenue = sum(signed(item) * _scaled(item.amount, scale) for item in events if item.kind in {"revenue", "payout"})
            cost = sum(signed(item) * _scaled(item.amount, scale) for item in events if item.kind == "cost")
            result[currency] = ProfitTotals(
                currency=currency,
                revenue=Money(amount=revenue, scale=scale, currency=currency),
                cost=Money(amount=cost, scale=scale, currency=currency),
                profit=Money(amount=revenue - cost, scale=scale, currency=currency),
            )
        return result


def _scaled(value: Money, target_scale: int) -> int:
    return value.amount * 10 ** (target_scale - value.scale)


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


ProviderNeutralMonetizationRegistry = MonetizationRegistry

__all__ = [
    "AttributionDisposition",
    "AttributionEvent",
    "AttributionEventType",
    "AttributionLedger",
    "AttributionResolution",
    "BoundedRedirector",
    "CaptureState",
    "DeterministicSourceAdapter",
    "EconomicsEvent",
    "EconomicsLedger",
    "EconomicsStatus",
    "IngestResult",
    "LeadCapture",
    "LeadCaptureResult",
    "OpexCategory",
    "ProfitTotals",
    "ProviderNeutralMonetizationRegistry",
    "RedirectRequest",
    "RedirectResult",
    "SourceAdapterPort",
    "SourceCatalog",
    "SourceAdapter",
    "SourceAdapterRegistry",
    "SourceCapability",
    "SourceHealth",
    "SourceKind",
    "deterministic_source_catalog",
    "fake_source_registry",
]
