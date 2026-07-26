"""Versioned worker for approved Phase 3 orchestrator actions."""
from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable, Mapping
from typing import Any
from uuid import UUID, uuid4

from ubt_os.services.job_errors import (
    sanitize_job_error_summary,
    validate_job_result,
)

ActionHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class OrchestratorWorker:
    """Executes only explicitly registered action types from approved jobs."""

    def __init__(
        self,
        *,
        worker_id: str,
        durable_jobs: Any,
        control_store: Any,
        handlers: Mapping[str, ActionHandler],
        lease_seconds: int = 60,
    ) -> None:
        if not worker_id.strip():
            raise ValueError("worker_id must not be blank")
        self.worker_id = worker_id
        self.durable_jobs = durable_jobs
        self.control_store = control_store
        self.handlers = dict(handlers)
        self.lease_seconds = lease_seconds

    async def run_once(self, *, trace_id: str) -> bool:
        job = await self.durable_jobs.claim_orchestrator_action(
            worker_id=self.worker_id,
            lease_seconds=self.lease_seconds,
            trace_id=trace_id,
        )
        if job is None:
            return False

        job_id = UUID(str(job["id"]))
        lease_token = UUID(str(job["lease_token"]))
        raw_payload = job.get("payload")
        payload = raw_payload if isinstance(raw_payload, dict) else {}
        action_id = UUID(str(payload["action_id"]))
        action_type = str(payload.get("action_type", ""))
        handler_payload = payload.get("payload")
        if not isinstance(handler_payload, dict):
            handler_payload = {}
        execution_id = uuid4()

        await self.control_store.start_execution(
            action_id=action_id,
            execution_id=execution_id,
            job_id=job_id,
            worker_id=self.worker_id,
            trace_id=trace_id,
        )

        handler = self.handlers.get(action_type)
        if handler is None:
            await self._fail(
                action_id=action_id,
                execution_id=execution_id,
                job_id=job_id,
                lease_token=lease_token,
                code="handler_not_registered",
                summary=f"No registered handler for action type {action_type}",
                trace_id=trace_id,
            )
            return True

        try:
            result = handler(handler_payload)
            if not inspect.isawaitable(result):
                raise TypeError("Action handler must be asynchronous")
            outcome = await result
            if not isinstance(outcome, dict):
                raise TypeError("Action handler result must be an object")
            outcome = validate_job_result(outcome)
        except Exception as exc:  # worker boundary must persist sanitized failure
            await self._fail(
                action_id=action_id,
                execution_id=execution_id,
                job_id=job_id,
                lease_token=lease_token,
                code="handler_failed",
                summary=str(exc),
                trace_id=trace_id,
            )
            return True

        await self.control_store.finish_execution(
            action_id=action_id,
            execution_id=execution_id,
            status="succeeded",
            result=outcome,
            error_summary=None,
            trace_id=trace_id,
        )
        await self.durable_jobs.complete(
            job_id=job_id,
            lease_token=lease_token,
            result=outcome,
            trace_id=trace_id,
        )
        return True

    async def _fail(
        self,
        *,
        action_id: UUID,
        execution_id: UUID,
        job_id: UUID,
        lease_token: UUID,
        code: str,
        summary: str,
        trace_id: str,
    ) -> None:
        safe_summary = sanitize_job_error_summary(summary)
        failed_job = await self.durable_jobs.fail(
            job_id=job_id,
            lease_token=lease_token,
            error_code=code,
            error_summary=safe_summary,
            trace_id=trace_id,
        )
        terminal = failed_job.get("status") in {"dead_letter", "failed"}
        await self.control_store.finish_execution(
            action_id=action_id,
            execution_id=execution_id,
            status="failed" if terminal else "retrying",
            result={},
            error_summary=safe_summary,
            trace_id=trace_id,
        )
