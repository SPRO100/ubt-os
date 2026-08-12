"""RPC boundary for manual payout inputs; other inputs reuse canonical stores."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem


class EconomicsInputStore:
    def __init__(self, data_client: Any) -> None:
        self._data_client = data_client

    async def record_payout(
        self,
        *,
        payout_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        idempotency_key: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        rows = await self._data_client.call_rpc(
            "record_manual_payout_v1",
            {
                "p_payout_id": str(payout_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_idempotency_key": idempotency_key,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(502, "economics_input_invalid_response", "Manual payout returned an invalid response")
        return rows[0]

    async def record_content_cost(
        self,
        *,
        event_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        rows = await self._data_client.call_rpc(
            "record_manual_content_cost_v1",
            {
                "p_event_id": str(event_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(
                502, "economics_input_invalid_response", "Manual content cost returned an invalid response"
            )
        return rows[0]

    async def record_cost(
        self,
        *,
        cost_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        idempotency_key: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        rows = await self._data_client.call_rpc(
            "record_manual_cost_v1",
            {
                "p_cost_id": str(cost_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_idempotency_key": idempotency_key,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(502, "economics_input_invalid_response", "Manual cost returned an invalid response")
        return rows[0]
