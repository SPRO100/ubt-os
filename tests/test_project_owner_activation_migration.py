"""Static and Python-wrapper gates for migration 39 (owner-only project activation)."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from ubt_os.api.errors import ApiProblem
from ubt_os.services.domain import DomainStore

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "deploy" / "39_project_owner_activation.sql"
ROLLBACK = ROOT / "deploy" / "39_project_owner_activation.rollback.sql"


def test_migration_is_additive_guarded_owner_only_and_audited() -> None:
    migration = MIGRATION.read_text(encoding="utf-8")
    assert "BEGIN;" in migration and "COMMIT;" in migration
    assert "to_regclass('public.projects')" in migration
    assert "to_regclass('public.workspace_members')" in migration
    assert "to_regclass('public.audit_events')" in migration
    function = migration.split(
        "CREATE OR REPLACE FUNCTION activate_project_v1", 1
    )[1]
    assert "SECURITY DEFINER" in function
    assert "assert_workspace_write_access_v2" in function
    assert "FOR UPDATE" in function
    assert "selected_role <> 'owner'" in function
    assert "project_activation_owner_required" in function
    assert "project_not_found" in function
    assert "project_activation_invalid_state" in function
    assert "selected_project.status = 'active'" in function
    assert "selected_project.status <> 'draft'" in function
    assert "INSERT INTO audit_events" in function
    assert "'project.activated'" in function
    assert "END;\n$function$;" in migration
    # RETURNS TABLE(..., workspace_id UUID, ...) makes `workspace_id` an
    # implicit PL/pgSQL variable for the whole function body: a bare
    # `workspace_id = p_workspace_id` inside a query on `projects` is
    # genuinely ambiguous between that variable and the table column, and
    # Postgres raises 42702 at execution time (not at CREATE FUNCTION time,
    # so this only surfaces on a real call). Every WHERE-clause reference
    # must stay qualified.
    assert "AND workspace_id = p_workspace_id" not in function
    assert function.count("AND projects.workspace_id = p_workspace_id") == 2
    assert "REVOKE ALL ON FUNCTION activate_project_v1" in migration
    assert "GRANT EXECUTE ON FUNCTION activate_project_v1" in migration
    assert "TO service_role" in migration
    # Never a direct status write outside the guarded function body.
    assert migration.count("UPDATE projects") == 1


def test_rollback_is_guarded_against_activation_history() -> None:
    rollback = ROLLBACK.read_text(encoding="utf-8")
    assert "project.activated" in rollback
    assert "rollback blocked" in rollback
    assert rollback.index("rollback blocked") < rollback.index(
        "DROP FUNCTION IF EXISTS activate_project_v1"
    )


class RpcClient:
    def __init__(self, row: dict[str, Any]) -> None:
        self.row = row
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call_rpc(
        self, name: str, arguments: dict[str, Any], *, trace_id: str
    ) -> list[dict[str, Any]]:
        self.calls.append((name, {**arguments, "trace_id": trace_id}))
        return [self.row]


WORKSPACE_ID = UUID("11111111-1111-4111-8111-111111111111")
PROJECT_ID = UUID("22222222-2222-4222-8222-222222222222")
AUTH_USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"


@pytest.mark.asyncio
async def test_store_forwards_scope_and_returns_typed_success() -> None:
    client = RpcClient(
        {
            "project_id": str(PROJECT_ID),
            "workspace_id": str(WORKSPACE_ID),
            "previous_status": "draft",
            "project_status": "active",
            "replayed": False,
        }
    )
    store = DomainStore(client)
    result = await store.activate_project(
        workspace_id=WORKSPACE_ID,
        project_id=PROJECT_ID,
        auth_user_id=AUTH_USER_ID,
        trace_id="trace-39",
    )
    assert result["project_status"] == "active"
    assert result["replayed"] is False
    name, args = client.calls[0]
    assert name == "activate_project_v1"
    assert args["p_workspace_id"] == str(WORKSPACE_ID)
    assert args["p_project_id"] == str(PROJECT_ID)
    assert args["p_auth_user_id"] == AUTH_USER_ID


@pytest.mark.asyncio
async def test_store_maps_owner_required_error_to_403() -> None:
    client = RpcClient(
        {
            "error_code": "project_activation_owner_required",
            "error_message": "Only the workspace owner may activate this project",
        }
    )
    store = DomainStore(client)
    with pytest.raises(ApiProblem) as exc_info:
        await store.activate_project(
            workspace_id=WORKSPACE_ID,
            project_id=PROJECT_ID,
            auth_user_id=AUTH_USER_ID,
            trace_id="trace-39",
        )
    assert exc_info.value.status_code == 403
    assert exc_info.value.code == "project_activation_owner_required"


@pytest.mark.asyncio
async def test_store_maps_invalid_state_error_to_409() -> None:
    client = RpcClient(
        {
            "error_code": "project_activation_invalid_state",
            "error_message": "Only a draft project can be activated through this transition",
        }
    )
    store = DomainStore(client)
    with pytest.raises(ApiProblem, match="Only a draft project") as exc_info:
        await store.activate_project(
            workspace_id=WORKSPACE_ID,
            project_id=PROJECT_ID,
            auth_user_id=AUTH_USER_ID,
            trace_id="trace-39",
        )
    assert exc_info.value.status_code == 409


@pytest.mark.asyncio
async def test_store_maps_not_found_error_to_404() -> None:
    client = RpcClient(
        {
            "error_code": "project_not_found",
            "error_message": "Project was not found in this workspace",
        }
    )
    store = DomainStore(client)
    with pytest.raises(ApiProblem) as exc_info:
        await store.activate_project(
            workspace_id=WORKSPACE_ID,
            project_id=PROJECT_ID,
            auth_user_id=AUTH_USER_ID,
            trace_id="trace-39",
        )
    assert exc_info.value.status_code == 404
