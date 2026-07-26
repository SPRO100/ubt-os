"""Dashboard data mutation contracts and server-side adapter tests."""
from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.services.security_audit import SecurityAuditEvent
from ubt_os.services.supabase_auth import AuthenticatedUser
from ubt_os.services.supabase_data import QueryParams, SupabaseDataClient

TRUSTED_ORIGIN = "https://app.example.com"
USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"


def _settings() -> GatewaySettings:
    return GatewaySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "true",
            "NEW_API_ENABLED": "true",
            "DASHBOARD_BFF_ENABLED": "true",
            "CORS_ALLOW_ORIGINS": TRUSTED_ORIGIN,
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
            "SUPABASE_SERVICE_KEY": "service-role-test",
            "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
            "AGENTS_API_TOKEN": "gateway-token",
            "SESSION_COOKIE_SECURE": "true",
        }
    )


class FakeDashboardAuth:
    async def get_user(self, _access_token: str) -> AuthenticatedUser:
        return AuthenticatedUser(id=USER_ID, email="owner@example.com")


class FakeIdempotencyStore:
    def __init__(self) -> None:
        self.results: dict[
            tuple[str, str],
            tuple[dict[str, Any], dict[str, Any]],
        ] = {}
        self.routes: list[str] = []

    async def execute(
        self,
        *,
        route: str,
        key: str,
        payload: dict[str, Any],
        operation: Callable[[], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        self.routes.append(route)
        cache_key = (route, key)
        if cache_key in self.results:
            original, result = self.results[cache_key]
            if original != payload:
                raise ApiProblem(
                    409,
                    "idempotency_conflict",
                    "Idempotency-Key was already used with a different request",
                )
            return result
        result = await operation()
        self.results[cache_key] = (payload, result)
        return result


class FakeSupabaseDataClient:
    def __init__(self) -> None:
        self.inserts: list[tuple[str, Any, str, bool]] = []
        self.patches: list[
            tuple[str, QueryParams, dict[str, Any], str]
        ] = []
        self.deletes: list[tuple[str, QueryParams, str]] = []

    async def insert_rows(
        self,
        table: str,
        rows: dict[str, Any] | list[dict[str, Any]],
        *,
        trace_id: str,
        ignore_duplicates: bool = False,
        on_conflict: str | None = None,
    ) -> None:
        assert on_conflict is None
        self.inserts.append((table, rows, trace_id, ignore_duplicates))

    async def patch_rows(
        self,
        table: str,
        params: QueryParams,
        body: dict[str, Any],
        *,
        trace_id: str,
    ) -> None:
        self.patches.append((table, params, body, trace_id))

    async def delete_rows(
        self,
        table: str,
        params: QueryParams,
        *,
        trace_id: str,
    ) -> None:
        self.deletes.append((table, params, trace_id))


class FakeSecurityAuditWriter:
    def __init__(self) -> None:
        self.events: list[SecurityAuditEvent] = []

    async def record(self, event: SecurityAuditEvent) -> None:
        self.events.append(event)


def _client(
    data: FakeSupabaseDataClient | SupabaseDataClient,
    store: FakeIdempotencyStore | None = None,
    audit: FakeSecurityAuditWriter | None = None,
) -> TestClient:
    app = create_app(
        _settings(),
        dashboard_auth=FakeDashboardAuth(),  # type: ignore[arg-type]
        supabase_data_client=data,  # type: ignore[arg-type]
        idempotency_store=store or FakeIdempotencyStore(),
        security_audit_writer=audit,
    )
    return TestClient(app, base_url=TRUSTED_ORIGIN)


def _authenticate(client: TestClient) -> None:
    client.cookies.set(
        "ubt_access",
        "access-token",
        domain="app.example.com",
        path="/",
    )


def _headers(key: str = "dashboard-mutation-1") -> dict[str, str]:
    return {
        "Origin": TRUSTED_ORIGIN,
        "Idempotency-Key": key,
        "X-Request-Id": "trace-mutation-1",
    }


def test_typed_account_and_project_mutations_use_fixed_server_writes():
    data = FakeSupabaseDataClient()
    store = FakeIdempotencyStore()
    with _client(data, store) as client:
        _authenticate(client)
        account = {
            "id": "creator@example.com",
            "platform": "tiktok",
            "status": "new",
            "proxy": "mobile:pool:us",
            "geo": "US",
            "account_type": "aged",
        }
        create = client.post(
            "/api/v1/dashboard/data/accounts",
            headers=_headers("account-create-1"),
            json=account,
        )
        imported = client.post(
            "/api/v1/dashboard/data/accounts/import",
            headers=_headers("account-import-1"),
            json={
                "accounts": [
                    account,
                    {
                        "id": "creator-2",
                        "platform": "facebook",
                        "status": "new",
                    },
                ]
            },
        )
        assigned = client.patch(
            "/api/v1/dashboard/data/accounts/assignment",
            headers=_headers("account-assign-1"),
            json={
                "account_ids": ["creator@example.com", "creator@example.com"],
                "project_id": "betting_ru",
            },
        )
        account_deleted = client.delete(
            "/api/v1/dashboard/data/accounts/creator%40example.com",
            headers=_headers("account-delete-1"),
        )
        project_created = client.post(
            "/api/v1/dashboard/data/projects",
            headers=_headers("project-create-1"),
            json={"name": "Новый проект", "category": "affiliate"},
        )
        project_renamed = client.patch(
            "/api/v1/dashboard/data/projects/betting_ru",
            headers=_headers("project-rename-1"),
            json={"name": "Новое имя"},
        )
        project_deleted = client.delete(
            "/api/v1/dashboard/data/projects/betting_ru",
            headers=_headers("project-delete-1"),
        )

    assert [response.status_code for response in [
        create,
        imported,
        assigned,
        account_deleted,
        project_created,
        project_renamed,
        project_deleted,
    ]] == [200] * 7
    expected_project_id = "project_" + hashlib.sha256(
        f"{USER_ID}\0project-create-1".encode()
    ).hexdigest()[:20]
    assert project_created.json() == {
        "status": "ok",
        "submitted": 1,
        "resource_id": expected_project_id,
    }
    assert data.inserts == [
        ("accounts", account, "trace-mutation-1", False),
        (
            "accounts",
            [
                account,
                {
                    "id": "creator-2",
                    "platform": "facebook",
                    "status": "new",
                },
            ],
            "trace-mutation-1",
            True,
        ),
        (
            "vertical_configs",
            {
                "id": expected_project_id,
                "name": "Новый проект",
                "category": "affiliate",
                "config_yaml": {},
            },
            "trace-mutation-1",
            True,
        ),
    ]
    assert data.patches == [
        (
            "accounts",
            [("id", 'in.("creator@example.com")')],
            {"project_id": "betting_ru"},
            "trace-mutation-1",
        ),
        (
            "vertical_configs",
            [("id", "eq.betting_ru")],
            {"name": "Новое имя"},
            "trace-mutation-1",
        ),
    ]
    assert data.deletes == [
        (
            "accounts",
            [("id", "eq.creator@example.com")],
            "trace-mutation-1",
        ),
        (
            "vertical_configs",
            [("id", "eq.betting_ru")],
            "trace-mutation-1",
        ),
    ]
    assert all(f"/users/{USER_ID}" in route for route in store.routes)


def test_privileged_mutation_records_sanitized_intent_and_success():
    data = FakeSupabaseDataClient()
    audit = FakeSecurityAuditWriter()
    with _client(data, audit=audit) as client:
        _authenticate(client)
        response = client.post(
            "/api/v1/dashboard/data/accounts",
            headers=_headers("audited-account-create-1"),
            json={
                "id": "creator@example.com",
                "platform": "tiktok",
                "status": "new",
            },
        )

    assert response.status_code == 200
    assert [event.outcome for event in audit.events] == [
        "requested",
        "succeeded",
    ]
    assert {event.event_type for event in audit.events} == {
        "dashboard.account-create"
    }
    assert all(event.actor_id == USER_ID for event in audit.events)
    assert all(event.trace_id == "trace-mutation-1" for event in audit.events)
    assert all(
        "audited-account-create-1" not in str(event.as_row())
        for event in audit.events
    )
    assert all(
        "creator@example.com" not in str(event.as_row())
        for event in audit.events
    )


def test_mutation_replay_is_cached_and_conflicting_payload_is_rejected():
    data = FakeSupabaseDataClient()
    store = FakeIdempotencyStore()
    with _client(data, store) as client:
        _authenticate(client)
        first = client.post(
            "/api/v1/dashboard/data/accounts",
            headers=_headers("stable-retry-key"),
            json={"id": "account-1", "platform": "instagram"},
        )
        replay = client.post(
            "/api/v1/dashboard/data/accounts",
            headers=_headers("stable-retry-key"),
            json={"id": "account-1", "platform": "instagram"},
        )
        conflict = client.post(
            "/api/v1/dashboard/data/accounts",
            headers=_headers("stable-retry-key"),
            json={"id": "account-2", "platform": "instagram"},
        )

    assert first.status_code == 200
    assert replay.json() == first.json()
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"
    assert len(data.inserts) == 1


def test_mutations_require_session_origin_key_and_strict_payloads():
    data = FakeSupabaseDataClient()
    with _client(data) as client:
        missing_session = client.post(
            "/api/v1/dashboard/data/accounts",
            headers=_headers(),
            json={"id": "account-1", "platform": "tiktok"},
        )
        _authenticate(client)
        missing_origin = client.post(
            "/api/v1/dashboard/data/accounts",
            headers={"Idempotency-Key": "missing-origin-1"},
            json={"id": "account-1", "platform": "tiktok"},
        )
        missing_key = client.post(
            "/api/v1/dashboard/data/accounts",
            headers={"Origin": TRUSTED_ORIGIN},
            json={"id": "account-1", "platform": "tiktok"},
        )
        extra_field = client.post(
            "/api/v1/dashboard/data/accounts",
            headers=_headers("extra-field-1"),
            json={
                "id": "account-1",
                "platform": "tiktok",
                "password": "must-not-be-accepted",
            },
        )
        unsafe_id = client.post(
            "/api/v1/dashboard/data/accounts",
            headers=_headers("unsafe-id-1"),
            json={"id": 'one","two', "platform": "tiktok"},
        )
        oversized = client.post(
            "/api/v1/dashboard/data/accounts/import",
            headers=_headers("oversized-batch-1"),
            json={
                "accounts": [
                    {"id": f"account-{index}", "platform": "tiktok"}
                    for index in range(501)
                ]
            },
        )

    assert missing_session.status_code == 401
    assert missing_origin.status_code == 403
    for response in [missing_key, extra_field, unsafe_id, oversized]:
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"
    assert data.inserts == []
    assert data.patches == []
    assert data.deletes == []


@pytest.mark.asyncio
async def test_supabase_mutation_adapter_uses_service_role_and_fixed_preferences():
    captured: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(204)

    adapter = SupabaseDataClient(
        _settings().supabase_data,
        transport=httpx.MockTransport(handler),
    )
    await adapter.insert_rows(
        "accounts",
        [{"id": "one", "platform": "tiktok"}],
        trace_id="trace-insert",
        ignore_duplicates=True,
        on_conflict="id",
    )
    await adapter.patch_rows(
        "accounts",
        [("id", 'in.("one","two")')],
        {"project_id": "project-1"},
        trace_id="trace-patch",
    )
    await adapter.delete_rows(
        "vertical_configs",
        [("id", "eq.project-1")],
        trace_id="trace-delete",
    )

    assert [request.method for request in captured] == ["POST", "PATCH", "DELETE"]
    assert [request.url.path for request in captured] == [
        "/rest/v1/accounts",
        "/rest/v1/accounts",
        "/rest/v1/vertical_configs",
    ]
    assert captured[0].headers["prefer"] == (
        "return=minimal,resolution=ignore-duplicates"
    )
    assert captured[0].url.params["on_conflict"] == "id"
    assert captured[1].url.params["id"] == 'in.("one","two")'
    assert captured[2].url.params["id"] == "eq.project-1"
    assert captured[0].content == b'[{"id":"one","platform":"tiktok"}]'
    assert captured[1].content == b'{"project_id":"project-1"}'
    for request in captured:
        assert request.headers["apikey"] == "service-role-test"
        assert request.headers["authorization"] == "Bearer service-role-test"
        assert request.headers["x-request-id"].startswith("trace-")


@pytest.mark.asyncio
async def test_supabase_mutation_errors_are_sanitized():
    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409,
            text='duplicate key exposes "service-role-test" and row details',
        )

    adapter = SupabaseDataClient(
        _settings().supabase_data,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ApiProblem) as raised:
        await adapter.insert_rows(
            "accounts",
            {"id": "one", "platform": "tiktok"},
            trace_id="trace-conflict",
        )

    assert raised.value.status_code == 409
    assert raised.value.code == "dashboard_data_conflict"
    assert "service-role-test" not in raised.value.message
