"""API gates for Publication Service and Account Fleet Phase 6."""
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
PUBLICATION_ID = UUID("33333333-3333-4333-8333-333333333333")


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
    async def require_workspace_role(self, **kwargs: Any) -> str:
        if kwargs["write"] and kwargs.get("role") == "viewer":
            raise ApiProblem(403, "workspace_write_denied", "Write denied")
        return "owner"


class Publication:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def create_connection(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("create_connection", kwargs))
        return {
            "id": str(kwargs["connection_id"]),
            "project_id": str(kwargs["project_id"]),
            "maturity": "CANARY",
            "credential_reference": "vault://hidden/path",
        }

    async def create_draft(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("create_draft", kwargs))
        return {
            "id": str(kwargs["publication_id"]),
            "project_id": str(kwargs["project_id"]),
            "state": "draft",
            "version": 1,
        }

    async def approve(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("approve", kwargs))
        return {
            "id": str(kwargs["publication_id"]),
            "project_id": str(PROJECT_ID),
            "state": "queued",
            "version": 2,
        }

    async def get_job(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("get_job", kwargs))
        return {
            "job": {
                "id": str(kwargs["publication_id"]),
                "project_id": str(PROJECT_ID),
                "state": "processing",
                "remote_request_id": "request-only",
                "confirmed_platform_post_id": None,
            },
            "connection": {"adapter_key": "canary"},
            "attempts": [{"outcome": "pending"}],
            "platform_post": None,
        }


def _client(*, enabled: bool = True) -> tuple[TestClient, Publication]:
    settings = GatewaySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "true",
            "NEW_API_ENABLED": "true",
            "DASHBOARD_BFF_ENABLED": "true",
            "DOMAIN_V2": "true",
            "ORCHESTRATOR_V3": "true",
            "PROJECT_BRAIN_V4": "true",
            "CONTENT_V3": "true",
            "PUBLICATION_V6": str(enabled).lower(),
            "CORS_ALLOW_ORIGINS": ORIGIN,
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
            "SUPABASE_SERVICE_KEY": "service-role-test",
            "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
            "AGENTS_API_TOKEN": "gateway-token",
        }
    )
    publication = Publication()
    app = create_app(
        settings,
        dashboard_auth=Auth(),  # type: ignore[arg-type]
        idempotency_store=Idempotency(),  # type: ignore[arg-type]
        security_audit_writer=Audit(),  # type: ignore[arg-type]
        domain_store=Domain(),  # type: ignore[arg-type]
        publication_store=publication,  # type: ignore[arg-type]
    )
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set("ubt_access", "access-token", domain="app.example.com")
    return client, publication


def test_publication_routes_are_hidden_while_flag_is_off():
    client, publication = _client(enabled=False)
    response = client.get(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        f"/publications/{PUBLICATION_ID}"
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "publication_v6_disabled"
    assert publication.calls == []


def test_connection_reference_is_never_returned_to_browser():
    client, publication = _client()
    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        "/publication/connections",
        headers={"Origin": ORIGIN, "Idempotency-Key": "connection-key-1"},
        json={
            "platform": "tiktok",
            "adapter_key": "publer.canary",
            "external_connection_ref": "publer-team-1",
            "credential_reference": "vault://integrations/publer",
            "capabilities": {
                "idempotent_publish": True,
                "supports_token_refresh": True,
            },
            "maturity": "CANARY",
        },
    )
    assert response.status_code == 200, response.text
    assert "credential_reference" not in response.json()["data"]
    assert publication.calls[0][0] == "create_connection"


def test_draft_approval_and_async_status_are_typed_and_audited():
    client, publication = _client()
    draft = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}/publications",
        headers={"Origin": ORIGIN, "Idempotency-Key": "publication-key-1"},
        json={
            "account_id": "44444444-4444-4444-8444-444444444444",
            "account_edition_id": "55555555-5555-4555-8555-555555555555",
            "calendar_slot_id": "66666666-6666-4666-8666-666666666666",
            "content_snapshot": {"caption": "Safe travel offer"},
            "policy_snapshot": {"decision": "allow"},
        },
    )
    assert draft.status_code == 200, draft.text
    created_id = draft.json()["resource_id"]
    approved = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        f"/publications/{created_id}/approve",
        headers={"Origin": ORIGIN, "Idempotency-Key": "approval-key-1"},
        json={"expected_version": 1},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["state"] == "queued"

    status = client.get(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        f"/publications/{created_id}"
    )
    assert status.status_code == 200
    assert status.json()["data"]["job"]["state"] == "processing"
    assert status.json()["data"]["platform_post"] is None
    assert [name for name, _ in publication.calls] == [
        "create_draft",
        "approve",
        "get_job",
    ]


def test_mutation_requires_trusted_origin_and_idempotency_key():
    client, _ = _client()
    route = (
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        "/publication/connections"
    )
    payload = {
        "platform": "tiktok",
        "adapter_key": "publer.canary",
        "external_connection_ref": "publer-team-1",
    }
    assert client.post(route, json=payload).status_code == 403
    assert client.post(
        route,
        headers={"Origin": ORIGIN},
        json=payload,
    ).status_code == 422
