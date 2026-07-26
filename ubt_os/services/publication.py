"""RPC-граница Publication Service и Account Fleet Phase 6."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem
from ubt_os.services.job_errors import sanitize_job_error_summary


class PublicationStore:
    """Изолирует API и worker от конкретного PostgREST-клиента."""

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
                "publication_invalid_response",
                "Publication service returned an invalid response",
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
                "publication_invalid_response",
                "Publication service returned an invalid response",
            )
        return rows[0] if rows else None

    async def create_connection(
        self,
        *,
        connection_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_platform_connection_v6",
            {
                "p_connection_id": str(connection_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def update_connection(
        self,
        *,
        connection_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        expected_version: int,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "update_platform_connection_v6",
            {
                "p_connection_id": str(connection_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def create_account(
        self,
        *,
        account_id: UUID,
        connection_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_fleet_account_v6",
            {
                "p_account_id": str(account_id),
                "p_connection_id": str(connection_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def record_health(
        self,
        *,
        event_id: UUID,
        account_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "record_account_health_v6",
            {
                "p_event_id": str(event_id),
                "p_account_id": str(account_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def reserve_slot(
        self,
        *,
        slot_id: UUID,
        account_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "reserve_calendar_slot_v6",
            {
                "p_slot_id": str(slot_id),
                "p_account_id": str(account_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def create_draft(
        self,
        *,
        publication_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        idempotency_key: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "create_publication_draft_v6",
            {
                "p_publication_id": str(publication_id),
                "p_account_id": payload["account_id"],
                "p_account_edition_id": payload["account_edition_id"],
                "p_calendar_slot_id": payload["calendar_slot_id"],
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_idempotency_key": idempotency_key,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def approve(
        self,
        *,
        publication_id: UUID,
        generic_job_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        expected_version: int,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "approve_publication_v6",
            {
                "p_publication_id": str(publication_id),
                "p_generic_job_id": str(generic_job_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
            },
            trace_id=trace_id,
        )

    async def retry(
        self,
        *,
        publication_id: UUID,
        generic_job_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        expected_version: int,
        reason: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "retry_publication_v6",
            {
                "p_publication_id": str(publication_id),
                "p_new_generic_job_id": str(generic_job_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
                "p_reason": reason,
            },
            trace_id=trace_id,
        )

    async def cancel(
        self,
        *,
        publication_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        expected_version: int,
        reason: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "cancel_publication_v6",
            {
                "p_publication_id": str(publication_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
                "p_reason": reason,
            },
            trace_id=trace_id,
        )

    async def get_job(
        self,
        *,
        publication_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "get_publication_job_v6",
            {
                "p_publication_id": str(publication_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
            },
            trace_id=trace_id,
        )
        publication = row.get("publication")
        if not isinstance(publication, dict):
            raise ApiProblem(
                502,
                "publication_invalid_response",
                "Publication service returned an invalid response",
            )
        return publication

    async def claim(
        self,
        *,
        worker_id: str,
        lease_seconds: int,
        trace_id: str,
    ) -> dict[str, Any] | None:
        return await self._optional_one(
            "claim_publication_job_v6",
            {
                "p_worker_id": worker_id,
                "p_lease_seconds": lease_seconds,
            },
            trace_id=trace_id,
        )

    async def delivery(
        self,
        *,
        generic_job_id: UUID,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._one(
            "get_publication_delivery_v6",
            {"p_generic_job_id": str(generic_job_id)},
            trace_id=trace_id,
        )
        delivery = row.get("delivery")
        if not isinstance(delivery, dict):
            raise ApiProblem(
                502,
                "publication_invalid_response",
                "Publication delivery returned an invalid response",
            )
        return delivery

    async def defer(
        self,
        *,
        attempt_id: UUID,
        publication_id: UUID,
        generic_job_id: UUID,
        lease_token: UUID,
        worker_id: str,
        stage: str,
        remote_request_id: str,
        response_snapshot: dict[str, Any],
        poll_seconds: int,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "defer_publication_job_v6",
            {
                "p_attempt_id": str(attempt_id),
                "p_publication_id": str(publication_id),
                "p_generic_job_id": str(generic_job_id),
                "p_lease_token": str(lease_token),
                "p_worker_id": worker_id,
                "p_stage": stage,
                "p_remote_request_id": remote_request_id,
                "p_response_snapshot": response_snapshot,
                "p_poll_seconds": poll_seconds,
            },
            trace_id=trace_id,
        )

    async def confirm(
        self,
        *,
        attempt_id: UUID,
        platform_post_row_id: UUID,
        publication_id: UUID,
        generic_job_id: UUID,
        lease_token: UUID,
        worker_id: str,
        stage: str,
        platform_post_id: str,
        post_url: str | None,
        response_snapshot: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "confirm_publication_v6",
            {
                "p_attempt_id": str(attempt_id),
                "p_platform_post_row_id": str(platform_post_row_id),
                "p_publication_id": str(publication_id),
                "p_generic_job_id": str(generic_job_id),
                "p_lease_token": str(lease_token),
                "p_worker_id": worker_id,
                "p_stage": stage,
                "p_platform_post_id": platform_post_id,
                "p_post_url": post_url,
                "p_response_snapshot": response_snapshot,
            },
            trace_id=trace_id,
        )

    async def fail(
        self,
        *,
        attempt_id: UUID,
        publication_id: UUID,
        generic_job_id: UUID,
        lease_token: UUID,
        worker_id: str,
        stage: str,
        error_code: str,
        error_summary: str,
        safe_to_retry: bool,
        response_snapshot: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "fail_publication_v6",
            {
                "p_attempt_id": str(attempt_id),
                "p_publication_id": str(publication_id),
                "p_generic_job_id": str(generic_job_id),
                "p_lease_token": str(lease_token),
                "p_worker_id": worker_id,
                "p_stage": stage,
                "p_error_code": error_code,
                "p_error_summary": sanitize_job_error_summary(error_summary)[:1000],
                "p_safe_to_retry": safe_to_retry,
                "p_response_snapshot": response_snapshot,
            },
            trace_id=trace_id,
        )
