"""Authenticated API gates for Phase 4 Project Brain."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.services.supabase_auth import AuthenticatedUser

ORIGIN = "https://app.example.com"
USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
WORKSPACE_ID = UUID("11111111-1111-4111-8111-111111111111")
PROJECT_ID = UUID("22222222-2222-4222-8222-222222222222")
ITEM_ID = UUID("33333333-3333-4333-8333-333333333333")
SOURCE_ID = UUID("44444444-4444-4444-8444-444444444444")


class Auth:
    async def get_user(self, _token: str) -> AuthenticatedUser:
        return AuthenticatedUser(id=USER_ID, email="owner@example.com")


class Idempotency:
    async def execute(
        self,
        *,
        route: str,
        key: str,
        payload: dict[str, Any],
        operation: Callable[[], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        return await operation()


class Audit:
    async def record(self, _event: Any) -> None:
        return None


class Domain:
    def __init__(self, role: str = "owner") -> None:
        self.role = role

    async def require_workspace_role(self, **kwargs: Any) -> str:
        if kwargs["write"] and self.role == "viewer":
            raise ApiProblem(403, "workspace_write_denied", "Write denied")
        return self.role


class Brain:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def search(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(("search", kwargs))
        now = datetime.now(UTC)
        return [
            {
                "id": str(ITEM_ID),
                "workspace_id": str(WORKSPACE_ID),
                "project_id": str(PROJECT_ID),
                "source_id": str(SOURCE_ID),
                "scope": "PROJECT",
                "knowledge_type": "RULE",
                "title": "Publishing cadence",
                "normalized_content": "Use a safe cadence",
                "confidence": 0.9,
                "status": "verified",
                "language": "en",
                "geo": None,
                "tags": ["publishing"],
                "captured_at": now.isoformat(),
                "valid_from": None,
                "expires_at": None,
                "review_at": (now + timedelta(days=7)).isoformat(),
                "policy_critical": False,
                "approved_by_auth_user_id": USER_ID,
                "conflict_status": None,
                "source_type": "official_page",
                "source_reference": "https://example.com/policy",
                "source_title": "Official policy",
                "source_metadata": {"retrieved_by": "connector"},
                "is_stale": False,
            }
        ]

    async def verify_item(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("verify", kwargs))
        now = datetime.now(UTC).isoformat()
        return {
            "id": str(kwargs["verified_item_id"]),
            "workspace_id": str(WORKSPACE_ID),
            "project_id": str(PROJECT_ID),
            "source_id": str(SOURCE_ID),
            "scope": "PROJECT",
            "scope_ref": str(PROJECT_ID),
            "knowledge_type": "RULE",
            "title": "Publishing cadence",
            "normalized_content": "Use a safe cadence",
            "content_hash": "a" * 32,
            "captured_at": now,
            "valid_from": None,
            "expires_at": None,
            "review_at": None,
            "confidence": 0.9,
            "status": "verified",
            "language": "en",
            "geo": None,
            "tags": [],
            "related_entities": {},
            "created_by_type": "user",
            "created_by_id": USER_ID,
            "approved_by_auth_user_id": USER_ID,
            "supersedes_id": str(ITEM_ID),
            "contradiction_group": None,
            "policy_critical": True,
            "created_at": now,
        }


def _client(
    *,
    enabled: bool = True,
    role: str = "owner",
) -> tuple[TestClient, Brain]:
    settings = GatewaySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "true",
            "NEW_API_ENABLED": "true",
            "DASHBOARD_BFF_ENABLED": "true",
            "DOMAIN_V2": "true",
            "ORCHESTRATOR_V3": "true",
            "PROJECT_BRAIN_V4": str(enabled).lower(),
            "CORS_ALLOW_ORIGINS": ORIGIN,
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
            "SUPABASE_SERVICE_KEY": "service-role-test",
            "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
            "AGENTS_API_TOKEN": "gateway-token",
        }
    )
    brain = Brain()
    app = create_app(
        settings,
        dashboard_auth=Auth(),  # type: ignore[arg-type]
        idempotency_store=Idempotency(),  # type: ignore[arg-type]
        security_audit_writer=Audit(),  # type: ignore[arg-type]
        domain_store=Domain(role),  # type: ignore[arg-type]
        project_brain_store=brain,  # type: ignore[arg-type]
    )
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set("ubt_access", "access-token", domain="app.example.com")
    return client, brain


def test_search_can_return_or_suppress_provenance():
    client, brain = _client()
    path = (
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        "/knowledge/search?query=publishing"
    )

    with_sources = client.get(path)
    without_sources = client.get(f"{path}&include_sources=false")

    assert with_sources.status_code == 200
    assert with_sources.json()["items"][0]["source_reference"].startswith("https://")
    assert without_sources.status_code == 200
    assert without_sources.json()["items"][0]["source_reference"] is None
    assert [name for name, _ in brain.calls] == ["search", "search"]


def test_project_brain_routes_are_hidden_when_flag_is_off():
    client, _brain = _client(enabled=False)
    response = client.get(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        "/knowledge/search?query=publishing"
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "project_brain_v4_disabled"


def test_only_owner_or_admin_can_verify_critical_knowledge():
    client, brain = _client(role="editor")
    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/knowledge/{ITEM_ID}/verify",
        headers={"Origin": ORIGIN, "Idempotency-Key": "verify-key-1"},
        json={"reason": "Official source confirmed the rule"},
    )
    assert response.status_code == 403
    assert brain.calls == []


def test_owner_verification_creates_a_superseding_item():
    client, brain = _client()
    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/knowledge/{ITEM_ID}/verify",
        headers={"Origin": ORIGIN, "Idempotency-Key": "verify-key-2"},
        json={"reason": "Official source confirmed the rule"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "verified"
    assert response.json()["supersedes_id"] == str(ITEM_ID)
    assert brain.calls[0][0] == "verify"
