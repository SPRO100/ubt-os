from __future__ import annotations

from collections.abc import Awaitable, Callable
import hashlib
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.media_route_parity import MediaProviders
from ubt_os.services.supabase_auth import AuthenticatedUser

ORIGIN = "https://app.example.com"
USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
WORKSPACE_ID = UUID("11111111-1111-4111-8111-111111111111")
PROJECT_ID = UUID("22222222-2222-4222-8222-222222222222")


class Auth:
    async def get_user(self, _token: str) -> AuthenticatedUser:
        return AuthenticatedUser(id=USER_ID, email="owner@example.com")


class Idempotency:
    def __init__(self) -> None:
        self.results: dict[tuple[str, str], dict[str, Any]] = {}

    async def execute(
        self, *, route: str, key: str, payload: dict[str, Any], operation: Callable[[], Awaitable[dict[str, Any]]]
    ) -> dict[str, Any]:
        existing = self.results.get((route, key))
        if existing is not None:
            return existing
        result = await operation()
        self.results[(route, key)] = result
        return result


class Audit:
    async def record(self, _event: Any) -> None:
        return None


class Domain:
    def __init__(self, *, allowed_project: UUID = PROJECT_ID, role: str = "owner") -> None:
        self.allowed_project = allowed_project
        self.role = role
        self.scope_calls = 0

    async def require_workspace_role(self, **kwargs: Any) -> str:
        if kwargs["write"] and self.role == "viewer":
            raise ApiProblem(403, "workspace_write_denied", "Write denied")
        return self.role

    async def require_project_scope(self, *, project_id: UUID, **_: Any) -> None:
        self.scope_calls += 1
        if project_id != self.allowed_project:
            raise ApiProblem(404, "project_scope_not_found", "Project is not in the requested workspace")


class Caption:
    provider_key = "test-caption"

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, text: str, *, idempotency_key: str) -> str:
        self.calls += 1
        return f"caption:{text}:{idempotency_key}"


class BrokenCaption(Caption):
    def generate(self, text: str, *, idempotency_key: str) -> str:
        raise RuntimeError("adapter failed")


class MissingScopeDomain:
    async def require_workspace_role(self, **_: Any) -> str:
        return "owner"


def _client(*, providers: MediaProviders | None = None, role: str = "owner", allowed_project: UUID = PROJECT_ID) -> tuple[TestClient, Domain]:
    settings = GatewaySettings.from_env({
        "SECURITY_STRICT_AUTH": "true", "NEW_API_ENABLED": "true", "DASHBOARD_BFF_ENABLED": "true",
        "DOMAIN_V2": "true", "ORCHESTRATOR_V3": "true", "PROJECT_BRAIN_V4": "true", "CONTENT_V3": "true",
        "CORS_ALLOW_ORIGINS": ORIGIN, "SUPABASE_URL": "https://project.supabase.co",
        "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test", "SUPABASE_SERVICE_KEY": "service-role-test",
        "DASHBOARD_ALLOWED_USER_IDS": USER_ID, "AGENTS_API_TOKEN": "gateway-token",
    })
    idempotency = Idempotency()
    domain = Domain(allowed_project=allowed_project, role=role)
    app = create_app(settings, dashboard_auth=Auth(), idempotency_store=idempotency, security_audit_writer=Audit(),
                     domain_store=domain, media_providers=providers)
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set("ubt_access", "access-token", domain="app.example.com")
    return client, domain


def _path(suffix: str = "caption") -> str:
    return f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}/media/{suffix}"


def test_media_http_requires_session() -> None:
    client, _ = _client()
    client.cookies.clear()
    response = client.post(_path(), headers={"Origin": ORIGIN, "Idempotency-Key": "media-key-1"}, json={"subproject_id": "sub", "text": "hello"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "session_required"


def test_media_http_enforces_project_scope_before_dispatch() -> None:
    client, domain = _client(allowed_project=UUID("33333333-3333-4333-8333-333333333333"))
    response = client.post(_path(), headers={"Origin": ORIGIN, "Idempotency-Key": "media-key-2"}, json={"subproject_id": "sub", "text": "hello"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "project_scope_not_found"
    assert domain.scope_calls == 1


@pytest.mark.parametrize("suffix,body", [
    ("caption", {"subproject_id": "sub", "text": "hello"}),
    ("tts", {"subproject_id": "sub", "text": "hello"}),
    ("video/stock", {"subproject_id": "sub", "blueprint_id": "bp", "prompt": "hello"}),
])
def test_media_http_reports_unavailable_without_provider(suffix: str, body: dict[str, Any]) -> None:
    client, _ = _client()
    response = client.post(_path(suffix), headers={"Origin": ORIGIN, "Idempotency-Key": "media-key-3"}, json=body)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "provider_unavailable"


def test_media_http_fails_closed_when_project_checker_is_missing() -> None:
    settings = GatewaySettings.from_env({
        "SECURITY_STRICT_AUTH": "true", "NEW_API_ENABLED": "true", "DASHBOARD_BFF_ENABLED": "true",
        "DOMAIN_V2": "true", "ORCHESTRATOR_V3": "true", "PROJECT_BRAIN_V4": "true", "CONTENT_V3": "true",
        "CORS_ALLOW_ORIGINS": ORIGIN, "SUPABASE_URL": "https://project.supabase.co",
        "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test", "SUPABASE_SERVICE_KEY": "service-role-test",
        "DASHBOARD_ALLOWED_USER_IDS": USER_ID, "AGENTS_API_TOKEN": "gateway-token",
    })
    app = create_app(settings, dashboard_auth=Auth(), idempotency_store=Idempotency(), security_audit_writer=Audit(), domain_store=MissingScopeDomain())
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set("ubt_access", "access-token", domain="app.example.com")
    response = client.post(_path(), headers={"Origin": ORIGIN, "Idempotency-Key": "media-key-scope"}, json={"subproject_id": "sub", "text": "hello"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "project_scope_unavailable"


def test_media_http_normalizes_unexpected_provider_error() -> None:
    client, _ = _client(providers=MediaProviders(caption=BrokenCaption()))
    response = client.post(_path(), headers={"Origin": ORIGIN, "Idempotency-Key": "media-key-error"}, json={"subproject_id": "sub", "text": "hello"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "provider_unavailable"


def test_media_http_idempotency_replays_without_second_provider_call() -> None:
    provider = Caption()
    client, _ = _client(providers=MediaProviders(caption=provider))
    headers = {"Origin": ORIGIN, "Idempotency-Key": "media-key-4"}
    body = {"subproject_id": "sub", "text": "hello"}
    first = client.post(_path(), headers=headers, json=body)
    second = client.post(_path(), headers=headers, json=body)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert provider.calls == 1


def test_media_http_uniqualize_without_scope_resolver_is_unavailable() -> None:
    client, _ = _client(providers=MediaProviders())
    payload = {"subproject_id": "sub", "source": {
        "artifact_id": "artifact", "stage": "master", "content_hash": "a" * 64, "payload": "hello", "provenance": ["core"]
    }, "account_ids": ["account-a"]}
    # The source hash is intentionally corrected to make validation reach the provider-neutral resolver.
    payload["source"]["content_hash"] = hashlib.sha256(b"hello").hexdigest()
    response = client.post(_path("video/uniqualize"), headers={"Origin": ORIGIN, "Idempotency-Key": "media-key-5"}, json=payload)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "provider_unavailable"


def test_media_http_maps_invalid_artifact_without_dispatch() -> None:
    client, _ = _client()
    payload = {"subproject_id": "sub", "source": {
        "artifact_id": "artifact", "stage": "master", "content_hash": "a" * 64, "payload": "hello", "provenance": []
    }, "account_ids": ["account-a"]}
    response = client.post(_path("video/uniqualize"), headers={"Origin": ORIGIN, "Idempotency-Key": "media-key-6"}, json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_artifact"
