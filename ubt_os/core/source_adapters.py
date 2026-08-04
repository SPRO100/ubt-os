"""Provider-neutral Source Adapter contract and deterministic fallback."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Protocol

from ubt_os.api.money_contracts import CurrencyCode, Money, normalize_currency_code

class SourceKind(StrEnum):
    AFFILIATE_NETWORK = "affiliate_network"
    DIRECT_ADVERTISER = "direct_advertiser"
    OWN_BUSINESS = "own_business"
    MARKETPLACE = "marketplace"
    CONTENT_REWARDS = "content_rewards"
    SOCIAL_MONETIZATION = "social_monetization"
    MANUAL = "manual"
    CUSTOM = "custom"


class SourceCapability(StrEnum):
    API = "api"
    WEBHOOK = "webhook"
    S2S_POSTBACK = "s2s_postback"
    CSV = "csv"
    MANUAL = "manual"
    SCHEDULED_IMPORT = "scheduled_import"


class SourceHealth(StrEnum):
    UNKNOWN = "unknown"
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


class NormalizationState(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    UNKNOWN = "unknown"
    CORRECTION = "correction"
    REVERSAL = "reversal"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class SourceAdapterMetadata:
    adapter_key: str
    schema_version: int
    source_kinds: frozenset[SourceKind]
    capabilities: frozenset[SourceCapability]
    authentication_type: str
    refresh_supported: bool
    rate_limit_per_minute: int | None
    last_successful_sync: str | None
    last_error_code: str | None
    last_normalized_error: str | None = None


@dataclass(frozen=True, slots=True)
class SourceRecord:
    state: NormalizationState
    external_id: str
    name: str | None = None
    geo: tuple[str, ...] = ()
    platforms: tuple[str, ...] = ()
    monetization_model: str | None = None
    currency: CurrencyCode | None = None
    status: str | None = None
    conversion: Money | None = None
    payout: Money | None = None
    correction_of: str | None = None
    reversal_of: str | None = None
    mapping: dict[str, Any] | None = None
    terms_snapshot: dict[str, Any] | None = None
    assets: tuple[dict[str, Any], ...] = ()
    link_rules: dict[str, Any] | None = None
    error_code: str | None = None

    def __post_init__(self) -> None:
        if self.currency is not None:
            object.__setattr__(self, "currency", normalize_currency_code(self.currency))
        for field_name in ("mapping", "terms_snapshot", "link_rules"):
            value = getattr(self, field_name)
            if value is not None:
                object.__setattr__(self, field_name, _freeze(value))
        object.__setattr__(
            self,
            "assets",
            tuple(_freeze(asset) for asset in self.assets),
        )


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze(item) for item in value)
    return value


class SourceAdapter(Protocol):
    metadata: SourceAdapterMetadata

    def import_offers(self, cursor: str | None = None) -> list[SourceRecord]: ...

    def sync(self, cursor: str | None = None) -> list[SourceRecord]: ...

    def normalize_event(self, payload: dict[str, Any]) -> SourceRecord: ...

    def map_record(self, payload: dict[str, Any]) -> SourceRecord: ...

    def map_offer(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    def map_campaign(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    def health(self) -> SourceHealth: ...


class SourceAdapterRegistry:
    def __init__(self, *, test_only: bool = False) -> None:
        self.test_only = test_only
        self._adapters: dict[str, SourceAdapter] = {}

    def register(self, adapter: SourceAdapter) -> None:
        if not self.test_only:
            raise RuntimeError(
                "production source adapter registry is closed; use an approved adapter configuration"
            )
        key = adapter.metadata.adapter_key.strip().lower()
        if not key or key in self._adapters:
            raise ValueError("Source adapter key is invalid or duplicated")
        self._adapters[key] = adapter

    def resolve(self, adapter_key: str) -> SourceAdapter:
        try:
            return self._adapters[adapter_key.strip().lower()]
        except KeyError:
            raise LookupError("Source adapter is not registered") from None

    def keys(self) -> tuple[str, ...]:
        return tuple(self._adapters)


_FALLBACK_ORDER = (
    SourceCapability.S2S_POSTBACK,
    SourceCapability.WEBHOOK,
    SourceCapability.API,
    SourceCapability.SCHEDULED_IMPORT,
    SourceCapability.CSV,
    SourceCapability.MANUAL,
)


def select_ingestion_capability(
    capabilities: frozenset[SourceCapability],
) -> SourceCapability | None:
    """Choose S2S/Webhook/API/CSV/Manual deterministically, never implicitly."""
    return next((item for item in _FALLBACK_ORDER if item in capabilities), None)


def map_source_kind(source_type: str) -> SourceKind:
    """Map the API's provider-neutral source type into the Core taxonomy."""
    return {
        "partner_network": SourceKind.AFFILIATE_NETWORK,
        "advertiser": SourceKind.DIRECT_ADVERTISER,
        "owned_business": SourceKind.OWN_BUSINESS,
        "marketplace": SourceKind.MARKETPLACE,
        "content_rewards": SourceKind.CONTENT_REWARDS,
        "social_monetization": SourceKind.SOCIAL_MONETIZATION,
        "manual": SourceKind.MANUAL,
        "custom": SourceKind.CUSTOM,
    }.get(source_type.strip().lower(), SourceKind.CUSTOM)


def fake_source_registry() -> SourceAdapterRegistry:
    return SourceAdapterRegistry(test_only=True)
