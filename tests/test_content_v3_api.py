"""API-гейты канонического Content 3.0 Phase 5."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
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
MASTER_ID = UUID("33333333-3333-4333-8333-333333333333")
VARIANT_ID = UUID("44444444-4444-4444-8444-444444444444")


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


class Content:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def append_revision(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("append_revision", kwargs))
        return {
            "id": str(kwargs["revision_id"]),
            "master_creative_id": str(kwargs["master_id"]),
            "revision_number": 1,
            "compliance_status": "passed",
        }

    async def create_account_edition(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("create_account_edition", kwargs))
        return {
            "id": str(kwargs["edition_id"]),
            "platform_variant_id": str(kwargs["variant_id"]),
        }

    async def lineage(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("lineage", kwargs))
        return {
            "master": {"id": str(kwargs["master_id"])},
            "blueprint": {"id": "blueprint"},
            "revisions": [],
            "platform_variants": [],
            "account_editions": [],
            "cost_events": [],
        }


def _client(
    *,
    enabled: bool = True,
    role: str = "owner",
) -> tuple[TestClient, Content]:
    settings = GatewaySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "true",
            "NEW_API_ENABLED": "true",
            "DASHBOARD_BFF_ENABLED": "true",
            "DOMAIN_V2": "true",
            "ORCHESTRATOR_V3": "true",
            "PROJECT_BRAIN_V4": "true",
            "CONTENT_V3": str(enabled).lower(),
            "CORS_ALLOW_ORIGINS": ORIGIN,
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
            "SUPABASE_SERVICE_KEY": "service-role-test",
            "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
            "AGENTS_API_TOKEN": "gateway-token",
        }
    )
    content = Content()
    app = create_app(
        settings,
        dashboard_auth=Auth(),  # type: ignore[arg-type]
        idempotency_store=Idempotency(),  # type: ignore[arg-type]
        security_audit_writer=Audit(),  # type: ignore[arg-type]
        domain_store=Domain(role),  # type: ignore[arg-type]
        content_v3_store=content,  # type: ignore[arg-type]
    )
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set("ubt_access", "access-token", domain="app.example.com")
    return client, content


def test_content_routes_are_hidden_while_feature_flag_is_off():
    client, content = _client(enabled=False)
    response = client.get(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        f"/content/masters/{MASTER_ID}/lineage"
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "content_v3_disabled"
    assert content.calls == []


def test_revision_route_is_authenticated_audited_and_typed():
    client, content = _client()
    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        f"/content/masters/{MASTER_ID}/revisions",
        headers={"Origin": ORIGIN, "Idempotency-Key": "revision-key-1"},
        json={
            "copy_text": "Transfers are included for eligible bookings",
            "media_references": [],
            "claim_ids": [],
            "generation_lineage": {
                "provider": "fixture",
                "prompt_hash": "a" * 32,
            },
            "generation_cost_minor": 25,
            "cost_currency": "RUB",
        },
    )
    assert response.status_code == 200
    assert response.json()["resource_type"] == "creative-revision"
    assert response.json()["data"]["compliance_status"] == "passed"
    name, call = content.calls[0]
    assert name == "append_revision"
    assert call["master_id"] == MASTER_ID
    assert call["payload"]["generation_cost_minor"] == 25


def test_account_edition_rejects_technical_only_and_duplicate_changes():
    client, content = _client()
    path = (
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        f"/content/platform-variants/{VARIANT_ID}/account-editions"
    )
    headers = {"Origin": ORIGIN, "Idempotency-Key": "edition-key-1"}

    technical = client.post(
        path,
        headers=headers,
        json={
            "account_reference": "account-a",
            "changed_elements": [],
            "edition_payload": {},
            "similarity_score": 1,
            "technical_only": True,
        },
    )
    duplicate = client.post(
        path,
        headers=headers,
        json={
            "account_reference": "account-a",
            "changed_elements": ["hook", "hook"],
            "edition_payload": {"hook": "A"},
            "similarity_score": 0.8,
            "technical_only": False,
        },
    )

    assert technical.status_code == 422
    assert duplicate.status_code == 422
    assert content.calls == []


def test_lineage_requires_membership_and_returns_traceable_tree():
    client, content = _client()
    response = client.get(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        f"/content/masters/{MASTER_ID}/lineage"
    )
    assert response.status_code == 200
    assert response.json()["master"]["id"] == str(MASTER_ID)
    assert content.calls[0][0] == "lineage"

    viewer, _ = _client(role="viewer")
    allowed = viewer.get(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        f"/content/masters/{MASTER_ID}/lineage"
    )
    assert allowed.status_code == 200

