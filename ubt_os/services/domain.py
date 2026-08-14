"""Server-only Phase 2 domain persistence and membership checks."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from ubt_os.api.errors import ApiProblem

WriteRole = Literal["owner", "admin", "editor"]
WorkspaceRole = Literal["owner", "admin", "editor", "viewer"]
_WRITE_ROLES = frozenset({"owner", "admin", "editor"})


class DomainStore:
    def __init__(self, data_client: Any) -> None:
        self._data_client = data_client

    async def require_workspace_role(
        self,
        *,
        workspace_id: UUID,
        auth_user_id: str,
        trace_id: str,
        write: bool,
    ) -> WorkspaceRole:
        rows = await self._data_client.rows(
            "workspace_members",
            [
                ("select", "role_key,status"),
                ("workspace_id", f"eq.{workspace_id}"),
                ("auth_user_id", f"eq.{auth_user_id}"),
                ("status", "eq.active"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(
                403,
                "workspace_access_denied",
                "Workspace access is not allowed",
            )
        role = rows[0].get("role_key")
        if role not in {"owner", "admin", "editor", "viewer"}:
            raise ApiProblem(
                503,
                "domain_identity_unavailable",
                "Workspace authorization is unavailable",
            )
        if write and role not in _WRITE_ROLES:
            raise ApiProblem(
                403,
                "workspace_write_denied",
                "Workspace write access is not allowed",
            )
        return role

    async def _one_rpc(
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
                "domain_invalid_response",
                "Domain service returned an invalid response",
            )
        return rows[0]

    async def create_workspace(
        self,
        *,
        workspace_id: UUID,
        owner_auth_user_id: str,
        slug: str,
        name: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one_rpc(
            "create_workspace_v2",
            {
                "p_workspace_id": str(workspace_id),
                "p_owner_auth_user_id": owner_auth_user_id,
                "p_slug": slug,
                "p_name": name,
            },
            trace_id=trace_id,
        )

    async def create_project(
        self,
        *,
        project_id: UUID,
        workspace_id: UUID,
        policy_id: UUID,
        policy_version_id: UUID,
        auth_user_id: str,
        slug: str,
        name: str,
        description: str | None,
        policy_content: dict[str, Any],
        policy_reason: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one_rpc(
            "create_project_v2",
            {
                "p_project_id": str(project_id),
                "p_workspace_id": str(workspace_id),
                "p_policy_id": str(policy_id),
                "p_policy_version_id": str(policy_version_id),
                "p_created_by_auth_user_id": auth_user_id,
                "p_slug": slug,
                "p_name": name,
                "p_description": description,
                "p_policy_content": policy_content,
                "p_policy_reason": policy_reason,
            },
            trace_id=trace_id,
        )

    async def append_policy_version(
        self,
        *,
        policy_version_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        content: dict[str, Any],
        reason: str,
        applies_to_existing_actions: bool,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one_rpc(
            "append_project_policy_v2",
            {
                "p_policy_version_id": str(policy_version_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_authored_by_auth_user_id": auth_user_id,
                "p_content": content,
                "p_reason": reason,
                "p_applies_to_existing_actions": applies_to_existing_actions,
            },
            trace_id=trace_id,
        )

    async def create_row(
        self,
        *,
        table: Literal["markets", "subprojects", "sources", "offers", "campaigns"],
        row: dict[str, Any],
        trace_id: str,
    ) -> None:
        await self._data_client.insert_rows(
            table,
            row,
            trace_id=trace_id,
            ignore_duplicates=True,
            on_conflict="id",
        )

    async def require_project_scope(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID,
        trace_id: str,
    ) -> None:
        rows = await self._data_client.rows(
            "projects",
            [
                ("select", "id"),
                ("id", f"eq.{project_id}"),
                ("workspace_id", f"eq.{workspace_id}"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(
                404,
                "project_scope_not_found",
                "Project is not in the requested workspace",
            )

    async def activate_project(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        rows = await self._data_client.call_rpc(
            "activate_project_v1",
            {
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
            },
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(
                502,
                "domain_invalid_response",
                "Domain service returned an invalid response",
            )
        result = dict(rows[0])
        error_code = result.pop("error_code", None)
        error_message = result.pop("error_message", None)
        if error_code:
            status_by_code = {
                "project_not_found": 404,
                "workspace_role_forbidden": 403,
                "project_activation_owner_required": 403,
                "project_activation_invalid_state": 409,
            }
            raise ApiProblem(
                status_by_code.get(str(error_code), 422),
                str(error_code),
                str(error_message or "Project activation was rejected"),
            )
        return result

    async def list_active_projects(
        self,
        *,
        workspace_id: UUID,
        trace_id: str,
        limit: int = 2,
    ) -> list[dict[str, Any]]:
        return await self._data_client.rows(
            "projects",
            [
                ("select", "id,status"),
                ("workspace_id", f"eq.{workspace_id}"),
                ("status", "eq.active"),
                ("limit", limit),
            ],
            trace_id=trace_id,
        )

    async def get_workspace(
        self,
        *,
        workspace_id: UUID,
        trace_id: str,
    ) -> dict[str, Any]:
        rows = await self._data_client.rows(
            "workspaces",
            [
                ("select", "id,slug,name,status"),
                ("id", f"eq.{workspace_id}"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(404, "workspace_not_found", "Workspace was not found")
        return rows[0]

    async def list_workspaces(
        self,
        *,
        auth_user_id: str,
        cursor_created_at: datetime | None,
        cursor_workspace_id: UUID | None,
        limit: int,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        return await self._data_client.call_rpc(
            "list_user_workspaces_v2",
            {
                "p_auth_user_id": auth_user_id,
                "p_cursor_created_at": (
                    cursor_created_at.isoformat()
                    if cursor_created_at is not None
                    else None
                ),
                "p_cursor_workspace_id": (
                    str(cursor_workspace_id)
                    if cursor_workspace_id is not None
                    else None
                ),
                "p_limit": limit,
            },
            trace_id=trace_id,
        )

    async def create_task(
        self,
        *,
        task_id: UUID,
        workspace_id: UUID,
        project_id: UUID | None,
        auth_user_id: str,
        task_type: str,
        title: str,
        description: str | None,
        plan: str | None,
        params: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one_rpc(
            "create_task_v2",
            {
                "p_task_id": str(task_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id) if project_id else None,
                "p_created_by_auth_user_id": auth_user_id,
                "p_task_type": task_type,
                "p_title": title,
                "p_description": description,
                "p_plan": plan,
                "p_params": params,
            },
            trace_id=trace_id,
        )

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

    async def list_tasks(
        self,
        *,
        workspace_id: UUID,
        cursor_created_at: datetime | None,
        cursor_task_id: UUID | None,
        limit: int,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        query: list[tuple[str, str | int]] = [
            (
                "select",
                (
                    "id,workspace_id,project_id,task_type,title,description,"
                    "plan,params,status,progress_step,error_summary,"
                    "created_by_auth_user_id,version,archived_at,created_at,"
                    "updated_at,completed_at"
                ),
            ),
            ("workspace_id", f"eq.{workspace_id}"),
            ("archived_at", "is.null"),
            ("order", "created_at.desc,id.desc"),
            ("limit", limit),
        ]
        cursor_filter = self._cursor_filter(
            cursor_created_at,
            cursor_task_id,
        )
        if cursor_filter is not None:
            query.append(cursor_filter)
        return await self._data_client.rows(
            "tasks",
            query,
            trace_id=trace_id,
        )

    async def approve_task(
        self,
        *,
        task_id: UUID,
        job_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        expected_version: int,
        job_type: str,
        idempotency_key: str,
        concurrency_key: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one_rpc(
            "approve_task_v2",
            {
                "p_task_id": str(task_id),
                "p_job_id": str(job_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
                "p_job_type": job_type,
                "p_idempotency_key": idempotency_key,
                "p_concurrency_key": concurrency_key,
            },
            trace_id=trace_id,
        )

    async def transition_task(
        self,
        *,
        task_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        expected_version: int,
        target_status: Literal["rejected", "cancelled"],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one_rpc(
            "transition_task_v2",
            {
                "p_task_id": str(task_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
                "p_target_status": target_status,
            },
            trace_id=trace_id,
        )

    async def archive_task(
        self,
        *,
        task_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        expected_version: int,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one_rpc(
            "archive_task_v2",
            {
                "p_task_id": str(task_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_expected_version": expected_version,
            },
            trace_id=trace_id,
        )

    async def list_jobs(
        self,
        *,
        workspace_id: UUID,
        cursor_created_at: datetime | None,
        cursor_job_id: UUID | None,
        limit: int,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        query: list[tuple[str, str | int]] = [
            (
                "select",
                (
                    "id,workspace_id,project_id,task_id,job_type,"
                    "handler_version,status,priority,attempts_count,"
                    "max_attempts,available_at,leased_until,run_deadline_at,"
                    "last_error_code,last_error_summary,created_at,updated_at,"
                    "completed_at,cancelled_at"
                ),
            ),
            ("workspace_id", f"eq.{workspace_id}"),
            ("order", "created_at.desc,id.desc"),
            ("limit", limit),
        ]
        cursor_filter = self._cursor_filter(
            cursor_created_at,
            cursor_job_id,
        )
        if cursor_filter is not None:
            query.append(cursor_filter)
        return await self._data_client.rows(
            "jobs",
            query,
            trace_id=trace_id,
        )
