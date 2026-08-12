"""RPC-граница Publication Service и Account Fleet Phase 6."""
from __future__ import annotations

from datetime import datetime, timezone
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

    @staticmethod
    def _parse_datetime(value: Any) -> datetime | None:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)

    @classmethod
    def _account_item(
        cls,
        row: dict[str, Any],
        health_event: dict[str, Any] | None,
        binding: dict[str, Any] | None = None,
        *,
        workspace_id: UUID,
        project_id: UUID,
    ) -> dict[str, Any]:
        """Project a durable ``fleet_accounts`` row without exposing secrets.

        ``account_editions.account_reference`` has no FK to a fleet account, so
        the binding is deliberately unavailable until a canonical identifier
        exists.  Health terminology is the vocabulary used by account_health.py.
        """
        account_id = UUID(str(row["id"]))
        status = str((health_event or {}).get("current_status") or row.get("status") or "unknown")
        score = (health_event or {}).get("health_score", row.get("health_score"))
        score_int = int(score) if score is not None else None
        if status in {"paused", "archived"}:
            health, safety = "paused", "paused"
        elif status in {"quarantined", "auth_failed", "restricted"}:
            health, safety = "blocked", "manual_review"
        elif status == "warming":
            health, safety = "healthy", "warmup"
        elif status in {"degraded", "limited", "token_expiring"} or (
            score_int is not None and score_int < 70
        ):
            health, safety = "degraded", "rate_limited" if status == "limited" else "normal"
        else:
            health, safety = "healthy", "normal"
        observed = cls._parse_datetime(
            (health_event or {}).get("observed_at") or row.get("updated_at")
        )
        now = datetime.now(timezone.utc)
        freshness = "unknown" if observed is None else ("fresh" if (now - observed).total_seconds() <= 86400 else "stale")
        availability = "ready" if health_event else "partial"
        reasons = []
        reason = (health_event or {}).get("reason_summary") or row.get("last_error_code")
        if reason:
            reasons.append(str(reason))
        created = cls._parse_datetime(row.get("created_at")) or now
        updated = cls._parse_datetime(row.get("updated_at")) or created
        actor = (health_event or {}).get("created_by_id") or row.get("created_by_auth_user_id")
        return {
            "account_id": account_id,
            "workspace_id": workspace_id,
            "project_id": project_id,
            "display_name": str(row.get("display_name") or "Unnamed account"),
            "platform": str(row.get("platform") or "unknown"),
            "status": status,
            "risk_class": str(row.get("risk_class") or "unknown"),
            "health": health,
            "safety": safety,
            "health_score": score_int,
            "publishable": bool(health_event) and health in {"healthy", "degraded"} and safety == "normal",
            "health_reasons": reasons,
            "version": max(1, int(row.get("version") or 1)),
            "created_at": created,
            "updated_at": updated,
            "freshness": freshness,
            "provenance": "mixed" if health_event else "fleet_accounts",
            "availability": availability,
            "edition_binding": (
                {"status": "available", "edition_ids": [binding["account_edition_id"]], "reason": None}
                if binding else {
                    "status": "unavailable", "edition_ids": [],
                    "reason": "account_edition_identifier_not_persisted",
                }
            ),
            "audit": {
                "actor_id": str(actor) if actor else None,
                "occurred_at": cls._parse_datetime(
                    (health_event or {}).get("observed_at") or row.get("updated_at")
                ),
                "source": "account_health_events" if health_event else "fleet_accounts",
            },
        }

    async def list_accounts(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID,
        limit: int,
        trace_id: str,
    ) -> dict[str, Any]:
        bounded_limit = max(1, min(limit, 1000))
        account_rows = await self._data_client.rows(
            "fleet_accounts",
            [
                ("select", "id,workspace_id,project_id,platform,display_name,status,risk_class,health_score,version,created_by_auth_user_id,created_at,updated_at"),
                ("workspace_id", f"eq.{workspace_id}"),
                ("project_id", f"eq.{project_id}"),
                ("order", "created_at.desc"),
                ("limit", str(bounded_limit + 1)),
            ],
            trace_id=trace_id,
        )
        capped = len(account_rows) > bounded_limit
        account_rows = account_rows[:bounded_limit]
        health_unavailable = False
        try:
            health_rows = await self._data_client.rows(
                "account_health_events",
                [
                    ("select", "account_id,current_status,health_score,reason_summary,observed_at,created_by_id"),
                    ("workspace_id", f"eq.{workspace_id}"),
                    ("project_id", f"eq.{project_id}"),
                    ("order", "observed_at.desc"),
                    ("limit", "10000"),
                ],
                trace_id=trace_id,
            )
        except ApiProblem:
            health_rows = []
            health_unavailable = True
        latest: dict[str, dict[str, Any]] = {}
        for event in health_rows:
            account_key = str(event.get("account_id") or "")
            if account_key and account_key not in latest:
                latest[account_key] = event
        bindings: dict[str, dict[str, Any]] = {}
        try:
            binding_rows = await self._data_client.rows(
                "account_edition_bindings",
                [("select", "account_id,account_edition_id,state"),
                 ("workspace_id", f"eq.{workspace_id}"), ("project_id", f"eq.{project_id}"),
                 ("state", "eq.active"), ("limit", "10000")],
                trace_id=trace_id,
            )
            bindings = {
                str(item["account_id"]): item
                for item in binding_rows
                if item.get("account_edition_id")
            }
        except ApiProblem:
            pass
        items = [
            self._account_item(
                row,
                latest.get(str(row.get("id"))),
                bindings.get(str(row.get("id"))),
                workspace_id=workspace_id,
                project_id=project_id,
            )
            for row in account_rows
        ]
        status = "partial" if capped or any(item["availability"] != "ready" for item in items) else ("ready" if items else "empty")
        return {
            "status": status,
            "workspace_id": workspace_id,
            "project_id": project_id,
            "items": items,
            "summary": {
                "total": len(items),
                "ready": sum(item["availability"] == "ready" for item in items),
                "partial": sum(item["availability"] == "partial" for item in items),
                "unavailable": 0,
            },
            "freshness": {
                "complete": not capped,
                "source": "fleet_accounts+account_health_events",
                "health_events_capped": len(health_rows) >= 10000,
                "health_events_unavailable": health_unavailable,
                "limit": bounded_limit,
            },
            "unavailable_reason": None,
        }

    async def get_account(
        self,
        *,
        account_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        trace_id: str,
    ) -> dict[str, Any] | None:
        rows = await self._data_client.rows(
            "fleet_accounts",
            [
                ("select", "id,workspace_id,project_id,platform,display_name,status,risk_class,health_score,version,created_by_auth_user_id,created_at,updated_at"),
                ("id", f"eq.{account_id}"),
                ("workspace_id", f"eq.{workspace_id}"),
                ("project_id", f"eq.{project_id}"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        if not rows:
            return None
        try:
            health_rows = await self._data_client.rows(
                "account_health_events",
                [
                    ("select", "account_id,current_status,health_score,reason_summary,observed_at,created_by_id"),
                    ("account_id", f"eq.{account_id}"),
                    ("workspace_id", f"eq.{workspace_id}"),
                    ("project_id", f"eq.{project_id}"),
                    ("order", "observed_at.desc"),
                    ("limit", "1"),
                ],
                trace_id=trace_id,
            )
        except ApiProblem:
            health_rows = []
        binding = None
        try:
            binding_rows = await self._data_client.rows(
                "account_edition_bindings",
                [("select", "account_id,account_edition_id,state"),
                 ("workspace_id", f"eq.{workspace_id}"), ("project_id", f"eq.{project_id}"),
                 ("account_id", f"eq.{account_id}"), ("state", "eq.active"), ("limit", "1")],
                trace_id=trace_id,
            )
            binding = next((item for item in binding_rows if item.get("account_edition_id")), None)
        except ApiProblem:
            pass
        item = self._account_item(
            rows[0],
            health_rows[0] if health_rows else None,
            binding,
            workspace_id=workspace_id,
            project_id=project_id,
        )
        return {
            "status": item["availability"],
            "workspace_id": workspace_id,
            "project_id": project_id,
            "item": item,
            "freshness": {"complete": bool(health_rows), "source": "fleet_accounts+account_health_events"},
            "unavailable_reason": None,
        }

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
