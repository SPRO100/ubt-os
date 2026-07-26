"""Server-side RPC boundary for Phase 7 attribution and economics."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem


class AttributionStore:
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
                "attribution_invalid_response",
                "Attribution service returned an invalid response",
            )
        return rows[0]

    async def create_domain(
        self,
        *,
        domain_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_tracking_domain_v7",
            {
                "p_domain_id": str(domain_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def update_domain(
        self,
        *,
        domain_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        expected_version: int,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "update_tracking_domain_v7",
            {
                "p_domain_id": str(domain_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def create_link(
        self,
        *,
        link_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_tracking_link_v7",
            {
                "p_link_id": str(link_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def update_link(
        self,
        *,
        link_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        expected_version: int,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "update_tracking_link_v7",
            {
                "p_link_id": str(link_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def create_conversion_definition(
        self,
        *,
        definition_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_conversion_definition_v7",
            {
                "p_definition_id": str(definition_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def record_click(
        self,
        *,
        click_id: UUID,
        hostname: str,
        slug: str,
        occurred_at: datetime,
        fingerprint_hash: str,
        attribution_key_hash: str | None,
        dedupe_key: str,
        flags: dict[str, bool],
        source_metadata: dict[str, Any],
        platform_context: dict[str, Any],
        technical_metadata: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "record_tracking_click_v7",
            {
                "p_click_id": str(click_id),
                "p_hostname": hostname,
                "p_slug": slug,
                "p_occurred_at": occurred_at.isoformat(),
                "p_fingerprint_hash": fingerprint_hash,
                "p_attribution_key_hash": attribution_key_hash,
                "p_dedupe_key": dedupe_key,
                "p_flags": flags,
                "p_source_metadata": source_metadata,
                "p_platform_context": platform_context,
                "p_technical_metadata": technical_metadata,
            },
            trace_id=trace_id,
        )

    async def ingest_conversion(
        self,
        *,
        conversion_id: UUID,
        attribution_id: UUID,
        payout_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        actor_type: str,
        actor_id: str,
        idempotency_key: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "ingest_conversion_v7",
            {
                "p_conversion_id": str(conversion_id),
                "p_attribution_id": str(attribution_id),
                "p_payout_id": str(payout_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_actor_type": actor_type,
                "p_actor_id": actor_id,
                "p_idempotency_key": idempotency_key,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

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
            "ingest_lead_v7",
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

    async def create_provider(
        self,
        *,
        provider_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_provider_v7",
            {
                "p_provider_id": str(provider_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def update_provider(
        self,
        *,
        provider_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        expected_version: int,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "update_provider_v7",
            {
                "p_provider_id": str(provider_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def record_benchmark(
        self,
        *,
        benchmark_id: UUID,
        provider_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "record_provider_benchmark_v7",
            {
                "p_benchmark_id": str(benchmark_id),
                "p_provider_id": str(provider_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def record_exchange_rate(
        self,
        *,
        rate_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        idempotency_key: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "record_exchange_rate_v7",
            {
                "p_rate_id": str(rate_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_idempotency_key": idempotency_key,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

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
        return await self._one(
            "record_cost_event_v7",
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

    async def capture_snapshot(
        self,
        *,
        snapshot_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        period_start: datetime,
        period_end: datetime,
        base_currency: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "capture_project_economics_v7",
            {
                "p_snapshot_id": str(snapshot_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_period_start": period_start.isoformat(),
                "p_period_end": period_end.isoformat(),
                "p_base_currency": base_currency,
            },
            trace_id=trace_id,
        )

    async def report(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        period_start: datetime,
        period_end: datetime,
        base_currency: str,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "get_attribution_economics_report_v7",
            {
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_period_start": period_start.isoformat(),
                "p_period_end": period_end.isoformat(),
                "p_base_currency": base_currency,
            },
            trace_id=trace_id,
        )
        report = row.get("report")
        if not isinstance(report, dict):
            raise ApiProblem(
                502,
                "attribution_invalid_response",
                "Attribution service returned an invalid report",
            )
        return report

    async def list_provider_candidates(
        self,
        *,
        workspace_id: UUID,
        category: str,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        return await self._data_client.rows(
            "provider_catalog",
            [
                (
                    "select",
                    "id,provider_key,category,price_per_unit,currency,"
                    "quality_score,latency_ms,success_rate,"
                    "supported_formats,limits,health,maturity,"
                    "approval_threshold_amount",
                ),
                ("workspace_id", f"eq.{workspace_id}"),
                ("category", f"eq.{category}"),
                ("health", "eq.healthy"),
                ("limit", 100),
            ],
            trace_id=trace_id,
        )
