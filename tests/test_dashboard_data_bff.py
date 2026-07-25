"""Read-only dashboard data BFF contract and adapter tests."""
from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.services.supabase_auth import AuthenticatedUser
from ubt_os.services.supabase_data import QueryParams, SupabaseDataClient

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
        "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
        "AGENTS_API_TOKEN": "gateway-token",
        "SESSION_COOKIE_SECURE": "true",
    }
    environ.update(overrides)
    return GatewaySettings.from_env(environ)


class FakeDashboardAuth:
    async def get_user(self, _access_token: str) -> AuthenticatedUser:
        return AuthenticatedUser(id=USER_ID, email="owner@example.com")


class FakeSupabaseDataClient:
    def __init__(self) -> None:
        self.count_calls: list[tuple[str, QueryParams, str]] = []
        self.row_calls: list[tuple[str, QueryParams, str]] = []
        self.sum_calls: list[tuple[str, str, str]] = []

    async def count(
        self,
        table: str,
        params: QueryParams,
        *,
        trace_id: str,
    ) -> int:
        self.count_calls.append((table, params, trace_id))
        return 17

    async def rows(
        self,
        table: str,
        params: QueryParams,
        *,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        self.row_calls.append((table, params, trace_id))
        return [
            {
                "id": "row-1",
                "name": "Project",
                "platform": "tiktok",
                "project_id": "project-1",
                "secret_provider_payload": "must-not-leak",
            }
        ]

    async def sum_decimal(
        self,
        table: str,
        column: str,
        *,
        trace_id: str,
    ) -> float:
        self.sum_calls.append((table, column, trace_id))
        return 123.45


def _client(data: FakeSupabaseDataClient | SupabaseDataClient) -> TestClient:
    app = create_app(
        _settings(),
        dashboard_auth=FakeDashboardAuth(),  # type: ignore[arg-type]
        supabase_data_client=data,  # type: ignore[arg-type]
    )
    return TestClient(app, base_url=TRUSTED_ORIGIN)


def _authenticate(client: TestClient) -> None:
    client.cookies.set(
        "ubt_access",
        "access-token",
        domain="app.example.com",
        path="/",
    )


def test_strict_dashboard_bff_requires_server_data_credentials():
    with pytest.raises(ValueError, match="SUPABASE_SERVICE_KEY"):
        _settings(SUPABASE_SERVICE_KEY="")
    with pytest.raises(ValueError, match="must differ"):
        _settings(SUPABASE_SERVICE_KEY="sb_publishable_test")


def test_count_contract_covers_every_current_dashboard_metric():
    data = FakeSupabaseDataClient()
    expected = {
        "accounts": ("accounts", []),
        "videos": ("videos", []),
        "revenue-events": ("revenue_events", []),
        "kb-current": ("kb_entries", [("is_current", "eq.true")]),
        "strategy-briefs": ("strategy_briefs", []),
        "accounts-tiktok": ("accounts", [("platform", "eq.tiktok")]),
        "accounts-facebook": ("accounts", [("platform", "eq.facebook")]),
        "accounts-instagram": ("accounts", [("platform", "eq.instagram")]),
        "accounts-pinterest": ("accounts", [("platform", "eq.pinterest")]),
        "videos-original": ("videos", [("parent_video_id", "is.null")]),
    }

    with _client(data) as client:
        _authenticate(client)
        for metric in expected:
            response = client.get(
                f"/api/v1/dashboard/data/counts/{metric}",
                headers={"X-Request-Id": f"trace-{metric}"},
            )
            assert response.status_code == 200
            assert response.json() == {"count": 17}

    assert data.count_calls == [
        (table, params, f"trace-{metric}")
        for metric, (table, params) in expected.items()
    ]


def test_fixed_row_contracts_use_only_server_selected_queries():
    data = FakeSupabaseDataClient()
    expected = {
        "kb-current-catalog": "kb_entries",
        "videos-original-recent": "videos",
        "content-plans-recent": "content_plans",
        "accounts-project-map": "accounts",
        "project-options": "vertical_configs",
        "projects": "vertical_configs",
        "platform-engagement": "v_platform_engagement",
        "post-metrics-recent": "v_post_metrics_latest",
        "revenue-net": "revenue_events",
        "accounts-recent": "accounts",
    }

    with _client(data) as client:
        _authenticate(client)
        for view in expected:
            response = client.get(
                f"/api/v1/dashboard/data/rows/{view}",
                headers={"X-Request-Id": f"trace-{view}"},
            )
            assert response.status_code == 200
            assert "secret_provider_payload" not in response.text

    assert [
        (table, trace_id)
        for table, _params, trace_id in data.row_calls
    ] == [
        (table, f"trace-{view}")
        for view, table in expected.items()
    ]


def test_dynamic_row_contracts_validate_and_build_fixed_filters():
    data = FakeSupabaseDataClient()
    headers = {"X-Request-Id": "trace-dynamic"}
    with _client(data) as client:
        _authenticate(client)
        accounts = client.get(
            "/api/v1/dashboard/data/rows/accounts-by-project",
            params={"project_id": "project-1"},
            headers=headers,
        )
        videos = client.get(
            "/api/v1/dashboard/data/rows/videos-by-accounts",
            params=[
                ("account_id", "tiktok_us_001"),
                ("account_id", "instagram_us_002"),
            ],
            headers=headers,
        )
        knowledge = client.get(
            "/api/v1/dashboard/data/rows/kb-by-vertical",
            params={"vertical": "nutra"},
            headers=headers,
        )
        recent = client.get(
            "/api/v1/dashboard/data/rows/kb-recent",
            headers=headers,
        )
        chat = client.get(
            "/api/v1/dashboard/data/rows/chat-by-project",
            params={"project_id": "project-1"},
            headers=headers,
        )

    assert all(
        response.status_code == 200
        for response in [accounts, videos, knowledge, recent, chat]
    )
    assert data.row_calls == [
        (
            "accounts",
            [
                ("select", "id,platform,status"),
                ("project_id", "eq.project-1"),
                ("order", "created_at.asc"),
            ],
            "trace-dynamic",
        ),
        (
            "videos",
            [
                (
                    "select",
                    "id,status,storage_url,duration_sec,account_id,"
                    "parent_video_id,expires_at,created_at",
                ),
                (
                    "account_id",
                    'in.("tiktok_us_001","instagram_us_002")',
                ),
                ("order", "created_at.desc"),
                ("limit", "200"),
            ],
            "trace-dynamic",
        ),
        (
            "kb_entries",
            [
                ("select", "entry_key,title,category,vertical"),
                ("is_current", "eq.true"),
                ("vertical", "eq.nutra"),
                ("order", "category.asc,entry_key.asc"),
                ("limit", "100"),
            ],
            "trace-dynamic",
        ),
        (
            "kb_entries",
            [
                ("select", "entry_key,title,category,vertical"),
                ("is_current", "eq.true"),
                ("order", "created_at.desc"),
                ("limit", "30"),
            ],
            "trace-dynamic",
        ),
        (
            "chat_messages",
            [
                ("select", "role,content,created_at"),
                ("vertical_id", "eq.project-1"),
                ("order", "created_at.asc"),
                ("limit", "30"),
            ],
            "trace-dynamic",
        ),
    ]


def test_row_contract_rejects_arbitrary_or_malformed_queries_before_upstream():
    data = FakeSupabaseDataClient()
    with _client(data) as client:
        _authenticate(client)
        arbitrary = client.get(
            "/api/v1/dashboard/data/rows/private-secrets",
        )
        missing_scope = client.get(
            "/api/v1/dashboard/data/rows/accounts-by-project",
        )
        injected = client.get(
            "/api/v1/dashboard/data/rows/chat-by-project",
            params={"project_id": "project-1&select=*"},
        )
        extra_scope = client.get(
            "/api/v1/dashboard/data/rows/projects",
            params={"project_id": "project-1"},
        )
        duplicate_accounts = client.get(
            "/api/v1/dashboard/data/rows/videos-by-accounts",
            params=[
                ("account_id", "account-1"),
                ("account_id", "account-1"),
            ],
        )

    assert arbitrary.status_code == 422
    for response in [
        missing_scope,
        injected,
        extra_scope,
        duplicate_accounts,
    ]:
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "dashboard_data_query_invalid"
    assert data.row_calls == []


def test_data_reads_require_allowed_verified_session():
    data = FakeSupabaseDataClient()
    with _client(data) as client:
        response = client.get("/api/v1/dashboard/data/counts/accounts")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "session_required"
    assert data.count_calls == []


def test_sum_contract_is_closed_to_current_revenue_metric():
    data = FakeSupabaseDataClient()
    with _client(data) as client:
        _authenticate(client)
        response = client.get(
            "/api/v1/dashboard/data/sums/revenue-net",
            headers={"X-Request-Id": "trace-revenue-sum"},
        )
        invalid = client.get("/api/v1/dashboard/data/sums/arbitrary")

    assert response.status_code == 200
    assert response.json() == {"total": 123.45}
    assert invalid.status_code == 422
    assert data.sum_calls == [
        ("revenue_events", "net_amount", "trace-revenue-sum"),
    ]


@pytest.mark.asyncio
async def test_supabase_data_adapter_uses_service_role_only_server_side():
    captured: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if request.headers.get("prefer") == "count=exact":
            return httpx.Response(
                206,
                headers={"Content-Range": "0-0/42"},
                json=[{"id": "row-1"}],
            )
        return httpx.Response(
            200,
            json=[{"net_amount": "10.25"}, {"net_amount": 2}, {"net_amount": None}],
        )

    adapter = SupabaseDataClient(
        _settings().supabase_data,
        transport=httpx.MockTransport(handler),
    )
    count = await adapter.count(
        "accounts",
        [("platform", "eq.tiktok")],
        trace_id="trace-count-1",
    )
    total = await adapter.sum_decimal(
        "revenue_events",
        "net_amount",
        trace_id="trace-sum-1",
    )

    assert count == 42
    assert total == 12.25
    assert captured[0].url.path == "/rest/v1/accounts"
    assert captured[0].url.params["select"] == "id"
    assert captured[0].url.params["platform"] == "eq.tiktok"
    assert captured[1].url.path == "/rest/v1/revenue_events"
    assert captured[1].url.params["select"] == "net_amount"
    for request in captured:
        assert request.headers["apikey"] == "service-role-test"
        assert request.headers["authorization"] == "Bearer service-role-test"
        assert "sb_publishable_test" not in str(request.headers)


@pytest.mark.asyncio
async def test_supabase_data_adapter_sanitizes_failures_and_bounds_responses():
    async def upstream_error(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="secret database host and stack")

    failing = SupabaseDataClient(
        _settings().supabase_data,
        transport=httpx.MockTransport(upstream_error),
    )
    with pytest.raises(ApiProblem) as error_info:
        await failing.rows(
            "accounts",
            [("select", "id")],
            trace_id="trace-error-1",
        )
    error = error_info.value
    assert getattr(error, "code", None) == "dashboard_data_upstream_error"
    assert "secret database host" not in str(error)

    async def oversized(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[{"id": "x" * 100}])

    limited_settings = _settings(
        SUPABASE_DATA_MAX_RESPONSE_BYTES="10",
    ).supabase_data
    limited = SupabaseDataClient(
        limited_settings,
        transport=httpx.MockTransport(oversized),
    )
    with pytest.raises(ApiProblem) as size_info:
        await limited.rows(
            "accounts",
            [("select", "id")],
            trace_id="trace-size-1",
        )
    assert getattr(size_info.value, "code", None) == (
        "dashboard_data_response_too_large"
    )
