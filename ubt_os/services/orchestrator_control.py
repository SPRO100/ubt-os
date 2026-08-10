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

    async def get_thread(
        self,
        *,
        thread_id: UUID,
        workspace_id: UUID,
        trace_id: str,
    ) -> dict[str, Any]:
        rows = await self._data_client.rows(
            "conversation_threads",
            [
                (
                    "select",
                    "id,workspace_id,project_id,kind,title,status,"
                    "created_by_auth_user_id,created_at,updated_at",
                ),
                ("workspace_id", f"eq.{workspace_id}"),
                ("id", f"eq.{thread_id}"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(404, "thread_not_found", "Conversation thread was not found")
        return rows[0]

    async def get_conversation_context(
        self,
        *,
        thread_id: UUID,
        workspace_id: UUID,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "get_conversation_context_c1",
            {
                "p_workspace_id": str(workspace_id),
                "p_thread_id": str(thread_id),
            },
            trace_id=trace_id,
        )

    async def get_action(
        self,
        *,
        action_id: UUID,
        workspace_id: UUID,
        project_id: UUID | None = None,
        trace_id: str,
    ) -> dict[str, Any]:
        query: list[tuple[str, str]] = [
            (
                "select",
                "id,workspace_id,project_id,thread_id,policy_version_id,"
                "action_domain,action_type,intent,rationale,expected_effect,"
                "payload,estimated_cost_minor,estimated_cost_scale,currency,risk_score,"
                "autonomy_level,status,policy_decision,evidence,"
                "rollback_plan,latest_result,latest_error_summary,"
                "created_by_auth_user_id,created_at,updated_at",
            ),
            ("workspace_id", f"eq.{workspace_id}"),
            ("id", f"eq.{action_id}"),
        ]
        if project_id is not None:
            query.append(("project_id", f"eq.{project_id}"))
        query.append(("limit", "1"))
        rows = await self._data_client.rows(
            "action_proposals",
            query,
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(404, "action_not_found", "Action was not found")
        return rows[0]

    async def list_threads(
        self,
        *,
        workspace_id: UUID,
        kind: str | None,
        project_id: UUID | None,
        limit: int,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        query: list[tuple[str, str | int]] = [
            (
                "select",
                "id,workspace_id,project_id,kind,title,status,"
                "created_by_auth_user_id,created_at,updated_at",
            ),
            ("workspace_id", f"eq.{workspace_id}"),
            ("status", "eq.active"),
            ("order", "updated_at.desc,id.desc"),
            ("limit", limit),
        ]
        if kind is not None:
            query.append(("kind", f"eq.{kind}"))
        if project_id is not None:
            query.append(("project_id", f"eq.{project_id}"))
        return await self._data_client.rows(
            "conversation_threads",
            query,
            trace_id=trace_id,
        )

    async def list_messages(
        self,
        *,
        thread_id: UUID,
        workspace_id: UUID,
        limit: int,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        return await self._data_client.rows(
            "conversation_messages",
            [
                (
                    "select",
                    "id,workspace_id,thread_id,role,content,metadata,"
                    "authored_by_auth_user_id,created_at",
                ),
                ("workspace_id", f"eq.{workspace_id}"),
                ("thread_id", f"eq.{thread_id}"),
                ("order", "created_at.asc,id.asc"),
                ("limit", limit),
            ],
            trace_id=trace_id,
        )

    async def list_actions(
        self,
        *,
        thread_id: UUID,
        workspace_id: UUID,
        limit: int,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        return await self._data_client.call_rpc(
            "list_thread_actions_c1",
            {
                "p_workspace_id": str(workspace_id),
                "p_thread_id": str(thread_id),
                "p_limit": limit,
            },
            trace_id=trace_id,
        )

    async def record_turn(
        self,
        *,
        user_message_id: UUID,
        assistant_message_id: UUID,
        thread_id: UUID,
        workspace_id: UUID,
        user_content: str,
        assistant_content: str,
        assistant_metadata: dict[str, Any],
        auth_user_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "record_conversation_turn_c1",
            {
                "p_user_message_id": str(user_message_id),
                "p_assistant_message_id": str(assistant_message_id),
                "p_thread_id": str(thread_id),
                "p_workspace_id": str(workspace_id),
                "p_user_content": user_content,
                "p_assistant_content": assistant_content,
                "p_assistant_metadata": assistant_metadata,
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
        project_id: UUID | None,
        thread_id: UUID | None,
        action_domain: str,
        action_type: str,
        intent: str,
        rationale: str,
        expected_effect: str,
        payload: dict[str, Any],
        estimated_cost_minor: int,
        estimated_cost_scale: int,
        currency: str | None,
        risk_score: int,
        evidence: dict[str, Any],
        rollback_plan: str,
        auth_user_id: str,
        idempotency_key: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "propose_action_c1_with_scale",
            {
                "p_action_id": str(action_id),
                "p_job_id": str(job_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id) if project_id else None,
                "p_thread_id": str(thread_id) if thread_id else None,
                "p_action_domain": action_domain,
                "p_action_type": action_type,
                "p_intent": intent,
                "p_rationale": rationale,
                "p_expected_effect": expected_effect,
                "p_payload": payload,
                "p_estimated_cost_minor": estimated_cost_minor,
                "p_estimated_cost_scale": estimated_cost_scale,
                "p_currency": currency,
                "p_risk_score": risk_score,
                "p_evidence": evidence,
                "p_rollback_plan": rollback_plan,
                "p_auth_user_id": auth_user_id,
                "p_idempotency_key": idempotency_key,
            },
            trace_id=trace_id,
        )

    async def create_project_from_action(
        self,
        *,
        action_id: UUID,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_project_from_action_c1",
            {"p_action_id": str(action_id)},
            trace_id=trace_id,
        )

    async def activate_policy_from_action(
        self,
        *,
        action_id: UUID,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "activate_policy_from_action_c1",
            {"p_action_id": str(action_id)},
            trace_id=trace_id,
        )

    async def set_project_status_from_action(
        self,
        *,
        action_id: UUID,
        target_status: Literal["active", "paused"],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "set_project_status_from_action_c1",
            {
                "p_action_id": str(action_id),
                "p_target_status": target_status,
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
            "decide_action_c1",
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

    async def decide_project_scoped_action(
        self,
        *,
        decision_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        action_id: UUID,
        auth_user_id: str,
        decision: Literal["approved", "revised", "rejected"],
        reason: str,
        expected_status: Literal["needs_approval"],
        trace_id: str,
    ) -> dict[str, Any]:
        rows = await self._data_client.call_rpc(
            "decide_project_scoped_action_v1",
            {
                "p_decision_id": str(decision_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_action_id": str(action_id),
                "p_auth_user_id": auth_user_id,
                "p_decision": decision,
                "p_reason": reason,
                "p_expected_status": expected_status,
            },
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(
                502,
                "orchestrator_invalid_response",
                "Orchestrator decision contract returned an invalid response",
            )
        result = dict(rows[0])
        error_code = result.pop("error_code", None)
        error_message = result.pop("error_message", None)
        if error_code:
            status_by_code = {
                "action_not_found": 404,
                "workspace_role_forbidden": 403,
                "orchestrator_owner_approval_required": 403,
                "orchestrator_final_decision_denied": 403,
                "action_status_changed": 409,
                "decision_idempotency_conflict": 409,
            }
            raise ApiProblem(
                status_by_code.get(str(error_code), 422),
                str(error_code),
                str(error_message or "Project action decision was rejected"),
            )
        return result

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
            "set_orchestrator_pause_c1",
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
        attempt_no: int,
        worker_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "start_action_execution_c1",
            {
                "p_action_id": str(action_id),
                "p_execution_id": str(execution_id),
                "p_job_id": str(job_id),
                "p_worker_id": worker_id,
                "p_attempt_no": attempt_no,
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
