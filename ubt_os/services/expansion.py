"""Server-only persistence boundary for Phase 10 expansion."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem


class ExpansionStore:
    """Keep expansion configuration and evidence inside one tenant scope."""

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
                "expansion_invalid_response",
                "Expansion service returned an invalid response",
            )
        return rows[0]

    async def overview(
        self,
        *,
        workspace_id: UUID,
        auth_user_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "get_expansion_overview_v10",
            {
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
            },
            trace_id=trace_id,
        )
        overview = row.get("overview")
        if not isinstance(overview, dict):
            raise ApiProblem(
                502,
                "expansion_invalid_response",
                "Expansion service returned an invalid overview",
            )
        return overview

    async def manage_staff_member(
        self,
        *,
        workspace_id: UUID,
        actor_auth_user_id: str,
        target_auth_user_id: UUID,
        role_key: str,
        status: str,
        expected_updated_at: datetime | None,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "manage_workspace_member_v10",
            {
                "p_workspace_id": str(workspace_id),
                "p_actor_auth_user_id": actor_auth_user_id,
                "p_target_auth_user_id": str(target_auth_user_id),
                "p_role_key": role_key,
                "p_status": status,
                "p_expected_updated_at": (
                    expected_updated_at.isoformat()
                    if expected_updated_at is not None
                    else None
                ),
            },
            trace_id=trace_id,
        )

    async def configure_platform(
        self,
        *,
        workspace_id: UUID,
        auth_user_id: str,
        platform_key: str,
        expected_version: int | None,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "configure_workspace_platform_v10",
            {
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_platform_key": platform_key,
                "p_expected_version": expected_version,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def configure_domain_group(
        self,
        *,
        group_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        expected_version: int | None,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "configure_domain_group_v10",
            {
                "p_group_id": str(group_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def configure_risk_profile(
        self,
        *,
        profile_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        expected_version: int | None,
        confirmation: str | None,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "configure_risk_profile_v10",
            {
                "p_profile_id": str(profile_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
                "p_confirmation": confirmation,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def record_usage(
        self,
        *,
        event_id: UUID,
        workspace_id: UUID,
        project_id: UUID | None,
        actor_type: str,
        actor_id: str,
        idempotency_key: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "record_usage_event_v10",
            {
                "p_event_id": str(event_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": (
                    str(project_id) if project_id is not None else None
                ),
                "p_actor_type": actor_type,
                "p_actor_id": actor_id,
                "p_idempotency_key": idempotency_key,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def assess_saas_hardening(
        self,
        *,
        assessment_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        idempotency_key: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "evaluate_saas_hardening_v10",
            {
                "p_assessment_id": str(assessment_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_idempotency_key": idempotency_key,
            },
            trace_id=trace_id,
        )
