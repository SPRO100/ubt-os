"""Security and contract tests for the dashboard BFF session boundary."""
from __future__ import annotations

import base64
import json
from typing import Any

import httpx
from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.services.supabase_auth import (
    AuthenticatedSession,
    AuthenticatedUser,
    SupabaseAuthClient,
)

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
        "LEGACY_API_BASE_URL": "http://legacy.internal:8080",
        "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
    }
    environ.update(overrides)
    return GatewaySettings.from_env(environ)


class FakeDashboardAuth:
    def __init__(self) -> None:
        self.user = AuthenticatedUser(
            id=USER_ID,
            email="owner@example.com",
        )
        self.session = AuthenticatedSession(
            access_token="access-token-secret",
            refresh_token="refresh-token-secret",
            expires_in=3600,
            user=self.user,
        )
        self.sign_in_calls: list[tuple[str, str]] = []
        self.refresh_calls: list[str] = []
        self.get_user_calls: list[str] = []
        self.sign_out_calls: list[str] = []
        self.get_user_error: ApiProblem | None = None

    async def sign_in(self, email: str, password: str) -> AuthenticatedSession:
        self.sign_in_calls.append((email, password))
        return self.session

    async def refresh(self, refresh_token: str) -> AuthenticatedSession:
        self.refresh_calls.append(refresh_token)
        return self.session

    async def get_user(self, access_token: str) -> AuthenticatedUser:
        self.get_user_calls.append(access_token)
        if self.get_user_error:
            raise self.get_user_error
        return self.user

    async def sign_out(self, access_token: str) -> None:
        self.sign_out_calls.append(access_token)


def _client(
    auth: FakeDashboardAuth | None = None,
    settings: GatewaySettings | None = None,
    domain_store: Any | None = None,
) -> TestClient:
    app = create_app(
        settings or _settings(),
        dashboard_auth=auth or FakeDashboardAuth(),
        domain_store=domain_store,
    )
    return TestClient(app, base_url=TRUSTED_ORIGIN)


def _origin_headers(origin: str = TRUSTED_ORIGIN) -> dict[str, str]:
    return {"Origin": origin}


def _login(client: TestClient) -> httpx.Response:
    return client.post(
        "/api/v1/auth/login",
        headers=_origin_headers(),
        json={"email": "owner@example.com", "password": "correct-password"},
    )


def test_login_sets_secure_httponly_cookies_without_exposing_tokens():
    auth = FakeDashboardAuth()
    with _client(auth) as client:
        response = _login(client)

    assert response.status_code == 200
    assert response.json() == {
        "authenticated": True,
        "user": {
            "id": "8b58fd08-4b75-46b9-965d-c61c4c4dce8a",
            "email": "owner@example.com",
        },
        "expires_in": 3600,
        # DOMAIN_V2 defaults off in `_settings()`, so active_context is never
        # resolved for this plain-login fixture; see
        # test_session_reports_active_context_only_when_unambiguous below.
        "active_context": None,
    }
    assert "access-token-secret" not in response.text
    assert "refresh-token-secret" not in response.text
    cookies = response.headers.get_list("set-cookie")
    assert any(
        "ubt_access=" in cookie
        and "HttpOnly" in cookie
        and "Secure" in cookie
        and "SameSite=strict" in cookie
        for cookie in cookies
    )
    assert any("ubt_refresh=" in cookie and "HttpOnly" in cookie for cookie in cookies)
    assert response.headers["access-control-allow-origin"] == TRUSTED_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"
    assert auth.sign_in_calls == [("owner@example.com", "correct-password")]


def test_dashboard_user_allowlist_is_trimmed_deduplicated_and_validated():
    settings = _settings(
        DASHBOARD_ALLOWED_USER_IDS=f" {USER_ID},second-user,{USER_ID} "
    )

    assert settings.dashboard_session.allowed_user_ids == {
        USER_ID,
        "second-user",
    }

    try:
        _settings(DASHBOARD_ALLOWED_USER_IDS="valid-user,bad user")
    except ValueError as exc:
        assert "DASHBOARD_ALLOWED_USER_IDS" in str(exc)
    else:
        raise AssertionError("invalid dashboard user ID was accepted")


def test_login_requires_exact_trusted_origin_before_credentials_are_checked():
    auth = FakeDashboardAuth()
    with _client(auth) as client:
        missing = client.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "correct-password"},
        )
        untrusted = client.post(
            "/api/v1/auth/login",
            headers=_origin_headers("https://evil.example"),
            json={"email": "owner@example.com", "password": "correct-password"},
        )

    assert missing.status_code == 403
    assert missing.json()["error"]["code"] == "untrusted_origin"
    assert untrusted.status_code == 403
    assert untrusted.json()["error"]["code"] == "untrusted_origin"
    assert auth.sign_in_calls == []


def test_login_rejects_authenticated_user_outside_server_allowlist():
    auth = FakeDashboardAuth()
    auth.user = AuthenticatedUser(
        id="unauthorized-user",
        email="intruder@example.com",
    )
    auth.session = AuthenticatedSession(
        access_token="unauthorized-access-token",
        refresh_token="unauthorized-refresh-token",
        expires_in=3600,
        user=auth.user,
    )

    with _client(auth) as client:
        response = _login(client)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "dashboard_access_denied"
    assert "intruder@example.com" not in response.text
    assert response.headers.get_list("set-cookie") == []
    assert auth.sign_out_calls == ["unauthorized-access-token"]


def test_session_is_verified_with_supabase_on_each_read():
    auth = FakeDashboardAuth()
    with _client(auth) as client:
        assert _login(client).status_code == 200
        response = client.get("/api/v1/auth/session")

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "owner@example.com"
    assert response.json()["expires_in"] is None
    assert auth.get_user_calls == ["access-token-secret"]


class FakeContextDomainStore:
    """Minimal DomainStore double exposing only the two active_context reads."""

    def __init__(
        self,
        *,
        workspaces: list[dict[str, Any]],
        projects: list[dict[str, Any]],
    ) -> None:
        self.workspaces = workspaces
        self.projects = projects

    async def list_workspaces(self, **_kwargs: Any) -> list[dict[str, Any]]:
        return self.workspaces

    async def list_active_projects(self, **_kwargs: Any) -> list[dict[str, Any]]:
        return self.projects


def test_session_reports_active_context_only_when_unambiguous():
    domain_v2_settings = _settings(DOMAIN_V2="true")

    with _client(
        FakeDashboardAuth(),
        settings=domain_v2_settings,
        domain_store=FakeContextDomainStore(
            workspaces=[{"id": "11111111-1111-4111-8111-111111111111", "status": "active"}],
            projects=[{"id": "33333333-3333-4333-8333-333333333333", "status": "active"}],
        ),
    ) as client:
        assert _login(client).status_code == 200
        resolved = client.get("/api/v1/auth/session")

    with _client(
        FakeDashboardAuth(),
        settings=domain_v2_settings,
        domain_store=FakeContextDomainStore(
            workspaces=[
                {"id": "11111111-1111-4111-8111-111111111111", "status": "active"},
                {"id": "22222222-2222-4222-8222-222222222222", "status": "active"},
            ],
            projects=[{"id": "33333333-3333-4333-8333-333333333333", "status": "active"}],
        ),
    ) as client:
        assert _login(client).status_code == 200
        ambiguous_workspace = client.get("/api/v1/auth/session")

    with _client(
        FakeDashboardAuth(),
        settings=domain_v2_settings,
        domain_store=FakeContextDomainStore(
            workspaces=[{"id": "11111111-1111-4111-8111-111111111111", "status": "active"}],
            projects=[],
        ),
    ) as client:
        assert _login(client).status_code == 200
        no_active_project = client.get("/api/v1/auth/session")

    # DOMAIN_V2 defaults off in `_settings()`; active_context must not be
    # guessed from a domain store that Phase 2 routes cannot even reach yet.
    with _client(
        FakeDashboardAuth(),
        domain_store=FakeContextDomainStore(
            workspaces=[{"id": "11111111-1111-4111-8111-111111111111", "status": "active"}],
            projects=[{"id": "33333333-3333-4333-8333-333333333333", "status": "active"}],
        ),
    ) as client:
        assert _login(client).status_code == 200
        flag_off = client.get("/api/v1/auth/session")

    assert resolved.json()["active_context"] == {
        "workspace_id": "11111111-1111-4111-8111-111111111111",
        "project_id": "33333333-3333-4333-8333-333333333333",
    }
    assert ambiguous_workspace.json()["active_context"] is None
    assert no_active_project.json()["active_context"] is None
    assert flag_off.json()["active_context"] is None


def test_missing_or_invalid_session_is_rejected():
    auth = FakeDashboardAuth()
    auth.get_user_error = ApiProblem(
        401,
        "session_invalid",
        "Dashboard session is invalid",
    )
    with _client(auth) as client:
        missing = client.get("/api/v1/auth/session")
        client.cookies.set(
            "ubt_access",
            "invalid-token",
            domain="app.example.com",
            path="/",
        )
        invalid = client.get("/api/v1/auth/session")

    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "session_required"
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "session_invalid"
    assert "invalid-token" not in invalid.text


def test_valid_session_outside_server_allowlist_cannot_reach_dashboard():
    auth = FakeDashboardAuth()
    auth.user = AuthenticatedUser(
        id="unauthorized-user",
        email="intruder@example.com",
    )
    with _client(auth) as client:
        client.cookies.set(
            "ubt_access",
            "valid-but-unauthorized-token",
            domain="app.example.com",
            path="/",
        )
        response = client.get("/api/v1/auth/session")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "dashboard_access_denied"
    assert "intruder@example.com" not in response.text
    assert auth.get_user_calls == ["valid-but-unauthorized-token"]


def test_refresh_rotates_both_cookies_without_returning_tokens():
    auth = FakeDashboardAuth()
    with _client(auth) as client:
        assert _login(client).status_code == 200
        response = client.post(
            "/api/v1/auth/refresh",
            headers=_origin_headers(),
        )

    assert response.status_code == 200
    assert response.json()["expires_in"] == 3600
    assert "access-token-secret" not in response.text
    assert "refresh-token-secret" not in response.text
    assert auth.refresh_calls == ["refresh-token-secret"]
    assert len(response.headers.get_list("set-cookie")) == 2


def test_refresh_rejects_user_removed_from_server_allowlist():
    auth = FakeDashboardAuth()
    with _client(auth) as client:
        assert _login(client).status_code == 200
        auth.user = AuthenticatedUser(
            id="removed-user",
            email="removed@example.com",
        )
        auth.session = AuthenticatedSession(
            access_token="removed-access-token",
            refresh_token="removed-refresh-token",
            expires_in=3600,
            user=auth.user,
        )
        response = client.post(
            "/api/v1/auth/refresh",
            headers=_origin_headers(),
        )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "dashboard_access_denied"
    assert "removed@example.com" not in response.text
    assert response.headers.get_list("set-cookie") == []
    assert auth.refresh_calls == ["refresh-token-secret"]
    assert auth.sign_out_calls == ["removed-access-token"]


def test_logout_revokes_provider_session_and_clears_local_cookies():
    auth = FakeDashboardAuth()
    with _client(auth) as client:
        assert _login(client).status_code == 200
        response = client.delete(
            "/api/v1/auth/session",
            headers=_origin_headers(),
        )

    assert response.status_code == 204
    assert response.content == b""
    assert auth.sign_out_calls == ["access-token-secret"]
    cookies = response.headers.get_list("set-cookie")
    assert len(cookies) == 2
    assert all("Max-Age=0" in cookie for cookie in cookies)


def test_bff_routes_are_hidden_when_feature_flag_is_off():
    settings = _settings(DASHBOARD_BFF_ENABLED="false")
    with _client(settings=settings) as client:
        response = _login(client)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "dashboard_bff_disabled"


def test_openapi_marks_verified_session_route_with_cookie_security():
    app = create_app(
        _settings(),
        dashboard_auth=FakeDashboardAuth(),
    )
    schema = app.openapi()

    assert "/api/v1/auth/login" in schema["paths"]
    assert "/api/v1/auth/refresh" in schema["paths"]
    assert "/api/v1/auth/session" in schema["paths"]
    assert "DashboardSession" in schema["components"]["securitySchemes"]
    session_security = schema["paths"]["/api/v1/auth/session"]["get"]["security"]
    assert {"DashboardSession": []} in session_security


def test_bff_settings_fail_closed_without_safe_cookie_and_origin_configuration():
    base = {
        "NEW_API_ENABLED": "true",
        "DASHBOARD_BFF_ENABLED": "true",
        "SECURITY_STRICT_AUTH": "true",
        "SUPABASE_URL": "https://project.supabase.co",
        "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
        "SUPABASE_SERVICE_KEY": "service-role-test",
        "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
    }

    for overrides, message in [
        ({}, "CORS_ALLOW_ORIGINS"),
        ({"CORS_ALLOW_ORIGINS": "*"}, "CORS_ALLOW_ORIGINS"),
        (
            {
                "CORS_ALLOW_ORIGINS": TRUSTED_ORIGIN,
                "SESSION_COOKIE_SECURE": "false",
            },
            "SESSION_COOKIE_SECURE",
        ),
        (
            {
                "CORS_ALLOW_ORIGINS": TRUSTED_ORIGIN,
                "SUPABASE_URL": "http://project.supabase.co",
            },
            "HTTPS SUPABASE_URL",
        ),
        (
            {"CORS_ALLOW_ORIGINS": "http://app.example.com"},
            "HTTPS browser origins",
        ),
        (
            {"CORS_ALLOW_ORIGINS": "https://app.example.com/path"},
            "HTTPS browser origins",
        ),
        (
            {
                "CORS_ALLOW_ORIGINS": TRUSTED_ORIGIN,
                "DASHBOARD_ALLOWED_USER_IDS": "",
            },
            "DASHBOARD_ALLOWED_USER_IDS",
        ),
    ]:
        try:
            GatewaySettings.from_env({**base, **overrides})
        except ValueError as exc:
            assert message in str(exc)
        else:
            raise AssertionError("unsafe BFF settings were accepted")


def test_secret_supabase_key_is_rejected_for_dashboard_auth():
    payload = base64.urlsafe_b64encode(
        json.dumps({"role": "service_role"}).encode()
    ).decode().rstrip("=")
    for key in ["sb_secret_do-not-use", f"e30.{payload}.signature"]:
        try:
            _settings(SUPABASE_PUBLISHABLE_KEY=key)
        except ValueError as exc:
            assert "must not be a secret key" in str(exc)
        else:
            raise AssertionError("secret Supabase key was accepted")


async def _mock_request_body(request: httpx.Request) -> dict[str, Any]:
    return json.loads((await request.aread()).decode())


async def test_supabase_adapter_uses_publishable_key_and_password_grant():
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["request"] = request
        captured["body"] = await _mock_request_body(request)
        return httpx.Response(
            200,
            json={
                "access_token": "access",
                "refresh_token": "refresh",
                "expires_in": 3600,
                "user": {
                    "id": "8b58fd08-4b75-46b9-965d-c61c4c4dce8a",
                    "email": "owner@example.com",
                },
            },
        )

    adapter = SupabaseAuthClient(
        _settings().dashboard_session,
        transport=httpx.MockTransport(handler),
    )
    result = await adapter.sign_in("owner@example.com", "correct-password")

    request = captured["request"]
    assert request.url.path == "/auth/v1/token"
    assert request.url.params["grant_type"] == "password"
    assert request.headers["apikey"] == "sb_publishable_test"
    assert "authorization" not in request.headers
    assert captured["body"] == {
        "email": "owner@example.com",
        "password": "correct-password",
    }
    assert result.user.email == "owner@example.com"


async def test_supabase_adapter_verifies_access_token_with_auth_server():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/auth/v1/user"
        assert request.headers["authorization"] == "Bearer access-token"
        return httpx.Response(
            200,
            json={
                "id": "8b58fd08-4b75-46b9-965d-c61c4c4dce8a",
                "email": "owner@example.com",
            },
        )

    adapter = SupabaseAuthClient(
        _settings().dashboard_session,
        transport=httpx.MockTransport(handler),
    )
    user = await adapter.get_user("access-token")

    assert user.email == "owner@example.com"


async def test_supabase_adapter_sanitizes_invalid_credentials():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={"message": "user owner@example.com does not exist"},
        )

    adapter = SupabaseAuthClient(
        _settings().dashboard_session,
        transport=httpx.MockTransport(handler),
    )
    try:
        await adapter.sign_in("owner@example.com", "wrong-password")
    except ApiProblem as exc:
        assert exc.status_code == 401
        assert exc.code == "invalid_credentials"
        assert "owner@example.com" not in exc.message
    else:
        raise AssertionError("invalid credentials were accepted")


async def test_supabase_adapter_sanitizes_provider_failure():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503,
            text="database host and internal stack trace",
        )

    adapter = SupabaseAuthClient(
        _settings().dashboard_session,
        transport=httpx.MockTransport(handler),
    )
    try:
        await adapter.sign_in("owner@example.com", "correct-password")
    except ApiProblem as exc:
        assert exc.status_code == 503
        assert exc.code == "auth_provider_unavailable"
        assert "database host" not in exc.message
    else:
        raise AssertionError("provider failure was accepted")


async def test_supabase_signout_is_locally_resilient_to_provider_outage():
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("private upstream address", request=request)

    adapter = SupabaseAuthClient(
        _settings().dashboard_session,
        transport=httpx.MockTransport(handler),
    )

    await adapter.sign_out("access-token-secret")
