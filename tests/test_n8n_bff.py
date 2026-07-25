"""Contract tests for server-side n8n dashboard integration."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.services.n8n_api import N8nApiClient
from ubt_os.services.supabase_auth import AuthenticatedUser

TRUSTED_ORIGIN = "https://app.example.com"
USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"


def _settings(**overrides: str) -> GatewaySettings:
    environ = {
        "SECURITY_STRICT_AUTH": "true",
        "NEW_API_ENABLED": "true",
        "DASHBOARD_BFF_ENABLED": "true",
        "CORS_ALLOW_ORIGINS": TRUSTED_ORIGIN,
        "SUPABASE_URL": "https://project.supabase.co",
        "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
        "SUPABASE_SERVICE_KEY": "service-role-test",
        "AGENTS_API_TOKEN": "gateway-token",
        "SESSION_COOKIE_SECURE": "true",
        "N8N_API_BASE_URL": "http://n8n.internal:5678/api/v1",
        "N8N_API_KEY": "server-n8n-key",
        "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
    }
    environ.update(overrides)
    return GatewaySettings.from_env(environ)


class FakeDashboardAuth:
    def __init__(self, user_id: str = USER_ID) -> None:
        self.user = AuthenticatedUser(id=user_id, email="owner@example.com")

    async def get_user(self, _access_token: str) -> AuthenticatedUser:
        return self.user


class FakeN8nClient:
    def __init__(self) -> None:
        self.list_calls: list[str] = []
        self.mutation_calls: list[tuple[str, bool, str]] = []

    async def list_workflows(self, *, trace_id: str) -> list[dict[str, Any]]:
        self.list_calls.append(trace_id)
        return [
            {"id": "wf-1", "name": "health-monitor", "active": True},
            {"id": "42", "name": "obsidian-sync", "active": False},
        ]

    async def set_workflow_active(
        self,
        workflow_id: str,
        *,
        active: bool,
        trace_id: str,
    ) -> None:
        self.mutation_calls.append((workflow_id, active, trace_id))


class FakeIdempotencyStore:
    def __init__(self) -> None:
        self.results: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}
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


def _client(
    *,
    n8n: FakeN8nClient | N8nApiClient | None = None,
    store: FakeIdempotencyStore | None = None,
    settings: GatewaySettings | None = None,
) -> TestClient:
    app = create_app(
        settings or _settings(),
        dashboard_auth=FakeDashboardAuth(),  # type: ignore[arg-type]
        n8n_client=n8n or FakeN8nClient(),  # type: ignore[arg-type]
        idempotency_store=store or FakeIdempotencyStore(),
    )
    return TestClient(app, base_url=TRUSTED_ORIGIN)


def _authenticate(client: TestClient) -> None:
    client.cookies.set(
        "ubt_access",
        "access-token",
        domain="app.example.com",
        path="/",
    )


def _mutation_headers() -> dict[str, str]:
    return {
        "Origin": TRUSTED_ORIGIN,
        "Idempotency-Key": "n8n-toggle-request-1",
        "X-Request-Id": "trace-n8n-mutation-1",
    }


def test_n8n_settings_are_server_side_and_optional():
    configured = _settings()
    optional = _settings(N8N_API_KEY="   ")

    assert configured.n8n.api_base_url == "http://n8n.internal:5678/api/v1"
    assert configured.n8n.api_key == "server-n8n-key"
    assert configured.n8n.configured is True
    assert optional.n8n.configured is False


def test_n8n_settings_reject_non_http_upstream_urls():
    with pytest.raises(ValueError, match="N8N_API_BASE_URL"):
        _settings(N8N_API_BASE_URL="file:///var/run/n8n.sock")


def test_n8n_workflow_list_requires_session_but_not_origin():
    n8n = FakeN8nClient()
    with _client(n8n=n8n) as client:
        denied = client.get("/api/v1/dashboard/n8n/workflows")
        _authenticate(client)
        response = client.get(
            "/api/v1/dashboard/n8n/workflows",
            headers={"X-Request-Id": "trace-n8n-list-1"},
        )

    assert denied.status_code == 401
    assert response.status_code == 200
    assert response.json() == {
        "workflows": [
            {"id": "wf-1", "name": "health-monitor", "active": True},
            {"id": "42", "name": "obsidian-sync", "active": False},
        ]
    }
    assert n8n.list_calls == ["trace-n8n-list-1"]


def test_n8n_routes_are_hidden_when_dashboard_bff_is_disabled():
    settings = _settings(DASHBOARD_BFF_ENABLED="false")
    with _client(settings=settings) as client:
        _authenticate(client)
        response = client.get("/api/v1/dashboard/n8n/workflows")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "dashboard_bff_disabled"


def test_n8n_mutation_requires_origin_and_is_idempotent():
    n8n = FakeN8nClient()
    store = FakeIdempotencyStore()
    with _client(n8n=n8n, store=store) as client:
        _authenticate(client)
        denied = client.post(
            "/api/v1/dashboard/n8n/workflows/wf-1/deactivate",
            headers={"Idempotency-Key": "n8n-toggle-request-1"},
        )
        first = client.post(
            "/api/v1/dashboard/n8n/workflows/wf-1/deactivate",
            headers=_mutation_headers(),
        )
        replay = client.post(
            "/api/v1/dashboard/n8n/workflows/wf-1/deactivate",
            headers=_mutation_headers(),
        )

    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "untrusted_origin"
    assert first.status_code == 200
    assert replay.json() == {"status": "ok"}
    assert n8n.mutation_calls == [
        ("wf-1", False, "trace-n8n-mutation-1"),
    ]
    assert store.routes[-1] == (
        f"/api/v1/dashboard/n8n/workflows/wf-1/deactivate/users/{USER_ID}"
    )


def test_n8n_mutation_rejects_unallowlisted_operation_and_invalid_id():
    n8n = FakeN8nClient()
    with _client(n8n=n8n) as client:
        _authenticate(client)
        invalid_operation = client.post(
            "/api/v1/dashboard/n8n/workflows/wf-1/delete",
            headers=_mutation_headers(),
        )
        invalid_id = client.post(
            "/api/v1/dashboard/n8n/workflows/wf$1/activate",
            headers=_mutation_headers(),
        )

    assert invalid_operation.status_code == 422
    assert invalid_id.status_code == 422
    assert n8n.mutation_calls == []


def test_n8n_endpoint_reports_missing_server_configuration_without_key_details():
    settings = _settings(N8N_API_KEY="")
    with _client(
        n8n=N8nApiClient(settings.n8n),
        settings=settings,
    ) as client:
        _authenticate(client)
        response = client.get("/api/v1/dashboard/n8n/workflows")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "n8n_not_configured"
    assert "key" not in response.json()["error"]["message"].lower()


@pytest.mark.asyncio
async def test_n8n_adapter_uses_server_key_and_filters_workflow_fields():
    captured: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "wf-1",
                            "name": "health-monitor",
                            "active": True,
                            "nodes": [{"credentials": "must-not-leak"}],
                            "settings": {"secret": "must-not-leak"},
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"id": "wf-1", "active": False})

    adapter = N8nApiClient(
        _settings().n8n,
        transport=httpx.MockTransport(handler),
    )
    workflows = await adapter.list_workflows(trace_id="trace-list-1")
    await adapter.set_workflow_active(
        "wf-1",
        active=False,
        trace_id="trace-toggle-1",
    )

    assert workflows == [
        {"id": "wf-1", "name": "health-monitor", "active": True},
    ]
    assert captured[0].url.path == "/api/v1/workflows"
    assert captured[1].url.path == "/api/v1/workflows/wf-1/deactivate"
    assert captured[0].headers["x-n8n-api-key"] == "server-n8n-key"
    assert captured[1].headers["x-n8n-api-key"] == "server-n8n-key"
    assert captured[0].headers["x-request-id"] == "trace-list-1"
    assert captured[1].headers["x-request-id"] == "trace-toggle-1"


@pytest.mark.asyncio
async def test_n8n_adapter_sanitizes_upstream_errors_and_invalid_payloads():
    async def upstream_error(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="secret n8n database failure")

    failing = N8nApiClient(
        _settings().n8n,
        transport=httpx.MockTransport(upstream_error),
    )
    with pytest.raises(ApiProblem) as error_info:
        await failing.list_workflows(trace_id="trace-error-1")

    assert error_info.value.code == "n8n_upstream_error"
    assert "secret n8n database failure" not in error_info.value.message

    async def invalid_payload(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"id": "wf-1"}]})

    invalid = N8nApiClient(
        _settings().n8n,
        transport=httpx.MockTransport(invalid_payload),
    )
    with pytest.raises(ApiProblem) as invalid_info:
        await invalid.list_workflows(trace_id="trace-invalid-1")

    assert invalid_info.value.code == "n8n_invalid_response"


def test_openapi_exposes_typed_cookie_authenticated_n8n_routes():
    schema = create_app(
        _settings(),
        dashboard_auth=FakeDashboardAuth(),  # type: ignore[arg-type]
        n8n_client=FakeN8nClient(),  # type: ignore[arg-type]
    ).openapi()

    list_operation = schema["paths"]["/api/v1/dashboard/n8n/workflows"]["get"]
    mutation = schema["paths"][
        "/api/v1/dashboard/n8n/workflows/{workflow_id}/{operation}"
    ]["post"]
    assert {"DashboardSession": []} in list_operation["security"]
    assert {"DashboardSession": []} in mutation["security"]
    operation_schema = mutation["parameters"][1]["schema"]
    assert operation_schema["$ref"].endswith("/N8nWorkflowOperation")
