"""Unit gates for the canonical Phase 6 publication worker."""
from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest

from ubt_os.services.publication_adapters import (
    AdapterCapabilities,
    NormalizedPublicationError,
    PublicationAdapterRegistry,
    PublicationResult,
)
from ubt_os.workers.publication import PublicationWorker

PUBLICATION_ID = "11111111-1111-4111-8111-111111111111"
JOB_ID = "22222222-2222-4222-8222-222222222222"
LEASE_ID = "33333333-3333-4333-8333-333333333333"


class Store:
    def __init__(self) -> None:
        self.claims: list[dict[str, Any]] = []
        self.delivery_value: dict[str, Any] = {
            "publication": {
                "id": PUBLICATION_ID,
                "remote_request_id": None,
            },
            "connection": {"adapter_key": "canary"},
            "account": {
                "consecutive_failures": 0,
                "auto_pause_threshold": 3,
            },
        }
        self.deferred: list[dict[str, Any]] = []
        self.confirmed: list[dict[str, Any]] = []
        self.failed: list[dict[str, Any]] = []

    async def claim(self, **_kwargs: Any) -> dict[str, Any] | None:
        return self.claims.pop(0) if self.claims else None

    async def delivery(self, **_kwargs: Any) -> dict[str, Any]:
        return self.delivery_value

    async def defer(self, **kwargs: Any) -> dict[str, Any]:
        self.deferred.append(kwargs)
        return {"state": "processing"}

    async def confirm(self, **kwargs: Any) -> dict[str, Any]:
        self.confirmed.append(kwargs)
        return {"state": "published"}

    async def fail(self, **kwargs: Any) -> dict[str, Any]:
        self.failed.append(kwargs)
        return {"state": "retry_wait"}


class CanaryAdapter:
    adapter_key = "canary"

    def __init__(self) -> None:
        self.publish_calls = 0
        self.poll_calls = 0
        self.fail = False

    async def validate_connection(self, _connection: dict[str, Any]) -> bool:
        return True

    async def fetch_capabilities(
        self,
        _connection: dict[str, Any],
    ) -> AdapterCapabilities:
        return AdapterCapabilities(
            supports_draft=True,
            supports_schedule=True,
            supports_cancel=True,
            supports_metrics=True,
            supports_token_refresh=True,
            idempotent_publish=True,
            asynchronous_confirmation=True,
        )

    async def publish(self, _delivery: dict[str, Any]) -> PublicationResult:
        self.publish_calls += 1
        if self.fail:
            raise TimeoutError("provider timeout")
        return PublicationResult(
            status="pending",
            remote_request_id="remote-request-1",
            response_snapshot={"status": "accepted"},
            poll_after_seconds=1,
        )

    async def fetch_status(
        self,
        _delivery: dict[str, Any],
        _remote_request_id: str,
    ) -> PublicationResult:
        self.poll_calls += 1
        return PublicationResult(
            status="confirmed",
            platform_post_id="real-platform-post-42",
            post_url="https://social.example/posts/42",
            response_snapshot={"status": "published"},
        )

    def normalize_error(self, error: Exception) -> NormalizedPublicationError:
        return NormalizedPublicationError(
            code="provider_timeout",
            summary=str(error),
            safe_to_retry=True,
            response_snapshot={"status": "timeout"},
        )


def _job(attempt_no: int) -> dict[str, Any]:
    return {
        "id": JOB_ID,
        "lease_token": LEASE_ID,
        "attempts_count": attempt_no,
    }


@pytest.mark.asyncio
async def test_async_request_is_polled_before_real_post_is_confirmed():
    store = Store()
    store.claims = [_job(1), _job(2)]
    adapter = CanaryAdapter()
    registry = PublicationAdapterRegistry()
    registry.register(adapter)  # type: ignore[arg-type]
    worker = PublicationWorker(
        worker_id="publication-test",
        store=store,
        adapters=registry,
    )

    assert await worker.run_once(trace_id="submit") is True
    assert len(store.deferred) == 1
    assert store.deferred[0]["remote_request_id"] == "remote-request-1"
    assert store.confirmed == []

    store.delivery_value["publication"]["remote_request_id"] = "remote-request-1"
    assert await worker.run_once(trace_id="poll") is True
    assert adapter.publish_calls == 1
    assert adapter.poll_calls == 1
    assert store.confirmed[0]["platform_post_id"] == "real-platform-post-42"


@pytest.mark.asyncio
async def test_retryable_failure_is_persisted_and_threshold_sends_alert():
    store = Store()
    store.claims = [_job(3)]
    store.delivery_value["account"] = {
        "consecutive_failures": 2,
        "auto_pause_threshold": 3,
    }
    adapter = CanaryAdapter()
    adapter.fail = True
    registry = PublicationAdapterRegistry()
    registry.register(adapter)  # type: ignore[arg-type]
    alerts: list[str] = []

    async def alert(message: str) -> None:
        alerts.append(message)

    worker = PublicationWorker(
        worker_id="publication-test",
        store=store,
        adapters=registry,
        alert_sender=alert,
    )
    assert await worker.run_once(trace_id="failure") is True
    assert store.failed[0]["safe_to_retry"] is True
    assert store.failed[0]["error_code"] == "provider_timeout"
    assert alerts and "автоматически поставлен на паузу" in alerts[0]


def test_result_contract_never_accepts_request_id_as_confirmation():
    with pytest.raises(ValueError):
        PublicationResult(
            status="confirmed",
            remote_request_id="only-a-request",
            response_snapshot={},
        )
    pending = PublicationResult(
        status="pending",
        remote_request_id="request-1",
        response_snapshot={},
    )
    assert pending.platform_post_id is None


def test_adapter_registry_fails_closed():
    registry = PublicationAdapterRegistry()
    with pytest.raises(LookupError, match="not registered"):
        registry.resolve("legacy-implicit-adapter")
