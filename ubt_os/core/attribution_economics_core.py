"""Repository-only attribution and economics core.

The module keeps tracking, source ingestion and economics deterministic and
provider-neutral.  Runtime adapters may feed these contracts later, but this
Core never performs redirects, network calls, payouts or rate lookups.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, Protocol, cast
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from ubt_os.api.money_contracts import CurrencyCode, Money, normalize_currency_code
from ubt_os.core.monetization import MonetizationRegistry
from ubt_os.core.source_adapters import (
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
    market_id: str = "unknown"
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

    def __init__(self) -> None:
        self._events: dict[str, AttributionEvent] = {}

    @property
    def events(self) -> tuple[AttributionEvent, ...]:
        return tuple(self._events.values())

    def append(self, event: AttributionEvent) -> IngestResult:
        existing = self._events.get(event.event_id)
        if existing is not None:
            if existing == event:
                return IngestResult(accepted=True, duplicate=True, event=existing)
            return IngestResult(accepted=False, reason="event_id_conflict", event=existing)
        if event.is_bot or event.is_internal or event.is_test:
            return IngestResult(accepted=False, reason="excluded_traffic", event=event)
        if event.event_type is AttributionEventType.REVERSAL:
            if not event.reversal_of or event.reversal_of not in self._events:
                return IngestResult(accepted=False, reason="reversal_target_missing", event=event)
        if event.correction_of and event.correction_of not in self._events:
            return IngestResult(accepted=False, reason="correction_target_missing", event=event)
        if event.reversal_of:
            original = self._events[event.reversal_of]
            if original.project_id != event.project_id:
                return IngestResult(accepted=False, reason="project_scope_mismatch", event=event)
        self._events[event.event_id] = event
        return IngestResult(accepted=True, event=event)

    def by_project(self, project_id: str) -> tuple[AttributionEvent, ...]:
        return tuple(item for item in self.events if item.project_id == project_id)

    def resolve_attribution(
        self,
        *,
        project_id: str,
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
        max_url_length: int = 2048,
        max_requests_per_key: int = 100,
    ) -> None:
        self._ledger = ledger
        self._allowed_hosts = frozenset(item.lower() for item in allowed_hosts)
        self._max_url_length = max_url_length
        self._max_requests_per_key = max_requests_per_key
        self._nonces: set[str] = set()
        self._rate_counts: dict[str, int] = {}

    def capture(self, request: RedirectRequest) -> RedirectResult:
        parsed = urlsplit(request.target_url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in {"http", "https"} or not host:
            return RedirectResult(False, reason="target_url_invalid")
        if host not in self._allowed_hosts:
            return RedirectResult(False, reason="target_host_not_allowlisted")
        if not request.signed:
            return RedirectResult(False, reason="signed_input_required")
        if not request.link_active or request.target_status != "active":
            return RedirectResult(False, reason="link_inactive")
        if not request.click_id:
            return RedirectResult(False, reason="click_id_required")
        if request.nonce and request.nonce in self._nonces:
            return RedirectResult(False, reason="replay_detected")
        rate_key = request.rate_key or request.click_id
        if self._rate_counts.get(rate_key, 0) >= self._max_requests_per_key:
            return RedirectResult(False, reason="rate_limited")
        if len(request.target_url) > self._max_url_length:
            return RedirectResult(False, reason="target_url_too_long")
        if request.is_bot or request.is_internal or request.is_test:
            return RedirectResult(False, reason="excluded_traffic")
        query = list(parse_qsl(parsed.query, keep_blank_values=True))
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
            return RedirectResult(False, reason=result.reason, event_id=event.event_id)
        if request.nonce:
            self._nonces.add(request.nonce)
        self._rate_counts[rate_key] = self._rate_counts.get(rate_key, 0) + 1
        return RedirectResult(True, location=location, event_id=event.event_id)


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
    workspace_id: str = "w1"
    subproject_id: str | None = None
    campaign_id: str | None = None
    source_id: str | None = None
    offer_id: str | None = None
    status: EconomicsStatus = EconomicsStatus.POSTED
    source_event_id: str | None = None
    correction_of: str | None = None
    reversal_of: str | None = None
    opex_category: OpexCategory | None = None
    allocate_to_project: bool = True


@dataclass(frozen=True, slots=True)
class ProfitTotals:
    currency: CurrencyCode
    revenue: Money
    cost: Money
    profit: Money


class EconomicsLedger:
    """Append-only economics with honest, per-currency totals."""

    def __init__(self) -> None:
        self._events: dict[str, EconomicsEvent] = {}

    @property
    def events(self) -> tuple[EconomicsEvent, ...]:
        return tuple(self._events.values())

    def append(self, event: EconomicsEvent) -> IngestResult:
        if not event.project_id.strip() or not event.workspace_id.strip():
            return IngestResult(False, reason="scope_required")
        if event.kind not in {"revenue", "payout", "cost"}:
            return IngestResult(False, reason="unknown_economics_kind")
        existing = self._events.get(event.event_id)
        if existing is not None:
            return IngestResult(existing == event, duplicate=existing == event, reason=None if existing == event else "event_id_conflict")
        if event.status in {EconomicsStatus.CORRECTION, EconomicsStatus.REVERSAL}:
            target = event.correction_of or event.reversal_of
            if not target or target not in self._events:
                return IngestResult(False, reason="economics_target_missing")
            original = self._events[target]
            if original.project_id != event.project_id or original.workspace_id != event.workspace_id:
                return IngestResult(False, reason="project_scope_mismatch")
        if event.opex_category is OpexCategory.OWNER_TIME:
            object.__setattr__(event, "allocate_to_project", False)
        self._events[event.event_id] = event
        return IngestResult(True, event=event)

    def totals(self, project_id: str, *, include_global_opex: bool = False) -> dict[str, ProfitTotals]:
        grouped: dict[str, list[EconomicsEvent]] = {}
        for event in self.events:
            if event.project_id != project_id:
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
    "EconomicsEvent",
    "EconomicsLedger",
    "EconomicsStatus",
    "IngestResult",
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
    "fake_source_registry",
]
