from __future__ import annotations

from pathlib import Path
from uuid import UUID
from types import SimpleNamespace

import pytest

from ubt_os.services.account_edition_identity import AccountEditionIdentityStore
from ubt_os.api.account_edition_identity_contracts import AccountEditionBindingRequest
from ubt_os.api.errors import ApiProblem
from ubt_os.api.routers.account_edition_identity import bind, unbind
from ubt_os.services.supabase_auth import AuthenticatedUser

WORKSPACE = UUID("11111111-1111-4111-8111-111111111111")
PROJECT = UUID("22222222-2222-4222-8222-222222222222")
ACCOUNT = UUID("33333333-3333-4333-8333-333333333333")
EDITION = UUID("44444444-4444-4444-8444-444444444444")


class FakeData:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    async def rows(self, table, params, *, trace_id):
        self.calls.append(("rows", (table, params)))
        if table != "account_edition_bindings":
            return []
        return [{
            "id": "55555555-5555-4555-8555-555555555555", "workspace_id": str(WORKSPACE),
            "project_id": str(PROJECT), "account_id": str(ACCOUNT),
            "account_edition_id": str(EDITION), "state": "active", "version": 2,
            "created_at": "2026-08-12T00:00:00Z", "updated_at": "2026-08-12T00:00:00Z",
        }]

    async def call_rpc(self, name, args, *, trace_id):
        self.calls.append((name, args))
        return [{
            "id": "55555555-5555-4555-8555-555555555555", "workspace_id": str(WORKSPACE),
            "project_id": str(PROJECT), "account_id": str(ACCOUNT),
            "account_edition_id": str(EDITION), "state": "active", "version": 1,
            "created_at": "2026-08-12T00:00:00Z", "updated_at": "2026-08-12T00:00:00Z",
        }]


@pytest.mark.asyncio
async def test_get_is_project_scoped_and_uses_canonical_edition_id() -> None:
    item = await AccountEditionIdentityStore(FakeData()).get(
        workspace_id=WORKSPACE, project_id=PROJECT, account_id=ACCOUNT, trace_id="trace"
    )
    assert item and item["account_edition_id"] == str(EDITION)


@pytest.mark.asyncio
async def test_bind_uses_typed_rpc_and_expected_version() -> None:
    data = FakeData()
    item = await AccountEditionIdentityStore(data).bind(
        binding_id=UUID("55555555-5555-4555-8555-555555555555"), workspace_id=WORKSPACE,
        project_id=PROJECT, account_id=ACCOUNT, account_edition_id=EDITION,
        expected_version=2, auth_user_id="owner", idempotency_key="bind-1234", trace_id="trace",
    )
    assert item["version"] == 1
    name, args = data.calls[-1]
    assert name == "bind_account_edition_v1"
    assert args["p_expected_version"] == 2
    assert args["p_account_edition_id"] == str(EDITION)


@pytest.mark.asyncio
async def test_unbind_returns_server_state_and_scope() -> None:
    data = FakeData()
    item = await AccountEditionIdentityStore(data).unbind(
        workspace_id=WORKSPACE, project_id=PROJECT, account_id=ACCOUNT,
        account_edition_id=EDITION, expected_version=2, auth_user_id="owner",
        idempotency_key="unbind-1234", trace_id="trace",
    )
    assert item and item["project_id"] == str(PROJECT)
    assert data.calls[-1][0] == "unbind_account_edition_v1"


def test_migration_is_additive_rls_scoped_and_rollback_guarded() -> None:
    migration = Path("deploy/36_account_edition_identity.sql").read_text(encoding="utf-8")
    rollback = Path("deploy/36_account_edition_identity.rollback.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS account_edition_bindings" in migration
    assert "FOREIGN KEY (account_id, workspace_id)" in migration
    assert "FOREIGN KEY (account_edition_id, workspace_id)" in migration
    assert "ENABLE ROW LEVEL SECURITY" in migration
    assert "is_active_workspace_member(workspace_id)" in migration
    assert "p_expected_version" in migration
    assert "FOR UPDATE" in migration
    assert "rollback blocked" in rollback
    assert "DROP TABLE IF EXISTS account_edition_bindings" in rollback


def test_no_legacy_account_reference_join_or_backfill() -> None:
    source = Path("ubt_os/services/account_edition_identity.py").read_text(encoding="utf-8")
    migration = Path("deploy/36_account_edition_identity.sql").read_text(encoding="utf-8")
    assert "account_reference" not in source
    assert "account_reference" not in migration
    assert "select account_reference" not in migration.lower()
    assert "insert into account_edition_bindings select" not in migration.lower()


def test_owner_gate_audit_and_fail_closed_routes_are_explicit() -> None:
    router = Path("ubt_os/api/routers/account_edition_identity.py").read_text(encoding="utf-8")
    assert "role != \"owner\"" in router
    assert "execute_audited_idempotent" in router
    assert "project_scope_unavailable" in router
    assert "account-edition-binding" in router
    assert "require_trusted_origin" in router
    assert "account-edition-binding/bind" in router
    assert "account-edition-binding/unbind" in router


class _Domain:
    def __init__(self, role: str = "owner") -> None:
        self.role = role

    async def require_workspace_role(self, **_: object) -> str:
        return self.role

    async def require_project_scope(self, **_: object) -> None:
        return None


class _Idempotency:
    def __init__(self) -> None:
        self.routes: list[str] = []

    async def execute(self, *, route: str, operation, **_: object) -> dict:
        self.routes.append(route)
        return await operation()


class _Audit:
    def __init__(self) -> None:
        self.events: list[object] = []

    async def record(self, event: object) -> None:
        self.events.append(event)


def _request(data: FakeData, role: str = "owner") -> SimpleNamespace:
    idem = _Idempotency()
    audit = _Audit()
    state = SimpleNamespace(
        domain_store=_Domain(role),
        account_edition_identity_store=AccountEditionIdentityStore(data),
        idempotency_store=idem,
        security_audit_writer=audit,
    )
    request = SimpleNamespace(app=SimpleNamespace(state=state), state=SimpleNamespace(trace_id="trace"))
    request._idempotency = idem
    request._audit = audit
    return request


@pytest.mark.asyncio
async def test_owner_bind_and_unbind_are_scoped_audited_and_use_distinct_idempotency_routes() -> None:
    data = FakeData()
    request = _request(data)
    user = AuthenticatedUser(id="owner-1", email="owner@example.com")
    body = AccountEditionBindingRequest(account_edition_id=EDITION, expected_version=1)
    bound = await bind(WORKSPACE, PROJECT, ACCOUNT, body, request, "bind-key-1", user, None)
    unbound = await unbind(WORKSPACE, PROJECT, ACCOUNT, body, request, "unbind-key-1", user, None)
    assert bound.status == "available"
    assert unbound.status == "available"
    assert request._idempotency.routes[0].endswith("/account-edition-binding/bind")
    assert request._idempotency.routes[1].endswith("/account-edition-binding/unbind")
    assert len(request._audit.events) >= 4


@pytest.mark.asyncio
async def test_non_owner_cannot_bind_or_unbind_before_store_mutation() -> None:
    request = _request(FakeData(), role="admin")
    user = AuthenticatedUser(id="admin-1", email="admin@example.com")
    body = AccountEditionBindingRequest(account_edition_id=EDITION)
    with pytest.raises(ApiProblem) as bind_error:
        await bind(WORKSPACE, PROJECT, ACCOUNT, body, request, "bind-key-2", user, None)
    with pytest.raises(ApiProblem) as unbind_error:
        await unbind(WORKSPACE, PROJECT, ACCOUNT, body, request, "unbind-key-2", user, None)
    assert bind_error.value.status_code == 403
    assert unbind_error.value.status_code == 403
    assert request._idempotency.routes == []
