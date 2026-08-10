"""Database boundary for Telegram V2, reporting and Dashboard V3."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem
from ubt_os.api.orchestrator_contracts import C1_ACTION_TYPES
from ubt_os.core.alerts_core import AlertCore, AlertKind, AlertSeverity
from ubt_os.core.today_read_model import (
    TodayAlertObservation,
    TodayReadModel,
    build_today_read_model,
)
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
            "create_telegram_confirmation_c1",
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
            "confirm_telegram_action_c1",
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

    @staticmethod
    def _today_timestamp(value: Any) -> datetime | None:
        if isinstance(value, datetime):
            return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)

    @staticmethod
    def _today_alert_observation(
        row: dict[str, Any],
        *,
        workspace_id: UUID,
        project_id: UUID,
    ) -> TodayAlertObservation | None:
        """Adapt a persisted alert only after passing it through AlertCore."""
        if (
            str(row.get("workspace_id") or "") != str(workspace_id)
            or str(row.get("project_id") or "") != str(project_id)
        ):
            return None
        alert_id = Phase8Store._today_uuid(row.get("id"))
        if alert_id is None:
            return None
        try:
            kind = AlertKind(str(row.get("reason_code") or ""))
            severity = AlertSeverity(str(row.get("severity") or ""))
            alert = AlertCore().build(
                kind=kind,
                severity=severity,
                workspace_id=str(workspace_id),
                project_id=str(project_id),
                reason=str(row.get("message") or ""),
                detail=str(row.get("cause") or ""),
            )
        except (TypeError, ValueError):
            return None
        occurred_at = Phase8Store._today_timestamp(row.get("created_at"))
        status = str(row.get("status") or "")
        if not alert_id or status not in {"open", "acknowledged"} or occurred_at is None:
            return None
        return TodayAlertObservation(
            alert_id=alert_id,
            alert=alert,
            status=status,
            occurred_at=occurred_at,
        )

    @staticmethod
    def _today_uuid(value: Any) -> str | None:
        try:
            return str(UUID(str(value)))
        except (TypeError, ValueError):
            return None

    async def project_today(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        trace_id: str,
    ) -> TodayReadModel:
        """Read one project without turning missing data into a green state."""
        if not auth_user_id.strip():
            raise ApiProblem(401, "dashboard_session_required", "Dashboard session is required")
        project_rows = await self._data_client.rows(
            "projects",
            [
                ("select", "id,workspace_id"),
                ("id", f"eq.{project_id}"),
                ("workspace_id", f"eq.{workspace_id}"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        if (
            len(project_rows) != 1
            or str(project_rows[0].get("id") or "") != str(project_id)
            or str(project_rows[0].get("workspace_id") or "") != str(workspace_id)
        ):
            raise ApiProblem(
                404,
                "project_scope_not_found",
                "Project is not available in this workspace",
            )

        try:
            action_rows = await self._data_client.rows(
                "action_proposals",
                [
                    (
                        "select",
                        "id,workspace_id,project_id,action_type,intent,status,"
                        "risk_score,policy_decision,created_at",
                    ),
                    ("workspace_id", f"eq.{workspace_id}"),
                    ("project_id", f"eq.{project_id}"),
                    ("status", "in.(needs_approval,approved,queued,running)"),
                    ("order", "created_at.desc,id.desc"),
                    ("limit", "50"),
                ],
                trace_id=trace_id,
            )
            recommendation_source_available = True
        except ApiProblem:
            action_rows = []
            recommendation_source_available = False
        try:
            alert_rows = await self._data_client.rows(
                "alerts",
                [
                    (
                        "select",
                        "id,workspace_id,project_id,severity,reason_code,message,cause,status,created_at",
                    ),
                    ("workspace_id", f"eq.{workspace_id}"),
                    ("project_id", f"eq.{project_id}"),
                    ("status", "in.(open,acknowledged)"),
                    ("order", "created_at.desc,id.desc"),
                    ("limit", "50"),
                ],
                trace_id=trace_id,
            )
            alerts_source_available = True
        except ApiProblem:
            alert_rows = []
            alerts_source_available = False
        try:
            audit_rows = await self._data_client.rows(
                "audit_events",
                [
                    (
                        "select",
                        "id,workspace_id,project_id,event_type,actor_type,actor_id,"
                        "explanation,created_at",
                    ),
                    ("workspace_id", f"eq.{workspace_id}"),
                    ("project_id", f"eq.{project_id}"),
                    ("order", "created_at.desc,id.desc"),
                    ("limit", "50"),
                ],
                trace_id=trace_id,
            )
            decision_audit_source_available = True
        except ApiProblem:
            audit_rows = []
            decision_audit_source_available = False
        observations = tuple(
            observation
            for row in alert_rows
            if (observation := self._today_alert_observation(
                row,
                workspace_id=workspace_id,
                project_id=project_id,
            ))
            is not None
        )
        # ``audit_events.created_at`` is the durable event occurrence time;
        # the API contract calls it ``occurred_at`` and never substitutes the
        # current clock or an action's updated_at.
        normalized_audit = [
            {**row, "occurred_at": row.get("created_at")}
            for row in audit_rows
        ]
        audit_source_has_valid_rows = any(
            self._today_uuid(row.get("id")) is not None
            and str(row.get("workspace_id") or "") == str(workspace_id)
            and str(row.get("project_id") or "") == str(project_id)
            and all(str(row.get(field) or "").strip() for field in (
                    "event_type",
                    "actor_type",
                    "actor_id",
                    "explanation",
                ))
            and self._today_timestamp(row.get("created_at")) is not None
            for row in audit_rows
        )
        return build_today_read_model(
            workspace_id=str(workspace_id),
            project_id=str(project_id),
            action_rows=(
                {
                    **row,
                    "id": self._today_uuid(row.get("id")) or "",
                    "created_at": self._today_timestamp(row.get("created_at")),
                }
                for row in action_rows
            ),
            alert_observations=observations,
            audit_rows=(
                {
                    **row,
                    "id": self._today_uuid(row.get("id")) or "",
                    "occurred_at": self._today_timestamp(row.get("occurred_at")),
                }
                for row in normalized_audit
            ),
            # project.propose/project.create are intentionally workspace-scoped
            # in migration 26 and therefore cannot leak into a project view.
            allowed_action_types=C1_ACTION_TYPES - {"project.propose", "project.create"},
            recommendation_source_available=recommendation_source_available,
            alerts_source_available=alerts_source_available and (not alert_rows or len(observations) == len(alert_rows)),
            decision_audit_source_available=(
                decision_audit_source_available
                and (not audit_rows or audit_source_has_valid_rows)
            ),
        )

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
