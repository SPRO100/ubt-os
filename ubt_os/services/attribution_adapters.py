"""Fail-closed source-adapter contract for Phase 7 attribution."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class AttributionAdapterCapabilities:
    signed_postback: bool = False
    webhook: bool = False
    polling: bool = False
    csv_import: bool = False
    direct_leads: bool = False


class AttributionSourceAdapter(Protocol):
    """Normalize external data without writing canonical database state."""

    adapter_key: str
    capabilities: AttributionAdapterCapabilities

    def normalize_conversion(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    def normalize_lead(self, payload: dict[str, Any]) -> dict[str, Any]: ...


class AttributionAdapterRegistry:
    """Only explicitly registered adapters can participate in ingestion."""

    def __init__(self) -> None:
        self._adapters: dict[str, AttributionSourceAdapter] = {}

    def register(self, adapter: AttributionSourceAdapter) -> None:
        key = adapter.adapter_key.strip().lower()
        if not key or key in self._adapters:
            raise ValueError("Attribution adapter key is invalid or duplicated")
        self._adapters[key] = adapter

    def resolve(self, adapter_key: str) -> AttributionSourceAdapter:
        try:
            return self._adapters[adapter_key.strip().lower()]
        except KeyError:
            raise LookupError("Attribution adapter is not registered") from None
