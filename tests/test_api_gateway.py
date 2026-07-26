"""Contract tests for the feature-flagged FastAPI v1 gateway."""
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
from ubt_os.api.contracts import OrchestratorChatRequest
from ubt_os.api.errors import ApiProblem
from ubt_os.api.legacy import LegacyApiClient
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.security import signed_webhook_headers
from ubt_os.services.health import DependencyHealth, check_dependencies
from ubt_os.services.webhook_replay import WebhookReplayUnavailable


def _settings(**overrides: str) -> GatewaySettings:
    environ = {
        "SECURITY_STRICT_AUTH": "true",
        "NEW_API_ENABLED": "true",
        "AGENTS_API_TOKEN": "gateway-token",
        "CORS_ALLOW_ORIGINS": "https://app.example.com",
        "MAX_REQUEST_BODY_BYTES": "4096",
        "LEGACY_API_BASE_URL": "http://legacy.internal:8080",
    }
    environ.update(overrides)
    return GatewaySettings.from_env(environ)


class FakeLegacyClient:
    def __init__(self, response: dict[str, Any] | None = None, error: Exception | None = None) -> None:
        self.response = response or {
            "reply": "ok",
            "vertical_id": "project-1",
            "agent_suggestions": [],
            "quick_links": [],
            "learnings_saved": [],
            "run_action": None,
        }
        self.error = error
        self.calls: list[tuple[OrchestratorChatRequest, str]] = []

    async def orchestrator_chat(
        self,
        request: OrchestratorChatRequest,
        *,
        trace_id: str,
    ) -> dict[str, Any]:
        self.calls.append((request, trace_id))
        if self.error:
            raise self.error
        return self.response


class FakeIdempotencyStore:
    def __init__(self) -> None:
        self.results: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}

    async def execute(
        self,
        *,
        route: str,
        key: str,
        payload: dict[str, Any],
        operation: Callable[[], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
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


class FakeWebhookReplayStore:
    def __init__(self, *, unavailable: bool = False) -> None:
        self.keys: set[str] = set()
        self.unavailable = unavailable

    async def reserve(self, key: str, ttl_seconds: int) -> bool:
        if self.unavailable:
            raise WebhookReplayUnavailable(
                "Webhook replay store is unavailable"
            )
        if key in self.keys:
            return False
        self.keys.add(key)
        return True


def _client(
    settings: GatewaySettings | None = None,
    *,
    health: DependencyHealth | None = None,
    legacy: FakeLegacyClient | None = None,
    idempotency: FakeIdempotencyStore | None = None,
    webhook_replay: FakeWebhookReplayStore | None = None,
    raise_server_exceptions: bool = True,
) -> TestClient:
    result = health or DependencyHealth(supabase="ok", redis="ok")
    app = create_app(
        settings or _settings(),
        dependency_checker=lambda: result,
        legacy_client=legacy or FakeLegacyClient(),  # type: ignore[arg-type]
        idempotency_store=idempotency or FakeIdempotencyStore(),
        webhook_replay_store=webhook_replay or FakeWebhookReplayStore(),
    )
    return TestClient(app, raise_server_exceptions=raise_server_exceptions)


def _bearer_headers(**extra: str) -> dict[str, str]:
    return {
        "Authorization": "Bearer gateway-token",
        "Idempotency-Key": "request-key-1",
        **extra,
    }


def test_public_liveness_is_minimal_and_has_security_headers():
    with _client() as client:
        response = client.get(
            "/api/v1/health/live",
            headers={"X-Request-Id": "trace-live-1"},
        )

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-request-id"] == "trace-live-1"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["permissions-policy"].startswith("camera=()")
    assert response.headers["content-security-policy"].startswith(
        "default-src 'none'"
    )
    assert "strict-transport-security" not in response.headers
    assert response.headers["cache-control"] == "no-store"


def test_hsts_header_is_emitted_only_after_the_tls_flag_is_enabled():
    settings = _settings(TLS_HSTS_ENABLED="true")
    with _client(settings) as client:
        response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.headers["strict-transport-security"] == "max-age=31536000"


def test_protected_endpoint_requires_authentication():
    with _client() as client:
        response = client.get("/api/v1/system/info")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
    assert response.json()["error"]["trace_id"]
    assert response.headers["www-authenticate"] == "Bearer"


def test_disabled_api_is_hidden_before_authentication():
    settings = _settings(NEW_API_ENABLED="false")
    with _client(settings) as client:
        response = client.get("/api/v1/system/info")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "api_disabled"


def test_authenticated_system_info_reports_rollout_state():
    with _client() as client:
        response = client.get(
            "/api/v1/system/info",
            headers=_bearer_headers(**{"X-Request-Id": "trace-info-1"}),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["api_version"] == "v1"
    assert body["legacy_compatibility"] is True
    assert body["flags"]["new_api"] is True
    assert body["flags"]["webhook_signature_v2"] is False
    assert body["flags"]["security_audit_v2"] is False
    assert body["flags"]["domain_v2"] is False
    assert body["flags"]["orchestrator_v3"] is False
    assert body["flags"]["project_brain_v4"] is False
    assert body["flags"]["content_v3"] is False
    assert body["flags"]["publication_v6"] is False
    assert body["flags"]["attribution_v7"] is False
    assert body["trace_id"] == "trace-info-1"


def test_readiness_is_protected_and_sanitized():
    with _client(health=DependencyHealth(supabase="error", redis="ok")) as client:
        response = client.get(
            "/api/v1/health/ready",
            headers=_bearer_headers(),
        )

    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
    assert response.json()["dependencies"] == {"supabase": "error", "redis": "ok"}
    assert "exception" not in response.text.lower()


def test_orchestrator_contract_forwards_valid_bearer_request():
    legacy = FakeLegacyClient()
    payload = {
        "vertical_id": "project-1",
        "message": "Составь план",
        "history": [{"role": "user", "content": "Контекст"}],
    }
    with _client(legacy=legacy) as client:
        response = client.post(
            "/api/v1/orchestrator/chat",
            headers=_bearer_headers(**{"X-Request-Id": "trace-chat-1"}),
            json=payload,
        )

    assert response.status_code == 200
    assert response.json()["reply"] == "ok"
    assert legacy.calls[0][0].vertical_id == "project-1"
    assert legacy.calls[0][1] == "trace-chat-1"


def test_orchestrator_contract_accepts_existing_hmac():
    secret = "webhook-secret"
    settings = _settings(AGENTS_API_TOKEN="", WEBHOOK_SECRET=secret)
    payload = {"vertical_id": "project-1", "message": "Запусти", "history": []}
    raw_body = json.dumps(payload, separators=(",", ":")).encode()
    signature = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    with _client(settings) as client:
        response = client.post(
            "/api/v1/orchestrator/chat",
            headers={
                "Content-Type": "application/json",
                "X-Webhook-Signature": signature,
                "Idempotency-Key": "hmac-request-1",
            },
            content=raw_body,
        )

    assert response.status_code == 200


def test_orchestrator_accepts_signed_webhook_once_and_rejects_replay():
    secret = "webhook-secret"
    settings = _settings(
        AGENTS_API_TOKEN="",
        WEBHOOK_SECRET=secret,
        WEBHOOK_SIGNATURE_V2="true",
    )
    payload = {"vertical_id": "project-1", "message": "Запусти", "history": []}
    raw_body = json.dumps(payload, separators=(",", ":")).encode()
    headers = {
        "Content-Type": "application/json",
        "Idempotency-Key": "signed-request-1",
        **signed_webhook_headers(
            secret,
            raw_body,
            method="POST",
            target="/api/v1/orchestrator/chat",
            nonce="gateway-replay-test-0001",
        ),
    }
    replay_store = FakeWebhookReplayStore()

    with _client(settings, webhook_replay=replay_store) as client:
        first = client.post(
            "/api/v1/orchestrator/chat",
            headers=headers,
            content=raw_body,
        )
        replay = client.post(
            "/api/v1/orchestrator/chat",
            headers=headers,
            content=raw_body,
        )

    assert first.status_code == 200
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "webhook_replay_detected"


def test_signed_webhook_fails_closed_when_replay_store_is_unavailable():
    secret = "webhook-secret"
    settings = _settings(
        AGENTS_API_TOKEN="",
        WEBHOOK_SECRET=secret,
        WEBHOOK_SIGNATURE_V2="true",
    )
    raw_body = b'{"vertical_id":"project-1","message":"run"}'
    headers = {
        "Content-Type": "application/json",
        "Idempotency-Key": "signed-request-2",
        **signed_webhook_headers(
            secret,
            raw_body,
            method="POST",
            target="/api/v1/orchestrator/chat",
            nonce="gateway-unavailable-0001",
        ),
    }

    with _client(
        settings,
        webhook_replay=FakeWebhookReplayStore(unavailable=True),
    ) as client:
        response = client.post(
            "/api/v1/orchestrator/chat",
            headers=headers,
            content=raw_body,
        )

    assert response.status_code == 503
    assert (
        response.json()["error"]["code"]
        == "webhook_replay_protection_unavailable"
    )


def test_signature_rollout_flag_rejects_raw_body_legacy_hmac():
    secret = "webhook-secret"
    settings = _settings(
        AGENTS_API_TOKEN="",
        WEBHOOK_SECRET=secret,
        WEBHOOK_SIGNATURE_V2="true",
    )
    raw_body = b'{"vertical_id":"project-1","message":"run"}'
    signature = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()

    with _client(settings) as client:
        response = client.post(
            "/api/v1/orchestrator/chat",
            headers={
                "Content-Type": "application/json",
                "Idempotency-Key": "legacy-hmac-disabled-1",
                "X-Webhook-Signature": signature,
            },
            content=raw_body,
        )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_orchestrator_requires_idempotency_key():
    with _client() as client:
        response = client.post(
            "/api/v1/orchestrator/chat",
            headers={"Authorization": "Bearer gateway-token"},
            json={"vertical_id": "project-1", "message": "hello"},
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_orchestrator_replay_returns_cached_response_without_legacy_call():
    legacy = FakeLegacyClient()
    idempotency = FakeIdempotencyStore()
    payload = {"vertical_id": "project-1", "message": "hello"}
    with _client(legacy=legacy, idempotency=idempotency) as client:
        first = client.post(
            "/api/v1/orchestrator/chat",
            headers=_bearer_headers(),
            json=payload,
        )
        replay = client.post(
            "/api/v1/orchestrator/chat",
            headers=_bearer_headers(),
            json=payload,
        )

    assert first.status_code == 200
    assert replay.status_code == 200
    assert replay.json() == first.json()
    assert len(legacy.calls) == 1


def test_orchestrator_rejects_reused_key_with_different_payload():
    idempotency = FakeIdempotencyStore()
    with _client(idempotency=idempotency) as client:
        first = client.post(
            "/api/v1/orchestrator/chat",
            headers=_bearer_headers(),
            json={"vertical_id": "project-1", "message": "first"},
        )
        conflict = client.post(
            "/api/v1/orchestrator/chat",
            headers=_bearer_headers(),
            json={"vertical_id": "project-1", "message": "second"},
        )

    assert first.status_code == 200
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"


def test_validation_errors_are_structured_without_echoing_input():
    with _client() as client:
        response = client.post(
            "/api/v1/orchestrator/chat",
            headers=_bearer_headers(),
            json={"vertical_id": "project-1", "message": ""},
        )

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["details"][0]["location"]
    assert "input" not in body["error"]["details"][0]


def test_request_body_limit_is_enforced_before_route_execution():
    settings = _settings(MAX_REQUEST_BODY_BYTES="16")
    with _client(settings) as client:
        response = client.post(
            "/api/v1/orchestrator/chat",
            headers=_bearer_headers(),
            content=b"x" * 17,
        )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"
    assert response.json()["error"]["details"] == [{"max_bytes": 16}]


def test_unhandled_errors_are_sanitized():
    legacy = FakeLegacyClient(error=RuntimeError("secret upstream detail"))
    with _client(legacy=legacy, raise_server_exceptions=False) as client:
        response = client.post(
            "/api/v1/orchestrator/chat",
            headers=_bearer_headers(),
            json={"vertical_id": "project-1", "message": "hello"},
        )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret upstream detail" not in response.text


def test_invalid_legacy_response_is_rejected_before_idempotency_cache():
    legacy = FakeLegacyClient(response={"unexpected": "secret response detail"})
    with _client(legacy=legacy) as client:
        response = client.post(
            "/api/v1/orchestrator/chat",
            headers=_bearer_headers(),
            json={"vertical_id": "project-1", "message": "hello"},
        )

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "legacy_invalid_response"
    assert "secret response detail" not in response.text


def test_cors_preflight_uses_explicit_allowlist():
    headers = {
        "Origin": "https://app.example.com",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Authorization,Content-Type",
    }
    with _client() as client:
        allowed = client.options("/api/v1/orchestrator/chat", headers=headers)
        rejected = client.options(
            "/api/v1/orchestrator/chat",
            headers={**headers, "Origin": "https://evil.example"},
        )

    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "https://app.example.com"
    assert "access-control-allow-origin" not in rejected.headers


def test_openapi_is_protected_and_describes_v1_security():
    with _client() as client:
        denied = client.get("/api/v1/openapi.json")
        response = client.get(
            "/api/v1/openapi.json",
            headers=_bearer_headers(),
        )

    assert denied.status_code == 401
    assert response.status_code == 200
    schema = response.json()
    assert "/api/v1/orchestrator/chat" in schema["paths"]
    assert "BearerAuth" in schema["components"]["securitySchemes"]
    assert "WebhookHMAC" in schema["components"]["securitySchemes"]


@pytest.mark.asyncio
async def test_legacy_adapter_uses_server_side_token_and_trace_id():
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["request"] = request
        captured["body"] = await request.aread()
        return httpx.Response(200, json={"reply": "legacy ok"})

    adapter = LegacyApiClient(
        _settings(),
        transport=httpx.MockTransport(handler),
    )
    result = await adapter.orchestrator_chat(
        OrchestratorChatRequest(vertical_id="project-1", message="hello"),
        trace_id="trace-adapter-1",
    )

    request = captured["request"]
    assert result == {"reply": "legacy ok"}
    assert request.url.path == "/orchestrator/chat"
    assert request.headers["authorization"] == "Bearer gateway-token"
    assert request.headers["x-request-id"] == "trace-adapter-1"


@pytest.mark.asyncio
async def test_legacy_adapter_returns_sanitized_upstream_error():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="secret database exception")

    adapter = LegacyApiClient(
        _settings(),
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ApiProblem) as exc_info:
        await adapter.orchestrator_chat(
            OrchestratorChatRequest(vertical_id="project-1", message="hello"),
            trace_id="trace-adapter-2",
        )

    assert exc_info.value.status_code == 502
    assert exc_info.value.code == "legacy_upstream_error"
    assert "secret database exception" not in exc_info.value.message


def test_gateway_rejects_invalid_legacy_url():
    with pytest.raises(ValueError, match="absolute HTTP"):
        GatewaySettings.from_env({"LEGACY_API_BASE_URL": "file:///tmp/socket"})


def test_shared_dependency_service_reports_only_normalized_states():
    class Query:
        def table(self, name: str) -> Query:
            return self

        def select(self, columns: str) -> Query:
            return self

        def limit(self, count: int) -> Query:
            return self

        def execute(self) -> None:
            return None

    class RedisClient:
        def ping(self) -> bool:
            return True

    result = check_dependencies(
        environ={"REDIS_URL": "redis://internal"},
        db_factory=Query,
        redis_factory=lambda url: RedisClient(),
    )
    assert result == DependencyHealth(supabase="ok", redis="ok")
