"""Durable boundary for the provider-neutral media operation registry."""
from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem


class MediaOperationStore:
    """Small typed boundary over migration 33 RPCs and project-scoped reads."""

    def __init__(self, data_client: Any) -> None:
        self._data_client = data_client

    @staticmethod
    def fingerprint(payload: dict[str, Any]) -> str:
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(canonical).hexdigest()

    async def create(
        self,
        *, operation_id: UUID, workspace_id: UUID, project_id: UUID, subproject_id: str,
        operation_type: str, idempotency_key: str, payload: dict[str, Any],
        actor_id: str, trace_id: str,
    ) -> dict[str, Any]:
        rows = await self._data_client.call_rpc(
            "create_media_operation_v1",
            {
                "p_operation_id": str(operation_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_subproject_id": subproject_id,
                "p_operation_type": operation_type,
                "p_idempotency_key": idempotency_key,
                "p_request_fingerprint": self.fingerprint(payload),
                "p_request_payload": payload,
                "p_created_by_type": "dashboard_user",
                "p_created_by_id": actor_id,
            },
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(502, "media_registry_invalid_response", "Media registry returned an invalid response")
        return rows[0]

    async def transition(
        self, *, operation_id: UUID, workspace_id: UUID, project_id: UUID, expected_status: str, next_status: str,
        trace_id: str, result: dict[str, Any] | None = None, error_code: str | None = None,
        error_summary: str | None = None, provider_key: str | None = None,
        provider_job_id: str | None = None,
    ) -> dict[str, Any]:
        rows = await self._data_client.call_rpc(
            "transition_media_operation_v1",
            {
                "p_operation_id": str(operation_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_expected_status": expected_status,
                "p_next_status": next_status,
                "p_result": result,
                "p_error_code": error_code,
                "p_error_summary": error_summary,
                "p_provider_key": provider_key,
                "p_provider_job_id": provider_job_id,
            },
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(502, "media_registry_invalid_response", "Media registry returned an invalid response")
        return rows[0]

    async def list(
        self, *, workspace_id: UUID, project_id: UUID, trace_id: str, limit: int = 100,
    ) -> list[dict[str, Any]]:
        rows = await self._data_client.rows(
            "media_operations",
            [
                ("select", "id,workspace_id,project_id,subproject_id,operation_type,idempotency_key,status,provider_key,provider_job_id,result,error_code,error_summary,attempts_count,created_by_type,created_by_id,created_at,updated_at,completed_at"),
                ("workspace_id", f"eq.{workspace_id}"),
                ("project_id", f"eq.{project_id}"),
                ("archived_at", "is.null"),
                ("order", "created_at.desc,id.desc"),
                ("limit", str(min(max(limit, 1), 100))),
            ],
            trace_id=trace_id,
        )
        if not rows:
            return rows
        operation_ids = ",".join(str(row["id"]) for row in rows)
        attempts = await self._data_client.rows(
            "media_operation_attempts",
            [
                ("select", "id,operation_id,attempt_no,status,started_at,ended_at,error_code,error_summary"),
                ("operation_id", f"in.({operation_ids})"),
                ("workspace_id", f"eq.{workspace_id}"),
                ("project_id", f"eq.{project_id}"),
                ("order", "attempt_no.asc"),
            ],
            trace_id=trace_id,
        )
        attempts_by_operation: dict[str, list[dict[str, Any]]] = {}
        for attempt in attempts:
            attempts_by_operation.setdefault(str(attempt["operation_id"]), []).append(attempt)
        for row in rows:
            row["attempts"] = attempts_by_operation.get(str(row["id"]), [])
        return rows

    async def get(
        self, *, workspace_id: UUID, project_id: UUID, operation_id: UUID, trace_id: str,
    ) -> dict[str, Any] | None:
        rows = await self._data_client.rows(
            "media_operations",
            [
                ("select", "id,workspace_id,project_id,subproject_id,operation_type,idempotency_key,status,provider_key,provider_job_id,result,error_code,error_summary,attempts_count,created_by_type,created_by_id,created_at,updated_at,completed_at"),
                ("id", f"eq.{operation_id}"),
                ("workspace_id", f"eq.{workspace_id}"),
                ("project_id", f"eq.{project_id}"),
                ("archived_at", "is.null"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        if not rows:
            return None
        attempts = await self._data_client.rows(
            "media_operation_attempts",
            [
                ("select", "id,attempt_no,status,started_at,ended_at,error_code,error_summary"),
                ("operation_id", f"eq.{operation_id}"),
                ("workspace_id", f"eq.{workspace_id}"),
                ("project_id", f"eq.{project_id}"),
                ("order", "attempt_no.asc"),
            ],
            trace_id=trace_id,
        )
        row = dict(rows[0])
        row["attempts"] = attempts
        return row

    async def cleanup(self, *, before: str, limit: int = 100, trace_id: str) -> int:
        rows = await self._data_client.call_rpc(
            "cleanup_media_operations_v1",
            {"p_before": before, "p_limit": min(max(limit, 1), 1000)},
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(502, "media_registry_invalid_response", "Media registry returned an invalid response")
        value = next(iter(rows[0].values()), None)
        if not isinstance(value, int) or value < 0:
            raise ApiProblem(502, "media_registry_invalid_response", "Media registry returned an invalid response")
        return value
