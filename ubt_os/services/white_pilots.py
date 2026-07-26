"""Database boundary for evidence-backed Phase 9 white pilots."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem


class WhitePilotStore:
    """Keeps pilot configuration and gate evidence tenant-scoped."""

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
                "white_pilot_invalid_response",
                "White pilot service returned an invalid response",
            )
        return rows[0]

    async def configure_profile(
        self,
        *,
        profile_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        expected_version: int | None,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "configure_white_pilot_v9",
            {
                "p_profile_id": str(profile_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def get_profile(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID,
        trace_id: str,
    ) -> dict[str, Any]:
        rows = await self._data_client.rows(
            "white_pilot_profiles",
            [
                (
                    "select",
                    "id,workspace_id,project_id,pilot_type,market_id,"
                    "campaign_id,conversion_definition_id,tracking_link_id,"
                    "primary_event_type,allowed_adapters,optional_statuses,"
                    "default_currency,quality_feedback_enabled,"
                    "deal_status_enabled,status,version,"
                    "created_by_auth_user_id,created_at,updated_at",
                ),
                ("workspace_id", f"eq.{workspace_id}"),
                ("project_id", f"eq.{project_id}"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(
                404,
                "white_pilot_not_found",
                "White pilot profile was not found",
            )
        return rows[0]

    async def ingest_lead(
        self,
        *,
        lead_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        actor_type: str,
        actor_id: str,
        idempotency_key: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "ingest_white_pilot_lead_v9",
            {
                "p_lead_id": str(lead_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_actor_type": actor_type,
                "p_actor_id": actor_id,
                "p_idempotency_key": idempotency_key,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def record_backup_rehearsal(
        self,
        *,
        rehearsal_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        idempotency_key: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "record_backup_restore_rehearsal_v9",
            {
                "p_rehearsal_id": str(rehearsal_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_idempotency_key": idempotency_key,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def evaluate_canary(
        self,
        *,
        run_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        idempotency_key: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "evaluate_white_pilot_v9",
            {
                "p_run_id": str(run_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_idempotency_key": idempotency_key,
            },
            trace_id=trace_id,
        )

    async def program_gate(
        self,
        *,
        workspace_id: UUID,
        auth_user_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "get_white_pilot_program_gate_v9",
            {
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
            },
            trace_id=trace_id,
        )
        gate = row.get("gate")
        if not isinstance(gate, dict):
            raise ApiProblem(
                502,
                "white_pilot_invalid_response",
                "White pilot service returned an invalid response",
            )
        return gate
