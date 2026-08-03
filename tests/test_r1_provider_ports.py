"""Provider-neutral port and closed registry tests."""
from dataclasses import dataclass

import pytest

from ubt_os.core.provider_ports import (
    AuditRecord,
    Capability,
    ClosedProviderRegistry,
    NormalizedError,
    ModerationStatus,
    Provenance,
    fake_provider_registry,
)


@dataclass
class FakeProvider:
    provider_key: str = "fake"
    capabilities: frozenset[Capability] = frozenset({Capability.SOURCE})

    def health(self) -> NormalizedError | None:
        return None


def test_closed_registry_requires_explicit_registration() -> None:
    registry = fake_provider_registry()
    provider = FakeProvider()
    registry.register(provider)
    assert registry.resolve("FAKE") is provider
    with pytest.raises(ValueError):
        registry.register(provider)
    with pytest.raises(LookupError):
        ClosedProviderRegistry().resolve("fake")
    with pytest.raises(RuntimeError):
        ClosedProviderRegistry().register(provider)


def test_shared_provenance_moderation_audit_and_error_contracts_are_typed() -> None:
    provenance = Provenance("research", "source-1", "2026-08-03T00:00:00Z")
    audit = AuditRecord("artifact.created", "owner", "2026-08-03T00:00:00Z", "corr-1")
    assert provenance.source_kind == "research"
    assert audit.event_type == "artifact.created"
    assert ModerationStatus.PENDING.value == "pending"
