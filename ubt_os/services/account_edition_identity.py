from __future__ import annotations

from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem


class AccountEditionIdentityStore:
    """Canonical explicit Fleet Account ↔ Account Edition binding boundary."""

    def __init__(self, data_client: Any) -> None:
        self._data_client = data_client

    @staticmethod
    def _item(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "binding_id": row["id"],
            "workspace_id": row["workspace_id"],
            "project_id": row["project_id"],
            "account_id": row["account_id"],
            "account_edition_id": row["account_edition_id"],
            "state": row.get("state", "active"),
            "version": max(1, int(row.get("version", 1))),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "provenance": "account_edition_bindings",
        }

    async def get(self, *, workspace_id: UUID, project_id: UUID, account_id: UUID, trace_id: str) -> dict[str, Any] | None:
        rows = await self._data_client.rows(
            "account_edition_bindings",
            [("select", "id,workspace_id,project_id,account_id,account_edition_id,state,version,created_at,updated_at"),
             ("workspace_id", f"eq.{workspace_id}"), ("project_id", f"eq.{project_id}"),
             ("account_id", f"eq.{account_id}"), ("state", "eq.active"), ("limit", "1")],
            trace_id=trace_id,
        )
        return self._item(rows[0]) if rows else None

    async def bind(self, *, binding_id: UUID, workspace_id: UUID, project_id: UUID, account_id: UUID,
                   account_edition_id: UUID, expected_version: int | None, auth_user_id: str,
                   idempotency_key: str, trace_id: str) -> dict[str, Any]:
        rows = await self._data_client.call_rpc("bind_account_edition_v1", {
            "p_binding_id": str(binding_id), "p_workspace_id": str(workspace_id), "p_project_id": str(project_id),
            "p_account_id": str(account_id), "p_account_edition_id": str(account_edition_id),
            "p_expected_version": expected_version, "p_auth_user_id": auth_user_id, "p_idempotency_key": idempotency_key,
        }, trace_id=trace_id)
        if len(rows) != 1: raise ApiProblem(502, "identity_invalid_response", "Identity binding returned an invalid response")
        return self._item(rows[0])

    async def unbind(self, *, workspace_id: UUID, project_id: UUID, account_id: UUID,
                     account_edition_id: UUID, expected_version: int | None, auth_user_id: str,
                     idempotency_key: str, trace_id: str) -> dict[str, Any] | None:
        rows = await self._data_client.call_rpc("unbind_account_edition_v1", {
            "p_workspace_id": str(workspace_id), "p_project_id": str(project_id), "p_account_id": str(account_id),
            "p_account_edition_id": str(account_edition_id), "p_expected_version": expected_version,
            "p_auth_user_id": auth_user_id, "p_idempotency_key": idempotency_key,
        }, trace_id=trace_id)
        return self._item(rows[0]) if rows else None
