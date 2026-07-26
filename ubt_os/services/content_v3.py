"""Типизированная граница RPC канонического Content 3.0 Phase 5."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem


class ContentV3Store:
    """Изолирует API Content 3.0 от конкретного PostgREST-клиента."""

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
                "content_v3_invalid_response",
                "Content 3.0 returned an invalid response",
            )
        return rows[0]

    async def create_brand_profile(
        self,
        *,
        profile_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_brand_profile_v5",
            {
                "p_profile_id": str(profile_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def create_persona_profile(
        self,
        *,
        profile_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_persona_profile_v5",
            {
                "p_profile_id": str(profile_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def create_claim(
        self,
        *,
        claim_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_claim_v5",
            {
                "p_claim_id": str(claim_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def add_claim_evidence(
        self,
        *,
        evidence_id: UUID,
        claim_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "add_claim_evidence_v5",
            {
                "p_evidence_id": str(evidence_id),
                "p_claim_id": str(claim_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def create_blueprint(
        self,
        *,
        blueprint_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_content_blueprint_v5",
            {
                "p_blueprint_id": str(blueprint_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def create_master(
        self,
        *,
        master_id: UUID,
        blueprint_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_master_creative_v5",
            {
                "p_master_id": str(master_id),
                "p_blueprint_id": str(blueprint_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def append_revision(
        self,
        *,
        revision_id: UUID,
        master_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "append_creative_revision_v5",
            {
                "p_revision_id": str(revision_id),
                "p_master_id": str(master_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def create_platform_variant(
        self,
        *,
        variant_id: UUID,
        revision_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_platform_variant_v5",
            {
                "p_variant_id": str(variant_id),
                "p_revision_id": str(revision_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def create_account_edition(
        self,
        *,
        edition_id: UUID,
        variant_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_account_edition_v5",
            {
                "p_edition_id": str(edition_id),
                "p_variant_id": str(variant_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def create_experiment(
        self,
        *,
        experiment_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_experiment_v5",
            {
                "p_experiment_id": str(experiment_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def add_experiment_variant(
        self,
        *,
        variant_id: UUID,
        experiment_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "add_experiment_variant_v5",
            {
                "p_variant_id": str(variant_id),
                "p_experiment_id": str(experiment_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def record_experiment_result(
        self,
        *,
        result_id: UUID,
        experiment_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "record_experiment_result_v5",
            {
                "p_result_id": str(result_id),
                "p_experiment_id": str(experiment_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def record_cost(
        self,
        *,
        event_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "record_content_cost_v5",
            {
                "p_event_id": str(event_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def lineage(
        self,
        *,
        master_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "get_content_lineage_v5",
            {
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_master_id": str(master_id),
                "p_auth_user_id": auth_user_id,
            },
            trace_id=trace_id,
        )
        lineage = row.get("lineage")
        if not isinstance(lineage, dict):
            raise ApiProblem(
                502,
                "content_v3_invalid_response",
                "Content 3.0 returned an invalid lineage",
            )
        return lineage
