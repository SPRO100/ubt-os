"""Postgres-backed durable job lease operations for server workers."""
from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem

_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]+")
_CREDENTIAL_URL = re.compile(
    r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@"
)
_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(authorization|cookie|password|secret|token|api[_-]?key)"
    r"\s*[:=]\s*[^\s,;]+"
)
_LONG_SECRET_SHAPE = re.compile(r"\b[A-Za-z0-9_-]{40,}\b")


def sanitize_job_error_summary(value: str) -> str:
    """Bound and redact provider/connection details before persistence."""
    normalized = _CONTROL_CHARACTERS.sub(" ", value).strip()
    normalized = _CREDENTIAL_URL.sub(r"\1[redacted]@", normalized)
    normalized = _SECRET_ASSIGNMENT.sub(r"\1=[redacted]", normalized)
    normalized = _LONG_SECRET_SHAPE.sub("[redacted]", normalized)
    normalized = " ".join(normalized.split())
    return (normalized or "Worker operation failed")[:2000]


class DurableJobStore:
    """Thin typed boundary over transactional database job RPCs."""

    def __init__(self, data_client: Any) -> None:
        self._data_client = data_client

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
                "durable_job_invalid_response",
                "Durable job service returned an invalid response",
            )
        return rows[0] if rows else None

    async def claim(
        self,
        *,
        worker_id: str,
        lease_seconds: int = 60,
        job_type: str | None = None,
        trace_id: str,
    ) -> dict[str, Any] | None:
        return await self._optional_one(
            "claim_job_v2",
            {
                "p_worker_id": worker_id,
                "p_lease_seconds": lease_seconds,
                "p_job_type": job_type,
            },
            trace_id=trace_id,
        )

    async def heartbeat(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        extend_seconds: int = 60,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._optional_one(
            "heartbeat_job_v2",
            {
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_extend_seconds": extend_seconds,
            },
            trace_id=trace_id,
        )
        if row is None:
            raise ApiProblem(409, "job_lease_lost", "Durable job lease was lost")
        return row

    async def complete(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        result: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._optional_one(
            "complete_job_v2",
            {
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_result": result,
            },
            trace_id=trace_id,
        )
        if row is None:
            raise ApiProblem(409, "job_lease_lost", "Durable job lease was lost")
        return row

    async def fail(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        error_code: str,
        error_summary: str,
        trace_id: str,
    ) -> dict[str, Any]:
        safe_summary = sanitize_job_error_summary(error_summary)
        row = await self._optional_one(
            "fail_job_v2",
            {
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_error_code": error_code,
                "p_error_summary": safe_summary,
            },
            trace_id=trace_id,
        )
        if row is None:
            raise ApiProblem(409, "job_lease_lost", "Durable job lease was lost")
        return row

    async def reap_expired(
        self,
        *,
        limit: int = 100,
        trace_id: str,
    ) -> int:
        rows = await self._data_client.call_rpc(
            "reap_expired_jobs_v2",
            {"p_limit": limit},
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(
                502,
                "durable_job_invalid_response",
                "Durable job service returned an invalid response",
            )
        value = next(iter(rows[0].values()), None)
        if not isinstance(value, int) or value < 0:
            raise ApiProblem(
                502,
                "durable_job_invalid_response",
                "Durable job service returned an invalid response",
            )
        return value
