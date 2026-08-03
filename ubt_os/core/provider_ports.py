"""Provider-neutral ports and closed registries for repository Core work."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol


class Capability(StrEnum):
    RESEARCH = "research"
    LANGUAGE = "language"
    MEDIA = "media"
    STORAGE = "storage"
    PUBLICATION = "publication"
    SOURCE = "source"
    EXCHANGE_RATE = "exchange_rate"
    MESSAGING = "messaging"


class ModerationStatus(StrEnum):
    UNKNOWN = "unknown"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class Provenance:
    source_kind: str
    source_ref: str
    observed_at: str
    evidence_hash: str | None = None


@dataclass(frozen=True, slots=True)
class AuditRecord:
    event_type: str
    actor_ref: str
    occurred_at: str
    correlation_ref: str


@dataclass(frozen=True, slots=True)
class NormalizedError:
    code: str
    message: str
    retryable: bool = False
    provider_code: str | None = None


@dataclass(frozen=True, slots=True)
class Artifact:
    artifact_id: str
    kind: str
    uri: str | None
    content_hash: str | None
    metadata: dict[str, Any] = field(default_factory=dict)


class ProviderPort(Protocol):
    provider_key: str
    capabilities: frozenset[Capability]

    def health(self) -> NormalizedError | None: ...


class ResearchPort(ProviderPort, Protocol):
    def search(self, query: str, *, limit: int = 10) -> list[Artifact]: ...


class LanguageModelPort(ProviderPort, Protocol):
    def generate(self, prompt: str, *, model: str | None = None) -> str: ...


class MediaPort(ProviderPort, Protocol):
    def create(self, request: dict[str, Any]) -> str: ...


class StoragePort(ProviderPort, Protocol):
    def put(self, artifact: Artifact) -> Artifact: ...


class ExchangeRatePort(ProviderPort, Protocol):
    def snapshot(self, base_currency: str, quote_currency: str) -> Any: ...


class MessagingPort(ProviderPort, Protocol):
    def send(self, destination: str, message: str) -> str: ...


class ClosedProviderRegistry:
    """Explicit registration prevents a vendor SDK from becoming Core policy."""

    def __init__(self, *, test_only: bool = False) -> None:
        self.test_only = test_only
        self._providers: dict[str, ProviderPort] = {}

    def register(self, provider: ProviderPort) -> None:
        if not self.test_only:
            raise RuntimeError("Production provider registry is closed; use an approved adapter configuration")
        key = provider.provider_key.strip().lower()
        if not key or key in self._providers:
            raise ValueError("Provider key is invalid or already registered")
        self._providers[key] = provider

    def resolve(self, provider_key: str) -> ProviderPort:
        try:
            return self._providers[provider_key.strip().lower()]
        except KeyError:
            raise LookupError("Provider is not registered") from None

    def keys(self) -> tuple[str, ...]:
        return tuple(self._providers)


def fake_provider_registry() -> ClosedProviderRegistry:
    return ClosedProviderRegistry(test_only=True)
