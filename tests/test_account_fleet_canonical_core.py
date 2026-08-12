"""Targeted repository evidence for the Account Fleet canonical read model."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from ubt_os.api.errors import ApiProblem
from ubt_os.api.routers.publication import _read_scope, list_accounts
from ubt_os.services.publication import PublicationStore
from ubt_os.services.supabase_auth import AuthenticatedUser

WORKSPACE = UUID("11111111-1111-4111-8111-111111111111")
PROJECT = UUID("22222222-2222-4222-8222-222222222222")
ACCOUNT = UUID("33333333-3333-4333-8333-333333333333")


def _account_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "id": str(ACCOUNT),
        "workspace_id": str(WORKSPACE),
        "project_id": str(PROJECT),
        "platform": "test-platform",
        "display_name": "Private account",
        "status": "active",
        "risk_class": "white",
        "health_score": 98,
        "version": 3,
        "created_by_auth_user_id": "owner-1",
        "created_at": "2026-08-01T00:00:00Z",
        "updated_at": "2026-08-01T01:00:00Z",
    }
    row.update(overrides)
    return row


class FakeData:
    def __init__(self, *, accounts: list[dict] | None = None, events: list[dict] | None = None) -> None:
        self.accounts = accounts if accounts is not None else [_account_row()]
        self.events = events if events is not None else [
            {
                "account_id": str(ACCOUNT),
                "current_status": "active",
                "health_score": 98,
                "reason_summary": "connection check passed",
                "observed_at": "2026-08-12T08:00:00Z",
                "created_by_id": "health-worker",
            }
        ]
        self.calls: list[tuple[str, list[tuple[str, object]]]] = []

    async def rows(self, table: str, params: list[tuple[str, object]], *, trace_id: str) -> list[dict]:
        del trace_id
        self.calls.append((table, params))
        return self.accounts if table == "fleet_accounts" else self.events


class FailingData(FakeData):
    async def rows(self, table: str, params: list[tuple[str, object]], *, trace_id: str) -> list[dict]:
        del table, params, trace_id
        raise ApiProblem(503, "dashboard_data_not_configured", "data unavailable")


class HealthUnavailableData(FakeData):
    async def rows(self, table: str, params: list[tuple[str, object]], *, trace_id: str) -> list[dict]:
        if table == "account_health_events":
            raise ApiProblem(503, "health_source_unavailable", "health unavailable")
        return await super().rows(table, params, trace_id=trace_id)


@pytest.mark.asyncio
async def test_list_is_project_scoped_and_maps_health_audit_and_provenance() -> None:
    data = FakeData()
    result = await PublicationStore(data).list_accounts(
        workspace_id=WORKSPACE, project_id=PROJECT, limit=100, trace_id="trace-1"
    )
    assert result["status"] == "ready"
    item = result["items"][0]
    assert item["health"] == "healthy"
    assert item["safety"] == "normal"
    assert item["publishable"] is True
    assert item["provenance"] == "mixed"
    assert item["audit"]["actor_id"] == "health-worker"
    assert item["edition_binding"]["status"] == "unavailable"
    for table, params in data.calls:
        assert table in {"fleet_accounts", "account_health_events", "account_edition_bindings"}
        assert ("workspace_id", f"eq.{WORKSPACE}") in params
        assert ("project_id", f"eq.{PROJECT}") in params


@pytest.mark.asyncio
async def test_missing_health_is_honest_partial_and_no_legacy_registry_read() -> None:
    data = FakeData(events=[])
    result = await PublicationStore(data).list_accounts(
        workspace_id=WORKSPACE, project_id=PROJECT, limit=100, trace_id="trace-2"
    )
    assert result["status"] == "partial"
    assert result["items"][0]["availability"] == "partial"
    assert {table for table, _ in data.calls} == {"fleet_accounts", "account_health_events", "account_edition_bindings"}


@pytest.mark.asyncio
async def test_health_source_failure_is_partial_not_false_ready() -> None:
    result = await PublicationStore(HealthUnavailableData()).list_accounts(
        workspace_id=WORKSPACE, project_id=PROJECT, limit=100, trace_id="trace-2b"
    )
    assert result["status"] == "partial"
    assert result["freshness"]["health_events_unavailable"] is True
    assert result["items"][0]["availability"] == "partial"


@pytest.mark.asyncio
async def test_empty_project_is_empty_not_unavailable() -> None:
    data = FakeData(accounts=[], events=[])
    result = await PublicationStore(data).list_accounts(
        workspace_id=WORKSPACE, project_id=PROJECT, limit=100, trace_id="trace-3"
    )
    assert result["status"] == "empty"
    assert result["items"] == []
    assert result["summary"]["total"] == 0


@pytest.mark.asyncio
async def test_detail_has_strict_composite_scope_and_no_cross_project_leak() -> None:
    data = FakeData()
    assert await PublicationStore(data).get_account(
        account_id=ACCOUNT, workspace_id=WORKSPACE, project_id=PROJECT, trace_id="trace-4"
    )
    account_params = next(params for table, params in data.calls if table == "fleet_accounts")
    assert ("id", f"eq.{ACCOUNT}") in account_params
    assert ("workspace_id", f"eq.{WORKSPACE}") in account_params
    assert ("project_id", f"eq.{PROJECT}") in account_params


@pytest.mark.asyncio
async def test_read_scope_fails_closed_for_cross_project_access() -> None:
    class Domain:
        async def require_workspace_role(self, **_: object) -> str:
            return "owner"

        async def require_project_scope(self, **kwargs: object) -> None:
            if kwargs["project_id"] != PROJECT:
                raise ApiProblem(404, "project_scope_not_found", "Project is not in workspace")

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(domain_store=Domain())),
        state=SimpleNamespace(trace_id="trace-5"),
    )
    user = AuthenticatedUser(id="owner-1", email="owner@example.com")
    with pytest.raises(ApiProblem) as exc_info:
        await _read_scope(request, user, WORKSPACE, UUID("99999999-9999-4999-8999-999999999999"))
    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_read_scope_fails_closed_for_cross_workspace_access() -> None:
    class Domain:
        async def require_workspace_role(self, **kwargs: object) -> str:
            if kwargs["workspace_id"] != WORKSPACE:
                raise ApiProblem(404, "workspace_not_found", "Workspace is not available")
            return "owner"

        async def require_project_scope(self, **_: object) -> None:
            return None

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(domain_store=Domain())),
        state=SimpleNamespace(trace_id="trace-5b"),
    )
    user = AuthenticatedUser(id="owner-1", email="owner@example.com")
    with pytest.raises(ApiProblem) as exc_info:
        await _read_scope(request, user, UUID("99999999-9999-4999-8999-999999999999"), PROJECT)
    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_route_returns_structured_unavailable_when_registry_source_is_down() -> None:
    class Domain:
        async def require_workspace_role(self, **_: object) -> str:
            return "owner"

        async def require_project_scope(self, **_: object) -> None:
            return None

    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                domain_store=Domain(), publication_store=PublicationStore(FailingData())
            )
        ),
        state=SimpleNamespace(trace_id="trace-6"),
    )
    response = await list_accounts(
        WORKSPACE,
        PROJECT,
        request,
        AuthenticatedUser(id="owner-1", email="owner@example.com"),
        limit=100,
    )
    assert response.status == "unavailable"
    assert response.items == []
    assert response.unavailable_reason == "dashboard_data_not_configured"


def test_account_edition_binding_is_unavailable_without_a_real_identifier() -> None:
    # The current account_editions table stores account_reference only and has
    # no FK/canonical fleet-account identifier.  A reference-shaped value must
    # not be guessed into a binding, while a true absence remains explicit.
    row = _account_row(account_reference="legacy-account-reference")
    item = PublicationStore._account_item(
        row,
        None,
        workspace_id=WORKSPACE,
        project_id=PROJECT,
    )
    assert item["edition_binding"] == {
        "status": "unavailable",
        "edition_ids": [],
        "reason": "account_edition_identifier_not_persisted",
    }


def test_existing_fleet_migration_is_the_only_source_and_has_guarded_rollback() -> None:
    migration = Path("deploy/21_publication_fleet.sql").read_text(encoding="utf-8")
    rollback = Path("deploy/21_publication_fleet.rollback.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS fleet_accounts" in migration
    assert "DROP TABLE IF EXISTS fleet_accounts" in rollback
    assert "row_count > 0" in rollback
    assert not Path("deploy/36_account_fleet_canonical_core.sql").exists()
