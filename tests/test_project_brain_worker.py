"""Phase 4 worker enforces closed handlers and persisted budgets."""
from __future__ import annotations

from typing import Any

import pytest

from ubt_os.workers.project_brain import ProjectBrainWorker, ResearchResult

JOB_ID = "77777777-7777-4777-8777-777777777777"
LEASE_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
RUN_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
WORKSPACE_ID = "11111111-1111-4111-8111-111111111111"
ITEM_1 = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
ITEM_2 = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"


class FakeBrain:
    def __init__(
        self,
        job: dict[str, Any] | None,
        queue: list[dict[str, Any]] | None = None,
    ) -> None:
        self.job = job
        self.queue = queue or []
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def schedule_due(self, **kwargs: Any) -> int:
        self.calls.append(("schedule_due", kwargs))
        return 0

    async def claim_run(self, **kwargs: Any) -> dict[str, Any] | None:
        self.calls.append(("claim", kwargs))
        return self.job

    async def start_run(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("start", kwargs))
        return {"status": "running"}

    async def list_research_queue(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(("queue", kwargs))
        return self.queue

    async def mark_research_item(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("mark", kwargs))
        return {"status": kwargs["status"]}

    async def get_learning_settings(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("settings", kwargs))
        return {"digest_min_changes": 1}

    async def finish_run(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("finish", kwargs))
        return {
            "status": kwargs["status"],
            "spent_minor": sum(
                call["actual_cost_minor"]
                for name, call in self.calls
                if name == "mark"
            ),
            "significant_changes": kwargs["significant_changes"],
        }


class FakeJobs:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def complete(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("complete", kwargs))
        return {"status": "succeeded"}

    async def fail(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("fail", kwargs))
        return {"status": "dead_letter"}


def _job(*, max_seconds: int = 60, max_cost_minor: int = 5) -> dict[str, Any]:
    return {
        "id": JOB_ID,
        "lease_token": LEASE_ID,
        "workspace_id": WORKSPACE_ID,
        "payload": {
            "run_id": RUN_ID,
            "time_cap_seconds": max_seconds,
            "cost_cap_minor": max_cost_minor,
            "currency": "USD",
        },
    }


def _queue() -> list[dict[str, Any]]:
    return [
        {
            "id": ITEM_1,
            "source_type": "approved",
            "estimated_cost_minor": 5,
        },
        {
            "id": ITEM_2,
            "source_type": "approved",
            "estimated_cost_minor": 1,
        },
    ]


@pytest.mark.asyncio
async def test_empty_queue_still_runs_scheduler_without_claiming():
    brain = FakeBrain(None)
    jobs = FakeJobs()
    worker = ProjectBrainWorker(
        worker_id="brain-worker-1",
        project_brain=brain,
        durable_jobs=jobs,
        handlers={},
    )

    assert await worker.run_once(trace_id="trace-empty") is False
    assert [name for name, _ in brain.calls] == ["schedule_due", "claim"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_monetary_cap_stops_before_next_research_item_and_builds_digest():
    brain = FakeBrain(_job(), _queue())
    jobs = FakeJobs()
    handled: list[str] = []

    async def researcher(item: dict[str, Any], remaining: int) -> ResearchResult:
        handled.append(str(item["id"]))
        assert remaining == 5
        return ResearchResult(
            status="succeeded",
            summary="Material offer terms change detected",
            actual_cost_minor=5,
            significant_change=True,
        )

    worker = ProjectBrainWorker(
        worker_id="brain-worker-1",
        project_brain=brain,
        durable_jobs=jobs,
        handlers={"approved": researcher},
    )

    assert await worker.run_once(trace_id="trace-budget") is True
    assert handled == [ITEM_1]
    marks = [payload for name, payload in brain.calls if name == "mark"]
    assert len(marks) == 1
    finish = [payload for name, payload in brain.calls if name == "finish"][0]
    assert finish["status"] == "succeeded"
    assert finish["significant_changes"] == 1
    assert finish["digest"]["change_count"] == 1
    assert [name for name, _ in jobs.calls] == ["complete"]


@pytest.mark.asyncio
async def test_unregistered_researcher_fails_closed_without_spend():
    item = {
        "id": ITEM_1,
        "source_type": "external_policy",
        "estimated_cost_minor": 0,
    }
    brain = FakeBrain(_job(), [item])
    jobs = FakeJobs()
    worker = ProjectBrainWorker(
        worker_id="brain-worker-1",
        project_brain=brain,
        durable_jobs=jobs,
        handlers={},
    )

    assert await worker.run_once(trace_id="trace-closed") is True
    mark = [payload for name, payload in brain.calls if name == "mark"][0]
    assert mark["status"] == "skipped"
    assert mark["actual_cost_minor"] == 0
    assert "No approved researcher" in mark["result_summary"]


@pytest.mark.asyncio
async def test_researcher_cannot_report_spend_above_remaining_cap():
    brain = FakeBrain(_job(), [_queue()[0]])
    jobs = FakeJobs()

    async def overspend(
        _item: dict[str, Any],
        _remaining: int,
    ) -> ResearchResult:
        return ResearchResult(
            status="succeeded",
            summary="Provider contract violation",
            actual_cost_minor=6,
        )

    worker = ProjectBrainWorker(
        worker_id="brain-worker-1",
        project_brain=brain,
        durable_jobs=jobs,
        handlers={"approved": overspend},
    )

    assert await worker.run_once(trace_id="trace-over") is True
    assert [name for name, _ in jobs.calls] == ["fail"]
    finish = [payload for name, payload in brain.calls if name == "finish"][0]
    assert finish["status"] == "failed"
    assert not any(name == "mark" for name, _ in brain.calls)
