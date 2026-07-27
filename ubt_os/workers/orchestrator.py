"""Versioned worker for approved Phase 3 orchestrator actions."""
from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from ubt_os.services.job_errors import (
    sanitize_job_error_summary,
    validate_job_result,
)


@dataclass(frozen=True, slots=True)
class ActionExecutionContext:
    action_id: UUID
    job_id: UUID
    workspace_id: UUID
    project_id: UUID | None
    policy_version_id: UUID | None
    actor_id: UUID | None
    action_domain: str
    action_type: str
    attempt_no: int
    payload: dict[str, Any]
    trace_id: str


ActionHandler = Callable[
    [ActionExecutionContext],
    Awaitable[dict[str, Any]],
]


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
        workspace_id = UUID(str(job["workspace_id"]))
        raw_project_id = job.get("project_id")
        project_id = UUID(str(raw_project_id)) if raw_project_id else None
        raw_policy_version_id = payload.get("policy_version_id")
        policy_version_id = (
            UUID(str(raw_policy_version_id)) if raw_policy_version_id else None
        )
        raw_actor_id = payload.get("created_by_auth_user_id")
        actor_id = UUID(str(raw_actor_id)) if raw_actor_id else None
        attempt_no = int(job.get("attempts_count") or 1)
        handler_payload = payload.get("payload")
        if not isinstance(handler_payload, dict):
            handler_payload = {}
        context = ActionExecutionContext(
            action_id=action_id,
            job_id=job_id,
            workspace_id=workspace_id,
            project_id=project_id,
            policy_version_id=policy_version_id,
            actor_id=actor_id,
            action_domain=str(payload.get("action_domain", "")),
            action_type=action_type,
            attempt_no=attempt_no,
            payload=handler_payload,
            trace_id=trace_id,
        )
        execution_id = uuid4()

        await self.control_store.start_execution(
            action_id=action_id,
            execution_id=execution_id,
            job_id=job_id,
            attempt_no=attempt_no,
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
            result = handler(context)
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
