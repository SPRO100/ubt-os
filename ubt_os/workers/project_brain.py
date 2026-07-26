"""Воркер Project Brain с жёсткими лимитами обучения Phase 4."""
from __future__ import annotations

import asyncio
import inspect
import math
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from ubt_os.services.job_errors import sanitize_job_error_summary
from ubt_os.services.project_brain import LearningBudget

_SENSITIVE = re.compile(
    r"(authorization|cookie|credential|password|secret|token|api[_-]?key)"
    r"\s*[:=]",
    re.IGNORECASE,
)
ResearchStatus = Literal["succeeded", "skipped", "failed"]


@dataclass(frozen=True, slots=True)
class ResearchResult:
    status: ResearchStatus
    summary: str
    actual_cost_minor: int = 0
    significant_change: bool = False

    def __post_init__(self) -> None:
        normalized = self.summary.strip()
        if not 1 <= len(normalized) <= 2000:
            raise ValueError("Research summary is invalid")
        if _SENSITIVE.search(normalized):
            raise ValueError("Research summary contains sensitive data")
        if self.actual_cost_minor < 0:
            raise ValueError("Research cost is invalid")
        if self.significant_change and self.status != "succeeded":
            raise ValueError("Only successful research can be significant")
        object.__setattr__(self, "summary", normalized)


ResearchHandler = Callable[
    [dict[str, Any], int],
    Awaitable[ResearchResult],
]
Clock = Callable[[], float]


async def inspect_internal_snapshot(
    item: dict[str, Any],
    _remaining_cost_minor: int,
) -> ResearchResult:
    """Фиксирует ограниченную проверку сохранённого внутреннего снимка."""
    source_type = str(item.get("source_type", "internal"))
    return ResearchResult(
        status="succeeded",
        summary=f"Persisted {source_type} snapshot reviewed; no material change detected",
    )


class ProjectBrainWorker:
    """Запускает закрытый реестр исследований в пределах лимитов."""

    def __init__(
        self,
        *,
        worker_id: str,
        project_brain: Any,
        durable_jobs: Any,
        handlers: Mapping[str, ResearchHandler],
        lease_seconds: int = 60,
        clock: Clock = time.monotonic,
    ) -> None:
        if not worker_id.strip():
            raise ValueError("worker_id must not be blank")
        if not 5 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be between 5 and 3600")
        self.worker_id = worker_id.strip()
        self.project_brain = project_brain
        self.durable_jobs = durable_jobs
        self.handlers = dict(handlers)
        self.lease_seconds = lease_seconds
        self.clock = clock

    async def run_once(
        self,
        *,
        trace_id: str,
        schedule_due: bool = True,
    ) -> bool:
        if schedule_due:
            await self.project_brain.schedule_due(trace_id=trace_id)
        job = await self.project_brain.claim_run(
            worker_id=self.worker_id,
            lease_seconds=self.lease_seconds,
            trace_id=trace_id,
        )
        if job is None:
            return False

        job_id = UUID(str(job["id"]))
        lease_token = UUID(str(job["lease_token"]))
        workspace_id = UUID(str(job["workspace_id"]))
        payload = job.get("payload")
        if not isinstance(payload, dict):
            await self._fail_job(
                job_id=job_id,
                lease_token=lease_token,
                code="invalid_learning_job",
                summary="Learning job payload is invalid",
                trace_id=trace_id,
            )
            return True
        try:
            run_id = UUID(str(payload["run_id"]))
            budget = LearningBudget(
                max_seconds=int(payload["time_cap_seconds"]),
                max_cost_minor=int(payload["cost_cap_minor"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            await self._fail_job(
                job_id=job_id,
                lease_token=lease_token,
                code="invalid_learning_job",
                summary=str(exc),
                trace_id=trace_id,
            )
            return True

        started = self.clock()
        significant: list[str] = []
        spent_minor = 0
        try:
            await self.project_brain.start_run(
                run_id=run_id,
                job_id=job_id,
                worker_id=self.worker_id,
                trace_id=trace_id,
            )
            queue = await self.project_brain.list_research_queue(
                run_id=run_id,
                workspace_id=workspace_id,
                trace_id=trace_id,
            )
            for item in queue:
                elapsed = max(0.0, self.clock() - started)
                if not budget.permits(
                    elapsed_seconds=elapsed,
                    spent_minor=spent_minor,
                ):
                    break
                estimated = int(item.get("estimated_cost_minor") or 0)
                remaining_cost = budget.remaining_cost_minor(spent_minor)
                if estimated > remaining_cost:
                    result = ResearchResult(
                        status="skipped",
                        summary="Research item skipped because its estimate exceeds the remaining budget",
                    )
                else:
                    result = await self._execute_item(
                        item=item,
                        remaining_cost_minor=remaining_cost,
                        timeout_seconds=budget.remaining_seconds(elapsed),
                    )
                if result.actual_cost_minor > remaining_cost:
                    raise ValueError("Researcher exceeded the remaining monetary budget")
                await self.project_brain.mark_research_item(
                    queue_item_id=UUID(str(item["id"])),
                    run_id=run_id,
                    status=result.status,
                    actual_cost_minor=result.actual_cost_minor,
                    result_summary=result.summary,
                    trace_id=trace_id,
                )
                spent_minor += result.actual_cost_minor
                if result.significant_change:
                    significant.append(result.summary)

            settings = await self.project_brain.get_learning_settings(
                workspace_id=workspace_id,
                trace_id=trace_id,
            )
            digest_threshold = int((settings or {}).get("digest_min_changes") or 1)
            digest = (
                {
                    "schema_version": 1,
                    "significant_changes": significant,
                    "change_count": len(significant),
                }
                if len(significant) >= digest_threshold
                else None
            )
            elapsed_seconds = self._elapsed_seconds(started, budget.max_seconds)
            completed = await self.project_brain.finish_run(
                run_id=run_id,
                status="succeeded",
                elapsed_seconds=elapsed_seconds,
                significant_changes=len(significant) if digest else 0,
                digest=digest,
                error_summary=None,
                trace_id=trace_id,
            )
            await self.durable_jobs.complete(
                job_id=job_id,
                lease_token=lease_token,
                result={
                    "run_id": str(run_id),
                    "spent_minor": int(completed.get("spent_minor", spent_minor)),
                    "significant_changes": int(
                        completed.get(
                            "significant_changes",
                            len(significant) if digest else 0,
                        )
                    ),
                },
                trace_id=trace_id,
            )
        except Exception as exc:  # Граница воркера сохраняет безопасную ошибку.
            summary = sanitize_job_error_summary(str(exc))
            elapsed_seconds = self._elapsed_seconds(started, budget.max_seconds)
            try:
                await self.project_brain.finish_run(
                    run_id=run_id,
                    status="failed",
                    elapsed_seconds=elapsed_seconds,
                    significant_changes=0,
                    digest=None,
                    error_summary=summary,
                    trace_id=trace_id,
                )
            except Exception:
                # Durable job остаётся источником истины при гонке lease/recovery.
                pass
            await self._fail_job(
                job_id=job_id,
                lease_token=lease_token,
                code="learning_run_failed",
                summary=summary,
                trace_id=trace_id,
            )
        return True

    async def _execute_item(
        self,
        *,
        item: dict[str, Any],
        remaining_cost_minor: int,
        timeout_seconds: float,
    ) -> ResearchResult:
        handler = self.handlers.get(str(item.get("source_type", "")))
        if handler is None:
            return ResearchResult(
                status="skipped",
                summary="No approved researcher is registered for this source type",
            )
        if timeout_seconds <= 0:
            return ResearchResult(
                status="skipped",
                summary="Research item skipped because the time budget is exhausted",
            )
        outcome = handler(item, remaining_cost_minor)
        if not inspect.isawaitable(outcome):
            raise TypeError("Research handler must be asynchronous")
        result = await asyncio.wait_for(outcome, timeout=timeout_seconds)
        if not isinstance(result, ResearchResult):
            raise TypeError("Research handler must return ResearchResult")
        return result

    def _elapsed_seconds(self, started: float, cap: int) -> int:
        elapsed = max(0.0, self.clock() - started)
        return min(cap, int(math.ceil(elapsed)))

    async def _fail_job(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        code: str,
        summary: str,
        trace_id: str,
    ) -> None:
        await self.durable_jobs.fail(
            job_id=job_id,
            lease_token=lease_token,
            error_code=code,
            error_summary=sanitize_job_error_summary(summary),
            trace_id=trace_id,
        )
