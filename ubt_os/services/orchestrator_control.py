"""Database boundary for policy-aware Phase 3 orchestration."""
from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from ubt_os.api.errors import ApiProblem


class OrchestratorControlStore:
    def __init__(self, data_client: Any) -> None:
        self._data_client = data_client

    async def _one(
        self,
        function_name: str,
        arguments: dict[str, Any],
        *,
        trace_id: str,
    ) -> dict[str, Any]:
        rows = await self._data_client.call_rpc(
            function_name,
            arguments,
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(
                502,
                "orchestrator_invalid_response",
                "Orchestrator control plane returned an invalid response",
            )
        return rows[0]

    async def create_thread(
        self,
        *,
        thread_id: UUID,
        workspace_id: UUID,
        project_id: UUID | None,
        kind: str,
        title: str,
        auth_user_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_conversation_thread_v3",
            {
                "p_thread_id": str(thread_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id) if project_id else None,
                "p_kind": kind,
                "p_title": title,
                "p_auth_user_id": auth_user_id,
            },
            trace_id=trace_id,
        )

    async def append_message(
        self,
        *,
        message_id: UUID,
        thread_id: UUID,
        workspace_id: UUID,
        role: str,
        content: str,
        auth_user_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "append_conversation_message_v3",
            {
                "p_message_id": str(message_id),
                "p_thread_id": str(thread_id),
                "p_workspace_id": str(workspace_id),
                "p_role": role,
                "p_content": content,
                "p_auth_user_id": auth_user_id,
            },
            trace_id=trace_id,
        )

    async def propose_action(
        self,
        *,
        action_id: UUID,
        job_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        thread_id: UUID | None,
        action_domain: str,
        action_type: str,
        intent: str,
        payload: dict[str, Any],
        estimated_cost_minor: int,
        currency: str | None,
        risk_score: int,
        auth_user_id: str,
        idempotency_key: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "propose_action_v3",
            {
                "p_action_id": str(action_id),
                "p_job_id": str(job_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_thread_id": str(thread_id) if thread_id else None,
                "p_action_domain": action_domain,
                "p_action_type": action_type,
                "p_intent": intent,
                "p_payload": payload,
                "p_estimated_cost_minor": estimated_cost_minor,
                "p_currency": currency,
                "p_risk_score": risk_score,
                "p_auth_user_id": auth_user_id,
                "p_idempotency_key": idempotency_key,
            },
            trace_id=trace_id,
        )

    async def decide_action(
        self,
        *,
        action_id: UUID,
        job_id: UUID,
        approval_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        decision: Literal["approved", "rejected"],
        reason: str,
        expected_status: str,
        idempotency_key: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "decide_action_v3",
            {
                "p_action_id": str(action_id),
                "p_job_id": str(job_id),
                "p_approval_id": str(approval_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_decision": decision,
                "p_reason": reason,
                "p_expected_status": expected_status,
                "p_idempotency_key": idempotency_key,
            },
            trace_id=trace_id,
        )

    async def set_pause(
        self,
        *,
        workspace_id: UUID,
        auth_user_id: str,
        paused: bool,
        reason: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "set_orchestrator_pause_v3",
            {
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_paused": paused,
                "p_reason": reason,
            },
            trace_id=trace_id,
        )

    async def get_pause(
        self,
        *,
        workspace_id: UUID,
        trace_id: str,
    ) -> dict[str, Any]:
        rows = await self._data_client.rows(
            "orchestrator_control_state",
            [
                (
                    "select",
                    "workspace_id,paused,reason,version,"
                    "changed_by_auth_user_id,changed_at",
                ),
                ("workspace_id", f"eq.{workspace_id}"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        if rows:
            return rows[0]
        return {
            "workspace_id": str(workspace_id),
            "paused": False,
            "reason": None,
            "version": 0,
            "changed_by_auth_user_id": None,
            "changed_at": "1970-01-01T00:00:00+00:00",
        }

    async def start_execution(
        self,
        *,
        action_id: UUID,
        execution_id: UUID,
        job_id: UUID,
        worker_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "start_action_execution_v3",
            {
                "p_action_id": str(action_id),
                "p_execution_id": str(execution_id),
                "p_job_id": str(job_id),
                "p_worker_id": worker_id,
            },
            trace_id=trace_id,
        )

    async def finish_execution(
        self,
        *,
        action_id: UUID,
        execution_id: UUID,
        status: Literal[
            "succeeded",
            "partially_succeeded",
            "failed",
            "retrying",
        ],
        result: dict[str, Any],
        error_summary: str | None,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "finish_action_execution_v3",
            {
                "p_action_id": str(action_id),
                "p_execution_id": str(execution_id),
                "p_status": status,
                "p_result": result,
                "p_error_summary": error_summary,
            },
            trace_id=trace_id,
        )
