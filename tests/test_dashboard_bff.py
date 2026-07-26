"""Contract tests for the allowlisted dashboard BFF compatibility proxy."""
from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.contracts import DashboardAction
from ubt_os.api.errors import ApiProblem
from ubt_os.api.legacy import DASHBOARD_ACTION_PATHS, LegacyApiClient
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.security import verify_authorization
from ubt_os.services.health import DependencyHealth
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
        "LEGACY_API_BASE_URL": "http://legacy.internal:8080",
        "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
    }
    environ.update(overrides)
    return GatewaySettings.from_env(environ)


class FakeDashboardAuth:
    def __init__(self, user_id: str = USER_ID) -> None:
        self.user = AuthenticatedUser(id=user_id, email="owner@example.com")
        self.get_user_calls: list[str] = []

    async def get_user(self, access_token: str) -> AuthenticatedUser:
        self.get_user_calls.append(access_token)
        return self.user


class FakeLegacyClient:
    def __init__(
        self,
        response: dict[str, Any] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.response = response or {"status": "ok", "job_id": "job-1"}
        self.error = error
        self.calls: list[tuple[DashboardAction, dict[str, Any], str]] = []
        self.environment_calls: list[str] = []

    async def dashboard_action(
        self,
        action: DashboardAction,
        payload: dict[str, Any],
        *,
        trace_id: str,
    ) -> dict[str, Any]:
        self.calls.append((action, payload, trace_id))
        if self.error:
            raise self.error
        return self.response

    async def dashboard_environment(self, *, trace_id: str) -> dict[str, bool]:
        self.environment_calls.append(trace_id)
        return {
            "ANTHROPIC_API_KEY": True,
            "HIGGSFIELD_API_KEY": False,
            "PUBLER_API_KEY": True,
            "ELEVENLABS_API_KEY": False,
        }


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
    auth: FakeDashboardAuth | None = None,
    legacy: FakeLegacyClient | None = None,
    idempotency: FakeIdempotencyStore | None = None,
    settings: GatewaySettings | None = None,
    health: DependencyHealth | None = None,
) -> TestClient:
    app = create_app(
        settings or _settings(),
        dependency_checker=lambda: health
        or DependencyHealth(supabase="ok", redis="ok"),
        dashboard_auth=auth or FakeDashboardAuth(),  # type: ignore[arg-type]
        legacy_client=legacy or FakeLegacyClient(),  # type: ignore[arg-type]
        idempotency_store=idempotency or FakeIdempotencyStore(),
    )
    return TestClient(app, base_url=TRUSTED_ORIGIN)


def _headers(**extra: str) -> dict[str, str]:
    return {
        "Origin": TRUSTED_ORIGIN,
        "Idempotency-Key": "dashboard-request-1",
        "X-Request-Id": "trace-dashboard-1",
        **extra,
    }


def _authenticate(client: TestClient, token: str = "access-token") -> None:
    client.cookies.set(
        "ubt_access",
        token,
        domain="app.example.com",
        path="/",
    )


def test_dashboard_action_requires_verified_session():
    auth = FakeDashboardAuth()
    legacy = FakeLegacyClient()
    with _client(auth=auth, legacy=legacy) as client:
        response = client.post(
            "/api/v1/dashboard/actions/agents-run",
            headers=_headers(),
            json={"payload": {"agent": "content_creator", "params": {}}},
        )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "session_required"
    assert auth.get_user_calls == []
    assert legacy.calls == []


def test_authenticated_user_outside_allowlist_cannot_reach_dashboard_actions():
    auth = FakeDashboardAuth("unauthorized-user")
    legacy = FakeLegacyClient()
    with _client(auth=auth, legacy=legacy) as client:
        _authenticate(client)
        response = client.post(
            "/api/v1/dashboard/actions/agents-run",
            headers=_headers(),
            json={"payload": {"agent": "content_creator", "params": {}}},
        )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "dashboard_access_denied"
    assert legacy.calls == []


def test_dashboard_health_is_cookie_authenticated_and_does_not_require_origin():
    with _client(
        health=DependencyHealth(supabase="error", redis="ok"),
    ) as client:
        denied = client.get("/api/v1/dashboard/health")
        _authenticate(client)
        response = client.get(
            "/api/v1/dashboard/health",
            headers={"X-Request-Id": "trace-health-1"},
        )

    assert denied.status_code == 401
    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "dependencies": {"supabase": "error", "redis": "ok"},
        "trace_id": "trace-health-1",
    }


def test_dashboard_environment_is_cookie_authenticated_and_allowlisted():
    legacy = FakeLegacyClient()
    with _client(legacy=legacy) as client:
        _authenticate(client)
        response = client.get(
            "/api/v1/dashboard/environment",
            headers={"X-Request-Id": "trace-environment-1"},
        )

    assert response.status_code == 200
    assert response.json() == {
        "configured": {
            "ANTHROPIC_API_KEY": True,
            "HIGGSFIELD_API_KEY": False,
            "PUBLER_API_KEY": True,
            "ELEVENLABS_API_KEY": False,
        }
    }
    assert legacy.environment_calls == ["trace-environment-1"]


def test_dashboard_action_requires_exact_trusted_origin():
    legacy = FakeLegacyClient()
    with _client(legacy=legacy) as client:
        _authenticate(client)
        missing = client.post(
            "/api/v1/dashboard/actions/agents-run",
            headers={"Idempotency-Key": "missing-origin-1"},
            json={"payload": {"agent": "content_creator", "params": {}}},
        )
        untrusted = client.post(
            "/api/v1/dashboard/actions/agents-run",
            headers=_headers(Origin="https://evil.example"),
            json={"payload": {"agent": "content_creator", "params": {}}},
        )

    assert missing.status_code == 403
    assert missing.json()["error"]["code"] == "untrusted_origin"
    assert untrusted.status_code == 403
    assert untrusted.json()["error"]["code"] == "untrusted_origin"
    assert legacy.calls == []


def test_dashboard_action_forwards_allowlisted_payload_and_trace():
    auth = FakeDashboardAuth()
    legacy = FakeLegacyClient()
    store = FakeIdempotencyStore()
    payload = {"agent": "content_creator", "params": {"topic": "organic"}}

    with _client(auth=auth, legacy=legacy, idempotency=store) as client:
        _authenticate(client)
        response = client.post(
            "/api/v1/dashboard/actions/agents-run",
            headers=_headers(),
            json={"payload": payload},
        )

    assert response.status_code == 200
    assert response.json() == {"result": {"status": "ok", "job_id": "job-1"}}
    assert auth.get_user_calls == ["access-token"]
    assert legacy.calls == [
        (DashboardAction.AGENTS_RUN, payload, "trace-dashboard-1")
    ]
    assert store.routes == [
        f"/api/v1/dashboard/actions/agents-run/users/{USER_ID}"
    ]


def test_dashboard_action_replay_does_not_repeat_legacy_side_effect():
    legacy = FakeLegacyClient()
    store = FakeIdempotencyStore()
    payload = {"video_id": "video-1", "dry_run": False}

    with _client(legacy=legacy, idempotency=store) as client:
        _authenticate(client)
        first = client.post(
            "/api/v1/dashboard/actions/video-delete",
            headers=_headers(),
            json={"payload": payload},
        )
        replay = client.post(
            "/api/v1/dashboard/actions/video-delete",
            headers=_headers(),
            json={"payload": payload},
        )

    assert first.status_code == 200
    assert replay.json() == first.json()
    assert len(legacy.calls) == 1


def test_idempotency_scope_isolated_between_dashboard_users():
    legacy = FakeLegacyClient()
    store = FakeIdempotencyStore()
    payload = {"video_id": "video-1", "dry_run": True}

    for user_id in ["user-one", "user-two"]:
        with _client(
            auth=FakeDashboardAuth(user_id),
            legacy=legacy,
            idempotency=store,
            settings=_settings(DASHBOARD_ALLOWED_USER_IDS=user_id),
        ) as client:
            _authenticate(client)
            response = client.post(
                "/api/v1/dashboard/actions/video-delete",
                headers=_headers(),
                json={"payload": payload},
            )
            assert response.status_code == 200

    assert len(legacy.calls) == 2
    assert store.routes == [
        "/api/v1/dashboard/actions/video-delete/users/user-one",
        "/api/v1/dashboard/actions/video-delete/users/user-two",
    ]


def test_arbitrary_legacy_path_is_not_routable():
    legacy = FakeLegacyClient()
    with _client(legacy=legacy) as client:
        _authenticate(client)
        response = client.post(
            "/api/v1/dashboard/actions/system-emergency-pause",
            headers=_headers(),
            json={"payload": {}},
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert legacy.calls == []


def test_dashboard_action_allowlist_matches_current_browser_operations():
    assert DASHBOARD_ACTION_PATHS == {
        DashboardAction.AGENTS_RUN: "/agents/run",
        DashboardAction.ACCOUNTS_PARSE_FILE: "/accounts/parse-file",
        DashboardAction.ACCOUNTS_DELETE_CASCADE: "/accounts/delete-cascade",
        DashboardAction.VIDEO_DELETE: "/video/delete",
        DashboardAction.VIDEO_UNIQUALIZE: "/video/uniqualize",
        DashboardAction.ORCHESTRATOR_CHAT: "/orchestrator/chat",
        DashboardAction.RUN_PIPELINE: "/run/pipeline",
        DashboardAction.RUN_NUTRA: "/run/nutra",
        DashboardAction.RUN_UBT: "/run/ubt",
        DashboardAction.TTS: "/tts",
        DashboardAction.CAPTION: "/caption",
    }


def test_dashboard_actions_are_hidden_when_bff_flag_is_off():
    settings = _settings(DASHBOARD_BFF_ENABLED="false")
    with _client(settings=settings) as client:
        _authenticate(client)
        response = client.post(
            "/api/v1/dashboard/actions/agents-run",
            headers=_headers(),
            json={"payload": {}},
        )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "dashboard_bff_disabled"


def test_dashboard_bff_requires_server_side_legacy_credentials():
    with pytest.raises(ValueError, match="legacy upstream"):
        _settings(AGENTS_API_TOKEN="", WEBHOOK_SECRET="")


def test_openapi_exposes_only_typed_cookie_authenticated_bff_action():
    schema = create_app(
        _settings(),
        dashboard_auth=FakeDashboardAuth(),  # type: ignore[arg-type]
    ).openapi()

    operation = schema["paths"]["/api/v1/dashboard/actions/{action}"]["post"]
    assert {"DashboardSession": []} in operation["security"]
    action_schema = operation["parameters"][0]["schema"]
    assert action_schema["$ref"].endswith("/DashboardAction")


@pytest.mark.asyncio
async def test_legacy_dashboard_adapter_signs_exact_body_with_server_hmac():
    secret = "server-webhook-secret"
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["request"] = request
        captured["body"] = await request.aread()
        return httpx.Response(200, json={"status": "ok"})

    adapter = LegacyApiClient(
        _settings(AGENTS_API_TOKEN="", WEBHOOK_SECRET=secret),
        transport=httpx.MockTransport(handler),
    )
    result = await adapter.dashboard_action(
        DashboardAction.VIDEO_DELETE,
        {"video_id": "video-1", "dry_run": True},
        trace_id="trace-hmac-1",
    )

    request = captured["request"]
    body = captured["body"]
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert result == {"status": "ok"}
    assert request.url.path == "/video/delete"
    assert request.headers["x-webhook-signature"] == expected
    assert request.headers["x-request-id"] == "trace-hmac-1"
    assert json.loads(body) == {"video_id": "video-1", "dry_run": True}
    assert "authorization" not in request.headers


@pytest.mark.asyncio
async def test_legacy_dashboard_adapter_uses_replay_safe_signature_after_rollout():
    secret = "server-webhook-secret"
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["request"] = request
        captured["body"] = await request.aread()
        return httpx.Response(200, json={"status": "ok"})

    settings = _settings(
        WEBHOOK_SECRET=secret,
        WEBHOOK_SIGNATURE_V2="true",
    )
    adapter = LegacyApiClient(
        settings,
        transport=httpx.MockTransport(handler),
    )
    await adapter.dashboard_action(
        DashboardAction.VIDEO_DELETE,
        {"video_id": "video-1", "dry_run": True},
        trace_id="trace-v1-hmac-1",
    )

    request = captured["request"]
    body = captured["body"]
    timestamp = int(request.headers["x-webhook-timestamp"])
    verification = verify_authorization(
        request.headers,
        body,
        settings.security,
        method="POST",
        target="/video/delete",
        now=timestamp,
    )
    assert verification.kind == "hmac-v1"
    assert request.headers["x-webhook-signature"].startswith("v1=")
    assert request.headers["x-webhook-nonce"]
    assert "authorization" not in request.headers


@pytest.mark.asyncio
async def test_legacy_dashboard_adapter_sanitizes_upstream_failure():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="secret internal database exception")

    adapter = LegacyApiClient(
        _settings(),
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(ApiProblem) as exc_info:
        await adapter.dashboard_action(
            DashboardAction.ACCOUNTS_DELETE_CASCADE,
            {"account_id": "account-1", "dry_run": True},
            trace_id="trace-upstream-1",
        )

    assert exc_info.value.status_code == 502
    assert exc_info.value.code == "legacy_upstream_error"
    assert "secret internal database exception" not in exc_info.value.message


@pytest.mark.asyncio
async def test_legacy_environment_adapter_uses_fixed_path_and_filters_keys():
    secret = "server-webhook-secret"
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["request"] = request
        return httpx.Response(
            200,
            json={
                "ANTHROPIC_API_KEY": True,
                "HIGGSFIELD_API_KEY": False,
                "PUBLER_API_KEY": 1,
                "ELEVENLABS_API_KEY": True,
                "SUPABASE_SERVICE_KEY": True,
                "UNEXPECTED_SECRET": True,
            },
        )

    adapter = LegacyApiClient(
        _settings(AGENTS_API_TOKEN="", WEBHOOK_SECRET=secret),
        transport=httpx.MockTransport(handler),
    )
    result = await adapter.dashboard_environment(trace_id="trace-env-1")

    request = captured["request"]
    expected = hmac.new(secret.encode(), b"", hashlib.sha256).hexdigest()
    assert request.method == "GET"
    assert request.url.path == "/health/env"
    assert request.headers["x-webhook-signature"] == expected
    assert result == {
        "ANTHROPIC_API_KEY": True,
        "HIGGSFIELD_API_KEY": False,
        "PUBLER_API_KEY": False,
        "ELEVENLABS_API_KEY": True,
    }
