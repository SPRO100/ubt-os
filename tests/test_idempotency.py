"""Unit tests for the Redis-backed mutation idempotency contract."""
from __future__ import annotations

from typing import Any

import pytest

from ubt_os.api.errors import ApiProblem
from ubt_os.services.idempotency import RedisIdempotencyStore


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    async def set(
        self,
        key: str,
        value: str,
        *,
        ex: int,
        nx: bool = False,
        xx: bool = False,
    ) -> bool:
        if nx and key in self.values:
            return False
        if xx and key not in self.values:
            return False
        self.values[key] = value
        return True

    async def get(self, key: str) -> str | None:
        return self.values.get(key)

    async def aclose(self) -> None:
        return None


def _store(redis: FakeRedis | None = None) -> RedisIdempotencyStore:
    return RedisIdempotencyStore(
        None,
        86_400,
        client=redis,  # type: ignore[arg-type]
    )


@pytest.mark.asyncio
async def test_successful_mutation_is_executed_once_and_replayed():
    store = _store(FakeRedis())
    calls = 0

    async def operation() -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return {"reply": "ok"}

    first = await store.execute(
        route="/api/v1/example",
        key="request-key-1",
        payload={"message": "same"},
        operation=operation,
    )
    replay = await store.execute(
        route="/api/v1/example",
        key="request-key-1",
        payload={"message": "same"},
        operation=operation,
    )

    assert first == replay == {"reply": "ok"}
    assert calls == 1


@pytest.mark.asyncio
async def test_typed_decision_replay_is_marked_without_changing_legacy_shapes():
    store = _store(FakeRedis())

    async def operation() -> dict[str, Any]:
        return {"status": "approved", "replayed": False}

    first = await store.execute(
        route="/api/v1/project-action",
        key="decision-key-1",
        payload={"reason": "same"},
        operation=operation,
    )
    replay = await store.execute(
        route="/api/v1/project-action",
        key="decision-key-1",
        payload={"reason": "same"},
        operation=operation,
    )

    assert first["replayed"] is False
    assert replay["replayed"] is True


@pytest.mark.asyncio
async def test_reused_key_with_different_payload_is_rejected():
    store = _store(FakeRedis())

    async def operation() -> dict[str, Any]:
        return {"reply": "ok"}

    await store.execute(
        route="/api/v1/example",
        key="request-key-1",
        payload={"message": "first"},
        operation=operation,
    )
    with pytest.raises(ApiProblem) as exc_info:
        await store.execute(
            route="/api/v1/example",
            key="request-key-1",
            payload={"message": "second"},
            operation=operation,
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "idempotency_conflict"


@pytest.mark.asyncio
async def test_ambiguous_failure_keeps_reservation_and_blocks_retry():
    store = _store(FakeRedis())

    async def failing_operation() -> dict[str, Any]:
        raise RuntimeError("upstream timed out")

    with pytest.raises(RuntimeError):
        await store.execute(
            route="/api/v1/example",
            key="request-key-1",
            payload={"message": "same"},
            operation=failing_operation,
        )
    with pytest.raises(ApiProblem) as exc_info:
        await store.execute(
            route="/api/v1/example",
            key="request-key-1",
            payload={"message": "same"},
            operation=failing_operation,
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "request_in_progress"
    assert exc_info.value.headers == {"Retry-After": "5"}


@pytest.mark.asyncio
async def test_missing_redis_fails_closed_before_mutation():
    store = _store()
    called = False

    async def operation() -> dict[str, Any]:
        nonlocal called
        called = True
        return {"reply": "unsafe"}

    with pytest.raises(ApiProblem) as exc_info:
        await store.execute(
            route="/api/v1/example",
            key="request-key-1",
            payload={},
            operation=operation,
        )

    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "idempotency_unavailable"
    assert called is False
