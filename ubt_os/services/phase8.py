"""Database boundary for Telegram V2, reporting and Dashboard V3."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem
from ubt_os.services.job_errors import sanitize_job_error_summary


class Phase8Store:
    """Keeps Phase 8 state server-side and tenant-scoped."""

    def __init__(
        self,
        data_client: Any,
        *,
        white_pilots_v9: bool = False,
    ) -> None:
        self._data_client = data_client
        self._white_pilots_v9 = white_pilots_v9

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
                "phase8_invalid_response",
                "Phase 8 service returned an invalid response",
            )
        return rows[0]

    async def _optional_one(
        self,
        function_name: str,
        arguments: dict[str, Any],
        *,
        trace_id: str,
    ) -> dict[str, Any] | None:
        rows = await self._data_client.call_rpc(
            function_name,
            arguments,
            trace_id=trace_id,
        )
        if len(rows) > 1:
            raise ApiProblem(
                502,
                "phase8_invalid_response",
                "Phase 8 service returned an invalid response",
            )
        return rows[0] if rows else None

    @staticmethod
    def _object(row: dict[str, Any], key: str) -> dict[str, Any]:
        value = row.get(key)
        if not isinstance(value, dict):
            raise ApiProblem(
                502,
                "phase8_invalid_response",
                "Phase 8 service returned an invalid response",
            )
        return value

    @staticmethod
    def _cursor_filter(
        cursor_created_at: datetime | None,
        cursor_id: UUID | None,
    ) -> tuple[str, str] | None:
        if cursor_created_at is None or cursor_id is None:
            return None
        timestamp = cursor_created_at.isoformat()
        return (
            "or",
            (
                f"(created_at.lt.{timestamp},"
                f"and(created_at.eq.{timestamp},id.lt.{cursor_id}))"
            ),
        )

    async def telegram_context(
        self,
        *,
        telegram_user_id: int,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "get_telegram_context_v8",
            {"p_telegram_user_id": telegram_user_id},
            trace_id=trace_id,
        )
        return self._object(row, "context")

    async def telegram_projects(
        self,
        *,
        telegram_user_id: int,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        rows = await self._data_client.call_rpc(
            "list_telegram_projects_v8",
            {"p_telegram_user_id": telegram_user_id},
            trace_id=trace_id,
        )
        return [self._object(row, "project") for row in rows]

    async def switch_telegram_context(
        self,
        *,
        interaction_id: UUID,
        thread_id: UUID,
        telegram_user_id: int,
        telegram_chat_id: int,
        telegram_message_id: int,
        update_id: int,
        workspace_id: UUID,
        project_id: UUID | None,
        content_hash: str,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "switch_telegram_context_v8",
            {
                "p_interaction_id": str(interaction_id),
                "p_thread_id": str(thread_id),
                "p_telegram_user_id": telegram_user_id,
                "p_telegram_chat_id": telegram_chat_id,
                "p_telegram_message_id": telegram_message_id,
                "p_update_id": update_id,
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id) if project_id else None,
                "p_content_hash": content_hash,
            },
            trace_id=trace_id,
        )
        return self._object(row, "context")

    async def record_telegram_interaction(
        self,
        *,
        interaction_id: UUID,
        telegram_user_id: int,
        telegram_chat_id: int,
        telegram_message_id: int,
        update_id: int,
        command: str | None,
        content_hash: str,
        outcome: str,
        target: str | None,
        reason: str | None,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "record_telegram_interaction_v8",
            {
                "p_interaction_id": str(interaction_id),
                "p_telegram_user_id": telegram_user_id,
                "p_telegram_chat_id": telegram_chat_id,
                "p_telegram_message_id": telegram_message_id,
                "p_update_id": update_id,
                "p_command": command,
                "p_content_hash": content_hash,
                "p_outcome": outcome,
                "p_target": target,
                "p_reason": reason,
            },
            trace_id=trace_id,
        )
        return self._object(row, "interaction")

    async def append_telegram_message(
        self,
        *,
        interaction_id: UUID,
        message_id: UUID,
        telegram_user_id: int,
        telegram_chat_id: int,
        telegram_message_id: int,
        update_id: int,
        content: str,
        content_hash: str,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "append_telegram_message_v8",
            {
                "p_interaction_id": str(interaction_id),
                "p_message_id": str(message_id),
                "p_telegram_user_id": telegram_user_id,
                "p_telegram_chat_id": telegram_chat_id,
                "p_telegram_message_id": telegram_message_id,
                "p_update_id": update_id,
                "p_content": content,
                "p_content_hash": content_hash,
            },
            trace_id=trace_id,
        )
        return self._object(row, "result")

    async def create_telegram_confirmation(
        self,
        *,
        confirmation_id: UUID,
        interaction_id: UUID,
        telegram_user_id: int,
        telegram_chat_id: int,
        telegram_message_id: int,
        update_id: int,
        action_id: UUID,
        token_hash: str,
        target_summary: str,
        content_hash: str,
        ttl_seconds: int,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "create_telegram_confirmation_v8",
            {
                "p_confirmation_id": str(confirmation_id),
                "p_interaction_id": str(interaction_id),
                "p_telegram_user_id": telegram_user_id,
                "p_telegram_chat_id": telegram_chat_id,
                "p_telegram_message_id": telegram_message_id,
                "p_update_id": update_id,
                "p_action_id": str(action_id),
                "p_token_hash": token_hash,
                "p_target_summary": target_summary,
                "p_content_hash": content_hash,
                "p_ttl_seconds": ttl_seconds,
            },
            trace_id=trace_id,
        )
        return self._object(row, "confirmation")

    async def confirm_telegram_action(
        self,
        *,
        interaction_id: UUID,
        approval_id: UUID,
        job_id: UUID,
        telegram_user_id: int,
        telegram_chat_id: int,
        telegram_message_id: int,
        update_id: int,
        token_hash: str,
        content_hash: str,
        idempotency_key: str,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "confirm_telegram_action_v8",
            {
                "p_interaction_id": str(interaction_id),
                "p_approval_id": str(approval_id),
                "p_job_id": str(job_id),
                "p_telegram_user_id": telegram_user_id,
                "p_telegram_chat_id": telegram_chat_id,
                "p_telegram_message_id": telegram_message_id,
                "p_update_id": update_id,
                "p_token_hash": token_hash,
                "p_content_hash": content_hash,
                "p_idempotency_key": idempotency_key,
            },
            trace_id=trace_id,
        )
        return self._object(row, "result")

    async def today(
        self,
        *,
        workspace_id: UUID,
        auth_user_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "get_today_v8",
            {
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
            },
            trace_id=trace_id,
        )
        return self._object(row, "snapshot")

    async def project_360(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "get_project_360_v8",
            {
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
            },
            trace_id=trace_id,
        )
        return self._object(row, "snapshot")

    async def list_projects(
        self,
        *,
        workspace_id: UUID,
        limit: int,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        return await self._data_client.rows(
            "projects",
            [
                (
                    "select",
                    "id,workspace_id,slug,name,description,status,"
                    "created_at,updated_at",
                ),
                ("workspace_id", f"eq.{workspace_id}"),
                ("status", "neq.archived"),
                ("order", "name.asc,id.asc"),
                ("limit", limit),
            ],
            trace_id=trace_id,
        )

    async def list_alerts(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID | None,
        status: str | None,
        cursor_created_at: datetime | None,
        cursor_id: UUID | None,
        limit: int,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        query: list[tuple[str, str | int]] = [
            (
                "select",
                "id,workspace_id,project_id,severity,category,entity_type,"
                "entity_id,reason_code,message,details,status,dedupe_key,"
                "cause,recommended_action,version,created_at,updated_at,"
                "acknowledged_at,resolved_at",
            ),
            ("workspace_id", f"eq.{workspace_id}"),
            ("order", "created_at.desc,id.desc"),
            ("limit", limit),
        ]
        if project_id is not None:
            query.append(("project_id", f"eq.{project_id}"))
        if status is not None:
            query.append(("status", f"eq.{status}"))
        cursor_filter = self._cursor_filter(cursor_created_at, cursor_id)
        if cursor_filter is not None:
            query.append(cursor_filter)
        return await self._data_client.rows(
            "alerts",
            query,
            trace_id=trace_id,
        )

    async def transition_alert(
        self,
        *,
        alert_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        expected_version: int,
        target_status: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "transition_alert_v8",
            {
                "p_alert_id": str(alert_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
                "p_target_status": target_status,
            },
            trace_id=trace_id,
        )

    async def schedule_report(
        self,
        *,
        report_id: UUID,
        job_id: UUID,
        delivery_id: UUID | None,
        workspace_id: UUID,
        project_id: UUID | None,
        auth_user_id: str,
        report_type: str,
        period_start: datetime,
        period_end: datetime,
        timezone: str,
        requested_channel: str,
        idempotency_key: str,
        delivery: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "schedule_report_v8",
            {
                "p_report_id": str(report_id),
                "p_job_id": str(job_id),
                "p_delivery_id": (
                    str(delivery_id) if delivery_id is not None else None
                ),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id) if project_id else None,
                "p_auth_user_id": auth_user_id,
                "p_report_type": report_type,
                "p_period_start": period_start.isoformat(),
                "p_period_end": period_end.isoformat(),
                "p_timezone": timezone,
                "p_requested_channel": requested_channel,
                "p_idempotency_key": idempotency_key,
                "p_delivery": delivery,
            },
            trace_id=trace_id,
        )

    async def list_reports(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID | None,
        cursor_created_at: datetime | None,
        cursor_id: UUID | None,
        limit: int,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        query: list[tuple[str, str | int]] = [
            (
                "select",
                "id,workspace_id,project_id,report_type,status,"
                "period_start,period_end,timezone,payload,coverage,"
                "missing_events,attribution_unknown,pending_conversions,"
                "sample_size,confidence,requested_channel,version,"
                "error_summary,created_at,updated_at,generated_at",
            ),
            ("workspace_id", f"eq.{workspace_id}"),
            ("order", "created_at.desc,id.desc"),
            ("limit", limit),
        ]
        if project_id is not None:
            query.append(("project_id", f"eq.{project_id}"))
        cursor_filter = self._cursor_filter(cursor_created_at, cursor_id)
        if cursor_filter is not None:
            query.append(cursor_filter)
        return await self._data_client.rows(
            "reports",
            query,
            trace_id=trace_id,
        )

    async def get_report(
        self,
        *,
        report_id: UUID,
        workspace_id: UUID,
        trace_id: str,
    ) -> dict[str, Any]:
        rows = await self._data_client.rows(
            "reports",
            [
                (
                    "select",
                    "id,workspace_id,project_id,report_type,status,"
                    "period_start,period_end,timezone,payload,coverage,"
                    "missing_events,attribution_unknown,pending_conversions,"
                    "sample_size,confidence,requested_channel,version,"
                    "error_summary,created_at,updated_at,generated_at",
                ),
                ("workspace_id", f"eq.{workspace_id}"),
                ("id", f"eq.{report_id}"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(404, "report_not_found", "Report was not found")
        return rows[0]

    async def generate_report(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        worker_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        generated = await self._one(
            "generate_report_v8",
            {
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_worker_id": worker_id,
            },
            trace_id=trace_id,
        )
        if not self._white_pilots_v9:
            return generated
        report_id = generated.get("id")
        if not report_id:
            raise ApiProblem(
                502,
                "phase8_invalid_response",
                "Phase 8 service returned an invalid response",
            )
        return await self._one(
            "enhance_white_pilot_report_v9",
            {"p_report_id": str(report_id)},
            trace_id=f"{trace_id}-white-pilot",
        )

    async def fail_report(
        self,
        *,
        alert_id: UUID,
        job_id: UUID,
        lease_token: UUID,
        error_code: str,
        error_summary: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "fail_report_v8",
            {
                "p_alert_id": str(alert_id),
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_error_code": error_code,
                "p_error_summary": sanitize_job_error_summary(
                    error_summary
                ),
            },
            trace_id=trace_id,
        )

    async def claim_report_delivery(
        self,
        *,
        worker_id: str,
        trace_id: str,
    ) -> dict[str, Any] | None:
        row = await self._optional_one(
            "claim_report_delivery_v8",
            {"p_worker_id": worker_id},
            trace_id=trace_id,
        )
        return None if row is None else self._object(row, "delivery")

    async def complete_report_delivery(
        self,
        *,
        delivery_id: UUID,
        provider_message_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "complete_report_delivery_v8",
            {
                "p_delivery_id": str(delivery_id),
                "p_provider_message_id": provider_message_id,
            },
            trace_id=trace_id,
        )

    async def fail_report_delivery(
        self,
        *,
        delivery_id: UUID,
        error_summary: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "fail_report_delivery_v8",
            {
                "p_delivery_id": str(delivery_id),
                "p_error_summary": sanitize_job_error_summary(
                    error_summary
                )[:1000],
            },
            trace_id=trace_id,
        )
