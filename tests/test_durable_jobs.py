"""Unit contract for the Postgres durable job adapter."""
from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest

from ubt_os.services.durable_jobs import (
    DurableJobStore,
    sanitize_job_error_summary,
)

JOB_ID = UUID("77777777-7777-4777-8777-777777777777")
LEASE_ID = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")


class FakeDataClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any], str]] = []

    async def call_rpc(
        self,
        function_name: str,
        arguments: dict[str, Any],
        *,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        self.calls.append((function_name, arguments, trace_id))
        if function_name == "reap_expired_jobs_v2":
            return [{"reap_expired_jobs_v2": 2}]
        return [{"id": str(JOB_ID), "lease_token": str(LEASE_ID)}]


@pytest.mark.asyncio
async def test_worker_uses_transactional_claim_heartbeat_complete_and_reap():
    client = FakeDataClient()
    store = DurableJobStore(client)

    claimed = await store.claim(
        worker_id="worker-1",
        lease_seconds=45,
        job_type="task.pipeline",
        trace_id="trace-1",
    )
    heartbeat = await store.heartbeat(
        job_id=JOB_ID,
        lease_token=LEASE_ID,
        extend_seconds=90,
        trace_id="trace-2",
    )
    completed = await store.complete(
        job_id=JOB_ID,
        lease_token=LEASE_ID,
        result={"artifact_id": "artifact-1"},
        trace_id="trace-3",
    )
    reaped = await store.reap_expired(limit=25, trace_id="trace-4")

    assert claimed == {"id": str(JOB_ID), "lease_token": str(LEASE_ID)}
    assert heartbeat["id"] == str(JOB_ID)
    assert completed["id"] == str(JOB_ID)
    assert reaped == 2
    assert [call[0] for call in client.calls] == [
        "claim_job_v2",
        "heartbeat_job_v2",
        "complete_job_v2",
        "reap_expired_jobs_v2",
    ]
    assert client.calls[0][1] == {
        "p_worker_id": "worker-1",
        "p_lease_seconds": 45,
        "p_job_type": "task.pipeline",
    }


@pytest.mark.asyncio
async def test_orchestrator_claim_uses_pause_aware_c1_rpc():
    client = FakeDataClient()
    store = DurableJobStore(client)

    claimed = await store.claim_orchestrator_action(
        worker_id="control-worker-1",
        lease_seconds=75,
        trace_id="trace-control",
    )

    assert claimed is not None
    assert client.calls[-1] == (
        "claim_orchestrator_action_c1",
        {"p_worker_id": "control-worker-1", "p_lease_seconds": 75},
        "trace-control",
    )


def test_job_error_summary_redacts_credentials_and_control_characters():
    raw = (
        "redis://worker:super-secret@internal failed\n"  # secret-scan: allow — redaction fixture
        "Authorization: BearerSecretValue "
        "token=abcdefghijklmnopqrstuvwxyz0123456789ABCDEFG"
    )
    safe = sanitize_job_error_summary(raw)

    assert "super-secret" not in safe
    assert "BearerSecretValue" not in safe
    assert "abcdefghijklmnopqrstuvwxyz" not in safe
    assert "\n" not in safe
    assert safe == (
        "redis://[redacted]@internal failed "
        "Authorization=[redacted] token=[redacted]"
    )
