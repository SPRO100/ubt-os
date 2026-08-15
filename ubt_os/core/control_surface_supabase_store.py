"""Durable Supabase adapter for the control-surface state protocol.

`ControlSurfaceEngine` (control_surfaces_core.py) calls its store
synchronously -- the protocol in control_surface_persistence.py declares
plain `def`, not `async def`, matching the in-memory and JSON reference
adapters it ships with. This adapter keeps that contract (so the engine
itself never changes) by making blocking HTTP calls through a dedicated
`httpx.Client`; the one caller that owns this adapter
(`ubt_os.services.control_surface_resolver`) runs every engine call inside
`asyncio.to_thread` so the blocking I/O never occupies the event loop.

Table schema: `deploy/40_control_surface_state.sql`. Every method maps to
exactly one PostgREST request -- see each method's docstring for the exact
shape relied on.
"""
from __future__ import annotations

from typing import Any

import httpx

from ubt_os.core.control_surface_persistence import ControlSurfaceStoreUnavailable, Partition
from ubt_os.core.provider_ports import NormalizedError


class SupabaseControlSurfaceStateStore:
    """Blocking Supabase REST adapter; honestly reports `durable = True`.

    Unlike `InMemoryControlSurfaceStateStore`/`JsonDocumentControlSurfaceStateStore`,
    state written here survives a process restart -- the property the engine's
    own `state_is_durable()` reports to callers.
    """

    durable = True

    def __init__(
        self,
        *,
        supabase_url: str,
        service_key: str,
        timeout_seconds: float = 10.0,
        store_key: str = "supabase",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.store_key = store_key
        self._base_url = f"{supabase_url.rstrip('/')}/rest/v1/"
        self._headers = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
        }
        self._timeout = timeout_seconds
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self._base_url, timeout=self._timeout, headers=self._headers, transport=self._transport
        )

    def read(self, partition: Partition, entity_key: str) -> dict[str, Any] | None:
        """`GET control_surface_state?partition=eq.&entity_key=eq.&select=document&limit=1`."""
        try:
            with self._client() as client:
                response = client.get(
                    "control_surface_state",
                    params={
                        "partition": f"eq.{partition.value}",
                        "entity_key": f"eq.{entity_key}",
                        "select": "document",
                        "limit": "1",
                    },
                )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ControlSurfaceStoreUnavailable(f"control-surface state read failed: {exc}") from exc
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        document = rows[0].get("document")
        return document if isinstance(document, dict) else None

    def write(self, partition: Partition, entity_key: str, document: dict[str, Any]) -> None:
        """Upsert via `Prefer: resolution=merge-duplicates` on the (partition, entity_key) key."""
        try:
            with self._client() as client:
                response = client.post(
                    "control_surface_state",
                    params={"on_conflict": "partition,entity_key"},
                    headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
                    json={
                        "partition": partition.value,
                        "entity_key": entity_key,
                        "document": document,
                        "updated_at": "now()",
                    },
                )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ControlSurfaceStoreUnavailable(f"control-surface state write failed: {exc}") from exc

    def reserve(self, partition: Partition, entity_key: str) -> bool:
        """Plain insert into the reservations table; the primary key makes this atomic.

        A unique-constraint violation (409) means another caller already
        claimed this key -- that is the honest `False`, not an outage.
        """
        try:
            with self._client() as client:
                response = client.post(
                    "control_surface_reservations",
                    headers={"Prefer": "return=minimal"},
                    json={"partition": partition.value, "entity_key": entity_key},
                )
        except httpx.HTTPError as exc:
            raise ControlSurfaceStoreUnavailable(f"control-surface reserve failed: {exc}") from exc
        if response.status_code == 409:
            return False
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ControlSurfaceStoreUnavailable(f"control-surface reserve failed: {exc}") from exc
        return True

    def health(self) -> NormalizedError | None:
        try:
            with self._client() as client:
                response = client.get(
                    "control_surface_state",
                    params={"select": "partition", "limit": "1"},
                )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            return NormalizedError("state_store_unavailable", f"control-surface state store is unavailable: {exc}", retryable=True)
        return None
