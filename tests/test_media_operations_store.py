from __future__ import annotations

from uuid import UUID

import pytest

from ubt_os.services.media_operations import MediaOperationStore

WORKSPACE_ID = UUID("11111111-1111-4111-8111-111111111111")
PROJECT_ID = UUID("22222222-2222-4222-8222-222222222222")
OPERATION_ID = UUID("33333333-3333-4333-8333-333333333333")


class DataClient:
    def __init__(self) -> None:
        self.rpc_calls: list[tuple[str, dict]] = []
        self.rows_calls: list[tuple[str, list]] = []

    async def call_rpc(self, name: str, arguments: dict, *, trace_id: str) -> list[dict]:
        self.rpc_calls.append((name, arguments))
        if name == "create_media_operation_v1":
            return [{"operation_id": str(OPERATION_ID), "status": "queued", "replayed": False, "attempts_count": 0}]
        if name == "cleanup_media_operations_v1":
            return [{"cleanup_media_operations_v1": 2}]
        return [{"operation_id": str(OPERATION_ID), "status": "running", "attempts_count": 1, "updated_at": "2026-01-01T00:00:00Z"}]

    async def rows(self, table: str, params: list, *, trace_id: str) -> list[dict]:
        self.rows_calls.append((table, params))
        return []


@pytest.mark.asyncio
async def test_create_uses_canonical_fingerprint_and_typed_rpc() -> None:
    data = DataClient()
    store = MediaOperationStore(data)
    result = await store.create(
        operation_id=OPERATION_ID, workspace_id=WORKSPACE_ID, project_id=PROJECT_ID,
        subproject_id="sub", operation_type="caption", idempotency_key="media-store-1",
        payload={"text": "hello", "subproject_id": "sub"}, actor_id=str(UUID(int=1)), trace_id="trace-1",
    )
    assert result["status"] == "queued"
    name, args = data.rpc_calls[0]
    assert name == "create_media_operation_v1"
    assert len(args["p_request_fingerprint"]) == 64
    assert args["p_operation_type"] == "caption"


@pytest.mark.asyncio
async def test_transition_passes_expected_status_for_optimistic_concurrency() -> None:
    data = DataClient()
    store = MediaOperationStore(data)
    result = await store.transition(
        operation_id=OPERATION_ID, workspace_id=WORKSPACE_ID,
        project_id=PROJECT_ID,
        expected_status="queued", next_status="running", trace_id="trace-2",
    )
    assert result["status"] == "running"
    assert data.rpc_calls[0][0] == "transition_media_operation_v1"
    assert data.rpc_calls[0][1]["p_expected_status"] == "queued"
    assert data.rpc_calls[0][1]["p_next_status"] == "running"


@pytest.mark.asyncio
async def test_transition_supports_explicit_retry_wait_to_running() -> None:
    data = DataClient()
    store = MediaOperationStore(data)
    result = await store.transition(
        operation_id=OPERATION_ID, workspace_id=WORKSPACE_ID,
        project_id=PROJECT_ID,
        expected_status="retry_wait", next_status="running", trace_id="trace-retry",
    )
    assert result["status"] == "running"
    assert data.rpc_calls[0][1]["p_expected_status"] == "retry_wait"


@pytest.mark.asyncio
async def test_get_is_project_scoped_and_reads_attempts_only_after_operation_match() -> None:
    data = DataClient()
    store = MediaOperationStore(data)
    assert await store.get(
        workspace_id=WORKSPACE_ID, project_id=PROJECT_ID, operation_id=OPERATION_ID, trace_id="trace-3"
    ) is None
    assert [call[0] for call in data.rows_calls] == ["media_operations"]


@pytest.mark.asyncio
async def test_cleanup_uses_bounded_archive_rpc() -> None:
    data = DataClient()
    store = MediaOperationStore(data)
    assert await store.cleanup(before="2026-01-01T00:00:00Z", limit=10, trace_id="trace-cleanup") == 2
    assert data.rpc_calls[0][0] == "cleanup_media_operations_v1"
    assert data.rpc_calls[0][1]["p_limit"] == 10
