"""Durable, provider-neutral publication calendar RPC boundary.

The database migration owns the source of truth.  This module only validates
typed inputs and translates the versioned RPC/read-model contract; it never
starts a worker, calls a provider, or marks a scheduled row as published.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ubt_os.api.errors import ApiProblem

CALENDAR_STATES = frozenset({"planned", "approved", "scheduled", "paused", "published", "failed"})
CALENDAR_TRANSITIONS = {
    "planned": frozenset({"approved", "failed"}),
    "approved": frozenset({"scheduled", "paused", "failed"}),
    "scheduled": frozenset({"paused", "published", "failed"}),
    "paused": frozenset({"approved", "scheduled", "failed"}),
    "published": frozenset(),
    "failed": frozenset(),
}

_CALENDAR_RPC_NAMES = frozenset({
    "create_publication_schedule_master_v7",
    "create_publication_schedule_edition_v7",
    "transition_publication_schedule_v7",
    "read_publication_calendar_v7",
    "read_publication_calendar_v8",
})


def calendar_rpc_problem(function_name: str, status_code: int, server_text: str) -> ApiProblem | None:
    """Normalize known calendar domain failures without exposing SQL text."""
    if function_name not in _CALENDAR_RPC_NAMES:
        return None
    normalized = server_text.lower()
    if "slot conflict" in normalized:
        return ApiProblem(409, "calendar_slot_conflict", "Publication calendar slot conflicts with an existing live entry")
    if "idempotency conflict" in normalized:
        return ApiProblem(409, "calendar_idempotency_conflict", "Publication calendar idempotency key was reused with a different request")
    if "version is stale" in normalized:
        return ApiProblem(409, "calendar_version_stale", "Publication calendar entry changed; re-read before deciding")
    if "publication receipt required" in normalized or "confirmed platform post id" in normalized:
        return ApiProblem(422, "calendar_platform_receipt_required", "Publishing requires a trusted platform receipt")
    if "entry not found" in normalized or "master not found" in normalized:
        return ApiProblem(404, "calendar_entry_not_found", "Publication calendar entry was not found in this project")
    return None


def validate_local_time(value: datetime, timezone: str, dst_fold: int | None) -> datetime:
    """Return the canonical UTC instant after validating an IANA local time.

    ``fold`` is mandatory for an ambiguous wall-clock time and nonexistent
    local times are rejected instead of silently shifted.
    """
    if value.tzinfo is not None:
        raise ValueError("desired_local_at must be timezone-naive")
    try:
        zone = ZoneInfo(timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("timezone must be a valid IANA name") from exc
    candidates_by_offset = {}
    for fold in (0, 1):
        aware = value.replace(tzinfo=zone, fold=fold)
        round_trip = aware.astimezone(ZoneInfo("UTC")).astimezone(zone).replace(tzinfo=None)
        if round_trip == value:
            candidates_by_offset[aware.utcoffset()] = aware
    candidates = list(candidates_by_offset.values())
    if not candidates:
        raise ValueError("local time does not exist in the selected timezone")
    if len(candidates) > 1 and dst_fold not in (0, 1):
        raise ValueError("dst_fold is required for an ambiguous local time")
    selected = candidates[dst_fold or 0]
    return selected.astimezone(ZoneInfo("UTC"))


def _require_scope(workspace_id: str, project_id: str) -> None:
    if not workspace_id.strip() or not project_id.strip():
        raise ValueError("workspace and project scope are required")


def validate_transition(
    previous_state: str,
    target_state: str,
    confirmed_platform_post_id: str | None = None,
    *,
    trusted_receipt: bool = False,
) -> None:
    if target_state not in CALENDAR_STATES:
        raise ValueError("unknown calendar state")
    if target_state not in CALENDAR_TRANSITIONS.get(previous_state, frozenset()):
        raise ValueError("publication calendar transition is invalid")
    if target_state == "published" and not (confirmed_platform_post_id or "").strip():
        raise ValueError("published requires a confirmed platform post id")
    if target_state == "published" and not trusted_receipt:
        raise ValueError("calendar publication receipt required")


def slot_conflicts(existing: list[tuple[str, str, datetime]], *, account_id: str, scheduled_at: datetime) -> bool:
    """Detect a same-project/account instant conflict without changing state."""
    return any(item_account == account_id and item_time == scheduled_at for _, item_account, item_time in existing)


class PublicationCalendarStore:
    """PostgREST/RPC adapter for migration 34's calendar contract."""

    def __init__(self, data_client: Any) -> None:
        self._data_client = data_client

    async def _one(self, function_name: str, arguments: dict[str, Any], *, trace_id: str) -> dict[str, Any]:
        rows = await self._data_client.call_rpc(function_name, arguments, trace_id=trace_id)
        if len(rows) != 1 or not isinstance(rows[0], dict):
            raise ApiProblem(502, "publication_calendar_invalid_response", "Publication calendar returned an invalid response")
        return rows[0]

    async def create_master(self, *, workspace_id: str, project_id: str, actor_id: str, idempotency_key: str,
                            payload: dict[str, Any], trace_id: str) -> dict[str, Any]:
        _require_scope(workspace_id, project_id)
        try:
            validate_local_time(datetime.fromisoformat(payload["desired_local_at"]), payload["timezone"], payload.get("dst_fold"))
        except (TypeError, ValueError) as exc:
            raise ApiProblem(422, "calendar_invalid_request", str(exc)) from exc
        return await self._one("create_publication_schedule_master_v7", {
            "p_master_id": payload["master_id"], "p_workspace_id": workspace_id, "p_project_id": project_id,
            "p_subproject_id": payload.get("subproject_id"), "p_content_lineage_ref": payload["content_lineage_ref"],
            "p_desired_local_at": payload["desired_local_at"], "p_timezone": payload["timezone"],
            "p_dst_fold": payload.get("dst_fold"), "p_policy_version_id": payload.get("policy_version_id"),
            "p_idempotency_key": idempotency_key, "p_auth_user_id": actor_id,
        }, trace_id=trace_id)

    async def create_override(self, *, workspace_id: str, project_id: str, actor_id: str, idempotency_key: str,
                              payload: dict[str, Any], trace_id: str) -> dict[str, Any]:
        _require_scope(workspace_id, project_id)
        try:
            validate_local_time(datetime.fromisoformat(payload["desired_local_at"]), payload["timezone"], payload.get("dst_fold"))
        except (TypeError, ValueError) as exc:
            raise ApiProblem(422, "calendar_invalid_request", str(exc)) from exc
        return await self._one("create_publication_schedule_edition_v7", {
            "p_edition_schedule_id": payload["edition_schedule_id"], "p_master_id": payload["master_id"],
            "p_account_id": payload["account_id"], "p_account_edition_id": payload["account_edition_id"],
            "p_workspace_id": workspace_id, "p_project_id": project_id,
            "p_content_lineage_ref": payload["content_lineage_ref"], "p_desired_local_at": payload["desired_local_at"],
            "p_timezone": payload["timezone"], "p_dst_fold": payload.get("dst_fold"),
            "p_idempotency_key": idempotency_key, "p_auth_user_id": actor_id,
        }, trace_id=trace_id)

    async def transition(self, *, workspace_id: str, project_id: str, actor_id: str, entry_id: str,
                         entry_kind: str, target_state: str, expected_version: int, approval_id: str | None,
                         confirmed_platform_post_id: str | None, error_code: str | None,
                         idempotency_key: str, trace_id: str) -> dict[str, Any]:
        _require_scope(workspace_id, project_id)
        if target_state not in CALENDAR_STATES:
            raise ApiProblem(422, "calendar_invalid_request", "unknown calendar state")
        if target_state == "published":
            raise ApiProblem(422, "calendar_platform_receipt_required", "Publishing requires a trusted platform receipt")
        return await self._one("transition_publication_schedule_v7", {
            "p_entry_id": entry_id, "p_entry_kind": entry_kind, "p_workspace_id": workspace_id, "p_project_id": project_id,
            "p_auth_user_id": actor_id, "p_target_state": target_state, "p_expected_version": expected_version,
            "p_approval_id": approval_id, "p_confirmed_platform_post_id": confirmed_platform_post_id,
            "p_error_code": error_code, "p_idempotency_key": idempotency_key,
        }, trace_id=trace_id)

    async def read(
        self,
        *,
        workspace_id: str,
        project_id: str,
        entry_id: str | None,
        limit: int,
        from_at: datetime | None = None,
        to_at: datetime | None = None,
        subproject_id: str | None = None,
        account_id: str | None = None,
        trace_id: str,
    ) -> dict[str, Any]:
        _require_scope(workspace_id, project_id)
        if from_at is not None and from_at.tzinfo is None:
            raise ApiProblem(422, "calendar_invalid_request", "from must be an aware UTC instant")
        if to_at is not None and to_at.tzinfo is None:
            raise ApiProblem(422, "calendar_invalid_request", "to must be an aware UTC instant")
        if from_at is not None and to_at is not None and from_at > to_at:
            raise ApiProblem(422, "calendar_invalid_request", "from must not be after to")
        bounded = max(1, min(limit, 500))
        return await self._one("read_publication_calendar_v8", {
            "p_workspace_id": workspace_id, "p_project_id": project_id,
            "p_entry_id": entry_id, "p_limit": bounded,
            "p_from_at": from_at.isoformat() if from_at is not None else None,
            "p_to_at": to_at.isoformat() if to_at is not None else None,
            "p_subproject_id": subproject_id,
            "p_account_id": account_id,
        }, trace_id=trace_id)
