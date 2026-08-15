"""Contract tests for the durable Supabase control-surface state adapter.

Mirrors the conformance style already used for
`JsonDocumentControlSurfaceStateStore` (control_surface_persistence.py's own
docstring: "a document that cannot round-trip here cannot be persisted by
any real server-owned adapter either") -- these prove this adapter answers
`ControlSurfaceStateStore`'s exact protocol (read/write/reserve/health)
against a real PostgREST wire shape, without a live database.
"""
from __future__ import annotations

import httpx
import pytest

from ubt_os.core.control_surface_persistence import ControlSurfaceStoreUnavailable, Partition
from ubt_os.core.control_surface_supabase_store import SupabaseControlSurfaceStateStore


def _store(handler) -> SupabaseControlSurfaceStateStore:
    return SupabaseControlSurfaceStateStore(
        supabase_url="https://project.supabase.co",
        service_key="service-role-test",
        transport=httpx.MockTransport(handler),
    )


def test_durable_is_true_unlike_every_in_repository_adapter() -> None:
    store = _store(lambda request: httpx.Response(200, json=[]))
    assert store.durable is True


def test_read_sends_the_exact_postgrest_filter_and_returns_the_document() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json=[{"document": {"hello": "world"}}])

    store = _store(handler)
    result = store.read(Partition.THREAD, "workspace-1:project-1")

    assert result == {"hello": "world"}
    assert len(captured) == 1
    request = captured[0]
    assert request.method == "GET"
    assert request.url.path == "/rest/v1/control_surface_state"
    assert request.url.params["partition"] == "eq.thread"
    assert request.url.params["entity_key"] == "eq.workspace-1:project-1"
    assert request.url.params["select"] == "document"
    assert request.headers["apikey"] == "service-role-test"
    assert request.headers["authorization"] == "Bearer service-role-test"


def test_read_returns_none_for_no_row_rather_than_raising() -> None:
    store = _store(lambda request: httpx.Response(200, json=[]))
    assert store.read(Partition.THREAD, "missing") is None


def test_read_raises_store_unavailable_on_a_transport_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    store = _store(handler)
    with pytest.raises(ControlSurfaceStoreUnavailable):
        store.read(Partition.THREAD, "workspace-1:project-1")


def test_write_upserts_with_merge_duplicates_on_the_composite_key() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(201)

    store = _store(handler)
    store.write(Partition.MESSAGE_LOG, "workspace-1:strategy_lab", {"messages": []})

    request = captured[0]
    assert request.method == "POST"
    assert request.url.params["on_conflict"] == "partition,entity_key"
    assert request.headers["prefer"] == "resolution=merge-duplicates,return=minimal"
    import json

    body = json.loads(request.content)
    assert body["partition"] == "message_log"
    assert body["entity_key"] == "workspace-1:strategy_lab"
    assert body["document"] == {"messages": []}


def test_write_raises_store_unavailable_on_an_error_response() -> None:
    store = _store(lambda request: httpx.Response(500, json={"message": "boom"}))
    with pytest.raises(ControlSurfaceStoreUnavailable):
        store.write(Partition.THREAD, "workspace-1:project-1", {})


def test_reserve_claims_an_unclaimed_key() -> None:
    store = _store(lambda request: httpx.Response(201))
    assert store.reserve(Partition.REQUEST_LEDGER, "workspace-1:req-1") is True


def test_reserve_reports_an_already_claimed_key_as_false_not_an_outage() -> None:
    store = _store(lambda request: httpx.Response(409, json={"message": "duplicate key"}))
    assert store.reserve(Partition.REQUEST_LEDGER, "workspace-1:req-1") is False


def test_reserve_raises_store_unavailable_on_a_genuine_outage() -> None:
    store = _store(lambda request: httpx.Response(500, json={"message": "boom"}))
    with pytest.raises(ControlSurfaceStoreUnavailable):
        store.reserve(Partition.REQUEST_LEDGER, "workspace-1:req-1")


def test_health_is_none_when_the_backend_answers() -> None:
    store = _store(lambda request: httpx.Response(200, json=[]))
    assert store.health() is None


def test_health_reports_a_normalized_retryable_error_on_a_transport_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    store = _store(handler)
    error = store.health()
    assert error is not None
    assert error.code == "state_store_unavailable"
    assert error.retryable is True


def test_round_trips_a_document_through_write_then_read_against_one_backing_dict() -> None:
    """Not a live database, but proves the two methods agree on the wire
    shape with each other, the way `JsonDocumentControlSurfaceStateStore`'s
    own conformance test proves the shape survives a serialize boundary.
    """
    backing: dict[str, dict] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            import json

            payload = json.loads(request.content)
            backing[(payload["partition"], payload["entity_key"])] = payload["document"]
            return httpx.Response(201)
        key = (request.url.params["partition"].removeprefix("eq."), request.url.params["entity_key"].removeprefix("eq."))
        document = backing.get(key)
        rows = [{"document": document}] if document is not None else []
        return httpx.Response(200, json=rows)

    store = _store(handler)
    store.write(Partition.ACTIVE_CONTEXT, "workspace-1:user-1", {"project_id": "project-a"})
    assert store.read(Partition.ACTIVE_CONTEXT, "workspace-1:user-1") == {"project_id": "project-a"}
