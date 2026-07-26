"""Security contract for the legacy HTTP adapter during the Phase 1 rollout."""
from __future__ import annotations

from io import BytesIO
from unittest.mock import Mock, patch

from ubt_os.core.feature_flags import FeatureFlags, env_flag
from ubt_os.core.security import (
    DEFAULT_MAX_REQUEST_BODY_BYTES,
    SecuritySettings,
    is_public_endpoint,
    normalize_path,
)
from ubt_os.main import WebhookHandler


def _handler(headers: dict[str, str] | None = None) -> WebhookHandler:
    handler = WebhookHandler.__new__(WebhookHandler)
    handler.headers = headers or {}
    handler.rfile = BytesIO()
    handler._respond = Mock()
    return handler


def test_only_liveness_is_public():
    assert is_public_endpoint("GET", "/health/live")
    assert is_public_endpoint("GET", "/health/live/?probe=1")
    assert not is_public_endpoint("POST", "/health/live")
    assert not is_public_endpoint("GET", "/health/check-all")
    assert not is_public_endpoint("GET", "/health/env")
    assert not is_public_endpoint("GET", "/metrics")
    assert not is_public_endpoint("POST", "/orchestrator/chat")


def test_path_normalization_does_not_change_policy():
    assert normalize_path("/metrics/?format=prometheus") == "/metrics"
    assert normalize_path("") == "/"


def test_feature_flag_defaults_are_fail_closed():
    flags = FeatureFlags.from_env({})
    assert flags.security_strict_auth is True
    assert flags.new_api is False
    assert flags.dashboard_bff is False
    assert flags.rls_enforced is False
    assert flags.encrypted_tokens_v2 is False
    assert flags.tls_hsts is False
    assert flags.webhook_signature_v2 is False
    assert flags.security_audit_v2 is False
    assert flags.domain_v2 is False
    assert flags.orchestrator_v3 is False
    assert flags.project_brain_v4 is False
    assert flags.content_v3 is False


def test_invalid_security_flag_keeps_secure_default():
    assert env_flag("SECURITY_STRICT_AUTH", default=True, environ={"SECURITY_STRICT_AUTH": "invalid"}) is True


def test_cors_requires_an_explicit_origin_in_strict_mode():
    settings = SecuritySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "true",
            "CORS_ALLOW_ORIGINS": "https://app.example.com,*",
        }
    )
    assert settings.allowed_cors_origin("https://app.example.com") == "https://app.example.com"
    assert settings.allowed_cors_origin("https://evil.example") is None


def test_legacy_cors_wildcard_requires_explicit_auth_rollback():
    settings = SecuritySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "false",
            "CORS_ALLOW_ORIGIN": "*",
        }
    )
    assert settings.allowed_cors_origin("https://local.example") == "*"


def test_legacy_cors_value_is_used_when_new_value_is_empty():
    settings = SecuritySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "true",
            "CORS_ALLOW_ORIGINS": "",
            "CORS_ALLOW_ORIGIN": "https://legacy.example",
        }
    )
    assert settings.allowed_cors_origin("https://legacy.example") == "https://legacy.example"


def test_request_body_limit_defaults_and_can_be_overridden():
    assert SecuritySettings.from_env({}).max_request_body_bytes == DEFAULT_MAX_REQUEST_BODY_BYTES
    assert SecuritySettings.from_env({"MAX_REQUEST_BODY_BYTES": "2048"}).max_request_body_bytes == 2048
    assert SecuritySettings.from_env({"MAX_REQUEST_BODY_BYTES": "-1"}).max_request_body_bytes == (
        DEFAULT_MAX_REQUEST_BODY_BYTES
    )


def test_invalid_content_length_is_rejected():
    handler = _handler({"Content-Length": "not-an-integer"})
    assert handler._read_request_body() is None
    handler._respond.assert_called_once_with(400, {"error": "invalid Content-Length"})


def test_oversized_request_is_rejected(monkeypatch):
    monkeypatch.setenv("MAX_REQUEST_BODY_BYTES", "4")
    handler = _handler({"Content-Length": "5"})
    handler.rfile = BytesIO(b"12345")
    assert handler._read_request_body() is None
    handler._respond.assert_called_once_with(
        413,
        {"error": "request body too large", "max_bytes": 4},
    )


def test_incomplete_request_body_is_rejected(monkeypatch):
    monkeypatch.setenv("MAX_REQUEST_BODY_BYTES", "100")
    handler = _handler({"Content-Length": "5"})
    handler.rfile = BytesIO(b"123")
    assert handler._read_request_body() is None
    handler._respond.assert_called_once_with(400, {"error": "incomplete request body"})


def test_json_body_must_be_an_object(monkeypatch):
    monkeypatch.setenv("AGENTS_API_TOKEN", "dashboard-token")
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)
    raw_body = b'["not", "an", "object"]'
    handler = _handler(
        {
            "Authorization": "Bearer dashboard-token",
            "Content-Length": str(len(raw_body)),
        }
    )
    handler.path = "/agents/run"
    handler.rfile = BytesIO(raw_body)
    handler.do_POST()
    handler._respond.assert_called_once_with(400, {"error": "JSON body must be an object"})


def test_invalid_json_encoding_is_rejected(monkeypatch):
    monkeypatch.setenv("AGENTS_API_TOKEN", "dashboard-token")
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)
    raw_body = b"\xff\xfe"
    handler = _handler(
        {
            "Authorization": "Bearer dashboard-token",
            "Content-Length": str(len(raw_body)),
        }
    )
    handler.path = "/agents/run"
    handler.rfile = BytesIO(raw_body)
    handler.do_POST()
    handler._respond.assert_called_once_with(400, {"error": "invalid JSON body"})


def test_orchestrator_chat_is_not_public(monkeypatch):
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("AGENTS_API_TOKEN", raising=False)
    monkeypatch.delenv("SECURITY_STRICT_AUTH", raising=False)
    handler = _handler({"Content-Length": "2"})
    handler.path = "/orchestrator/chat"
    handler.rfile = BytesIO(b"{}")
    handler.do_POST()
    code, body = handler._respond.call_args.args
    assert code == 401
    assert body["error"] == "unauthorized"


def test_liveness_get_is_public(monkeypatch):
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("AGENTS_API_TOKEN", raising=False)
    monkeypatch.delenv("SECURITY_STRICT_AUTH", raising=False)
    handler = _handler()
    handler.path = "/health/live"
    handler.do_GET()
    code, body = handler._respond.call_args.args
    assert code == 200
    assert body == {"status": "ok"}


def test_metrics_get_requires_auth(monkeypatch):
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("AGENTS_API_TOKEN", raising=False)
    monkeypatch.delenv("SECURITY_STRICT_AUTH", raising=False)
    handler = _handler()
    handler.path = "/metrics"
    handler.do_GET()
    code, body = handler._respond.call_args.args
    assert code == 401
    assert body["error"] == "unauthorized"
    assert body["request_id"]


def test_metrics_get_accepts_existing_bearer_auth(monkeypatch):
    monkeypatch.setenv("AGENTS_API_TOKEN", "dashboard-token")
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)
    handler = _handler({"Authorization": "Bearer dashboard-token"})
    handler.path = "/metrics"
    handler._serve_metrics = Mock()
    handler.do_GET()
    handler._serve_metrics.assert_called_once_with()


async def test_dependency_health_does_not_expose_exception_text():
    handler = _handler()
    with (
        patch("ubt_os.main._get_db", side_effect=RuntimeError("secret database detail")),
        patch("redis.from_url", side_effect=RuntimeError("secret redis detail")),
    ):
        status = await handler._run_health_check_post({})

    assert status == {"supabase": "error", "redis": "error"}
    assert "secret" not in str(status)
