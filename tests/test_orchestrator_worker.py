"""Phase 3 worker executes only policy-approved registered actions."""
from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest

from ubt_os.workers.orchestrator import ActionExecutionContext, OrchestratorWorker

JOB_ID = "77777777-7777-4777-8777-777777777777"
LEASE_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ACTION_ID = "99999999-9999-4999-8999-999999999999"
WORKSPACE_ID = "11111111-1111-4111-8111-111111111111"
ACTOR_ID = "22222222-2222-4222-8222-222222222222"


class FakeJobs:
    def __init__(
        self,
        job: dict[str, Any] | None,
        *,
        failure_status: str = "retry_wait",
    ) -> None:
        self.job = job
        self.failure_status = failure_status
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def claim_orchestrator_action(self, **kwargs: Any) -> dict[str, Any] | None:
        self.calls.append(("claim", kwargs))
        return self.job

    async def complete(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("complete", kwargs))
        return {"status": "succeeded"}

    async def fail(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("fail", kwargs))
        return {"status": self.failure_status}


class FakeControl:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def start_execution(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("start", kwargs))
        return {"status": "running"}

    async def finish_execution(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("finish", kwargs))
        return {"status": kwargs["status"]}


def _job(action_type: str = "runbook.checklist") -> dict[str, Any]:
    return {
        "id": JOB_ID,
        "workspace_id": WORKSPACE_ID,
        "project_id": None,
        "attempts_count": 2,
        "lease_token": LEASE_ID,
        "payload": {
            "action_id": ACTION_ID,
            "action_type": action_type,
            "action_domain": "internal",
            "created_by_auth_user_id": ACTOR_ID,
            "payload": {"steps": ["validate", "record"]},
        },
    }


@pytest.mark.asyncio
async def test_approved_registered_runbook_is_executed_and_completed():
    jobs = FakeJobs(_job())
    control = FakeControl()
    received: list[ActionExecutionContext] = []

    async def handler(context: ActionExecutionContext) -> dict[str, Any]:
        received.append(context)
        return {"completed_steps": len(context.payload["steps"])}

    worker = OrchestratorWorker(
        worker_id="worker-1",
        durable_jobs=jobs,
        control_store=control,
        handlers={"runbook.checklist": handler},
    )

    assert await worker.run_once(trace_id="trace-1") is True
    assert len(received) == 1
    assert received[0].payload == {"steps": ["validate", "record"]}
    assert received[0].attempt_no == 2
    assert received[0].workspace_id == UUID(WORKSPACE_ID)
    assert [name for name, _ in control.calls] == ["start", "finish"]
    assert control.calls[0][1]["attempt_no"] == 2
    assert control.calls[-1][1]["status"] == "succeeded"
    assert [name for name, _ in jobs.calls] == ["claim", "complete"]


@pytest.mark.asyncio
async def test_unregistered_action_fails_closed_and_remains_retryable():
    jobs = FakeJobs(_job("publication.unsupported"))
    control = FakeControl()
    worker = OrchestratorWorker(
        worker_id="worker-1",
        durable_jobs=jobs,
        control_store=control,
        handlers={},
    )

    assert await worker.run_once(trace_id="trace-2") is True
    assert [name for name, _ in jobs.calls] == ["claim", "fail"]
    assert control.calls[-1][1]["status"] == "retrying"
    assert "No registered handler" in control.calls[-1][1]["error_summary"]


@pytest.mark.asyncio
async def test_exhausted_retry_budget_marks_execution_failed_for_dlq():
    jobs = FakeJobs(_job("publication.unsupported"), failure_status="dead_letter")
    control = FakeControl()
    worker = OrchestratorWorker(
        worker_id="worker-dlq",
        durable_jobs=jobs,
        control_store=control,
        handlers={},
    )

    assert await worker.run_once(trace_id="trace-dlq") is True
    assert control.calls[-1][1]["status"] == "failed"
    assert [name for name, _ in jobs.calls] == ["claim", "fail"]


@pytest.mark.asyncio
async def test_empty_or_paused_queue_does_not_start_execution():
    jobs = FakeJobs(None)
    control = FakeControl()
    worker = OrchestratorWorker(
        worker_id="worker-1",
        durable_jobs=jobs,
        control_store=control,
        handlers={},
    )

    assert await worker.run_once(trace_id="trace-3") is False
    assert control.calls == []


@pytest.mark.asyncio
async def test_secret_shaped_handler_result_is_failed_before_persistence():
    jobs = FakeJobs(_job())
    control = FakeControl()

    async def unsafe_handler(
        _context: ActionExecutionContext,
    ) -> dict[str, Any]:
        return {"api_key": "must-not-be-persisted"}

    worker = OrchestratorWorker(
        worker_id="worker-1",
        durable_jobs=jobs,
        control_store=control,
        handlers={"runbook.checklist": unsafe_handler},
    )

    assert await worker.run_once(trace_id="trace-4") is True
    assert [name for name, _ in jobs.calls] == ["claim", "fail"]
    assert "forbidden key" in control.calls[-1][1]["error_summary"]
