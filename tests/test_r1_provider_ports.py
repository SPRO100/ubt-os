"""Provider-neutral port and closed registry tests."""
from dataclasses import dataclass

import pytest

from ubt_os.core.provider_ports import (
    Capability,
    ClosedProviderRegistry,
    NormalizedError,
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
