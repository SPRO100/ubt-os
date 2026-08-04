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
        if not self.event_id.strip() or not self.project_id.strip():
            raise ValueError("event_id and project_id are required")
        if self.attribution_window_days < 0:
            raise ValueError("attribution window cannot be negative")
        object.__setattr__(self, "occurred_at", _as_utc(self.occurred_at))


@dataclass(frozen=True, slots=True)
class IngestResult:
    accepted: bool
    duplicate: bool = False
    reason: str | None = None
    event: AttributionEvent | EconomicsEvent | None = None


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
            and not item.is_bot
            and not item.is_internal
            and not item.is_test
            and cutoff <= item.occurred_at <= _as_utc(occurred_at)
        ]
        return max(candidates, key=lambda item: item.occurred_at) if candidates else None


@dataclass(frozen=True, slots=True)
class RedirectRequest:
    event_id: str
    target_url: str
    allowed_hosts: frozenset[str]
    occurred_at: datetime
    workspace_id: str
    project_id: str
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


@dataclass(frozen=True, slots=True)
class RedirectResult:
    accepted: bool
    location: str | None = None
    event: AttributionEvent | None = None
    reason: str | None = None


class BoundedRedirector:
    """Builds an allowlisted redirect result without performing I/O."""

    def __init__(self, ledger: AttributionLedger, *, max_url_length: int = 2048) -> None:
        self._ledger = ledger
        self._max_url_length = max_url_length

    def capture(self, request: RedirectRequest) -> RedirectResult:
        parsed = urlsplit(request.target_url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in {"http", "https"} or not host:
            return RedirectResult(False, reason="target_url_invalid")
        if host not in {item.lower() for item in request.allowed_hosts}:
            return RedirectResult(False, reason="target_host_not_allowlisted")
        if len(request.target_url) > self._max_url_length:
            return RedirectResult(False, reason="target_url_too_long")
        if request.is_bot or request.is_internal or request.is_test:
            return RedirectResult(False, reason="excluded_traffic")
        query = list(parse_qsl(parsed.query, keep_blank_values=True))
        query.extend((key, value) for key, value in request.utm if key.lower().startswith("utm_"))
        location = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))
        event = AttributionEvent(
            event_id=request.event_id,
            event_type=AttributionEventType.CLICK,
            occurred_at=request.occurred_at,
            workspace_id=request.workspace_id,
            project_id=request.project_id,
            campaign_id=request.campaign_id,
            source_id=request.source_id,
            offer_id=request.offer_id,
            click_id=request.click_id,
            disposition=AttributionDisposition.LAST_QUALIFIED_CLICK,
            creative_revision_id=request.creative_revision_id,
            platform_variant_id=request.platform_variant_id,
            account_edition_id=request.account_edition_id,
            metadata=tuple(sorted((key.strip().lower(), value.strip()) for key, value in request.utm)),
        )
        result = self._ledger.append(event)
        if not result.accepted:
            return RedirectResult(False, reason=result.reason, event=event)
        return RedirectResult(True, location=location, event=event)


class SourceAdapterPort(Protocol):
    metadata: SourceAdapterMetadata

    def import_offers(self, cursor: str | None = None) -> list[SourceRecord]: ...

    def sync(self, cursor: str | None = None) -> list[SourceRecord]: ...

    def normalize_event(self, payload: dict[str, Any]) -> SourceRecord: ...

    def health(self) -> SourceHealth: ...


class SourceCatalog:
    """Closed source registry with explicit capability fallback."""

    def __init__(self, *, test_only: bool = False) -> None:
        self._registry = SourceAdapterRegistry(test_only=test_only)

    def register(self, adapter: SourceAdapterPort) -> None:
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
        existing = self._events.get(event.event_id)
        if existing is not None:
            return IngestResult(existing == event, duplicate=existing == event, reason=None if existing == event else "event_id_conflict")
        if event.status in {EconomicsStatus.CORRECTION, EconomicsStatus.REVERSAL}:
            target = event.correction_of or event.reversal_of
            if not target or target not in self._events:
                return IngestResult(False, reason="economics_target_missing")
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
            revenue = sum(_scaled(item.amount, scale) for item in events if item.kind in {"revenue", "payout"})
            cost = sum(_scaled(item.amount, scale) for item in events if item.kind == "cost")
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
