"""Server-only Phase 2 domain persistence and membership checks."""
from __future__ import annotations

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
        table: Literal["markets", "sources", "offers", "campaigns"],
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
