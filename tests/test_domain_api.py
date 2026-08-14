"""Phase 2 typed domain API and server-side isolation tests."""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.services.security_audit import SecurityAuditEvent
from ubt_os.services.supabase_auth import AuthenticatedUser
from ubt_os.services.supabase_data import SupabaseDataClient

TRUSTED_ORIGIN = "https://app.example.com"
USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
WORKSPACE_ID = UUID("11111111-1111-4111-8111-111111111111")


def _settings(*, domain_v2: bool = True) -> GatewaySettings:
    return GatewaySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "true",
            "NEW_API_ENABLED": "true",
            "DASHBOARD_BFF_ENABLED": "true",
            "DOMAIN_V2": str(domain_v2).lower(),
            "CORS_ALLOW_ORIGINS": TRUSTED_ORIGIN,
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
            "SUPABASE_SERVICE_KEY": "service-role-test",
            "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
            "AGENTS_API_TOKEN": "gateway-token",
            "SESSION_COOKIE_SECURE": "true",
        }
    )


class FakeDashboardAuth:
    async def get_user(self, _access_token: str) -> AuthenticatedUser:
        return AuthenticatedUser(id=USER_ID, email="owner@example.com")


class FakeIdempotencyStore:
    def __init__(self) -> None:
        self.results: dict[
            tuple[str, str],
            tuple[dict[str, Any], dict[str, Any]],
        ] = {}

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


class FakeAuditWriter:
    def __init__(self) -> None:
        self.events: list[SecurityAuditEvent] = []

    async def record(self, event: SecurityAuditEvent) -> None:
        self.events.append(event)


class FakeDomainStore:
    def __init__(self, *, role: str = "owner", allowed: bool = True) -> None:
        self.role = role
        self.allowed = allowed
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.rows: list[tuple[str, dict[str, Any]]] = []

    async def require_workspace_role(self, **kwargs: Any) -> str:
        self.calls.append(("require_workspace_role", kwargs))
        if not self.allowed:
            raise ApiProblem(
                403,
                "workspace_access_denied",
                "Workspace access is not allowed",
            )
        if kwargs["write"] and self.role == "viewer":
            raise ApiProblem(
                403,
                "workspace_write_denied",
                "Workspace write access is not allowed",
            )
        return self.role

    async def create_workspace(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("create_workspace", kwargs))
        return {
            "id": str(kwargs["workspace_id"]),
            "slug": kwargs["slug"],
            "name": kwargs["name"],
        }

    async def create_project(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("create_project", kwargs))
        return {"id": str(kwargs["project_id"])}

    async def activate_project(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("activate_project", kwargs))
        if getattr(self, "activate_error", None) is not None:
            raise self.activate_error
        return {
            "project_id": str(kwargs["project_id"]),
            "workspace_id": str(kwargs["workspace_id"]),
            "previous_status": "draft",
            "project_status": "active",
            "replayed": False,
        }

    async def create_row(
        self,
        *,
        table: str,
        row: dict[str, Any],
        trace_id: str,
    ) -> None:
        self.rows.append((table, row))
        self.calls.append(("create_row", {"trace_id": trace_id}))

    async def append_policy_version(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("append_policy_version", kwargs))
        return {"id": str(kwargs["policy_version_id"]), "version": 2}

    async def get_workspace(self, **_kwargs: Any) -> dict[str, Any]:
        return {
            "id": str(WORKSPACE_ID),
            "slug": "travel-lab",
            "name": "Travel Lab",
            "status": "active",
        }


def _client(
    domain: FakeDomainStore,
    *,
    domain_v2: bool = True,
) -> tuple[TestClient, FakeAuditWriter]:
    audit = FakeAuditWriter()
    app = create_app(
        _settings(domain_v2=domain_v2),
        dashboard_auth=FakeDashboardAuth(),  # type: ignore[arg-type]
        idempotency_store=FakeIdempotencyStore(),
        security_audit_writer=audit,
        domain_store=domain,  # type: ignore[arg-type]
    )
    return TestClient(app, base_url=TRUSTED_ORIGIN), audit


def _authenticate(client: TestClient) -> None:
    client.cookies.set(
        "ubt_access",
        "access-token",
        domain="app.example.com",
        path="/",
    )


def _headers(key: str) -> dict[str, str]:
    return {
        "Origin": TRUSTED_ORIGIN,
        "Idempotency-Key": key,
        "X-Request-Id": "trace-domain-1",
    }


def _policy() -> dict[str, Any]:
    return {
        "goal": "Qualified travel leads",
        "primary_kpi": "qualified_leads",
        "conversion_events": ["INBOUND_MESSAGE_RECEIVED"],
        "allowed_platforms": ["telegram", "youtube"],
        "formats": ["short_video"],
        "brand_rules": {"tone": "helpful"},
        "persona_rules": {},
        "claims_rules": {"evidence_required": True},
        "risk_class": "low",
        "autonomy_levels": {
            "content": "L2_BOUNDED_AUTONOMY",
            "spend": "L1_APPROVED_RUNBOOK",
        },
        "budget_envelope": {
            "limit_minor": 100000,
            "currency": "RUB",
            "period": "monthly",
        },
        "expensive_action_threshold_minor": 10000,
        "publication_rules": {"manual_first_post": True},
        "pause_rules": {"failed_jobs": 3},
        "reporting_schedule": "daily 09:00 Europe/Moscow",
        "research_budget_minor": 1000,
        "allowed_external_tools": ["web_search"],
        "prohibited_actions": ["unsupported_claim"],
    }


def test_create_workspace_project_market_campaign_source_offer_and_policy():
    domain = FakeDomainStore()
    client, audit = _client(domain)
    with client:
        _authenticate(client)
        workspace = client.post(
            "/api/v1/workspaces",
            headers=_headers("workspace-create-1"),
            json={"slug": "travel-lab", "name": "Travel Lab"},
        )
        workspace_id = workspace.json()["workspace_id"]
        project = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            headers=_headers("project-create-1"),
            json={
                "slug": "tourism",
                "name": "Tourism",
                "description": "White travel pilot",
                "initial_policy": _policy(),
            },
        )
        project_id = project.json()["resource_id"]
        market = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/markets",
            headers=_headers("market-create-1"),
            json={
                "name": "Russia RU",
                "geo_country_codes": ["RU"],
                "languages": ["ru-RU"],
                "timezone": "Europe/Moscow",
                "local_policy": {"audience": "adult_travelers"},
            },
        )
        source = client.post(
            f"/api/v1/workspaces/{workspace_id}/sources",
            headers=_headers("source-create-1"),
            json={
                "project_id": project_id,
                "source_type": "owned_business",
                "name": "Travel agency",
                "configuration": {"channel": "direct"},
            },
        )
        offer = client.post(
            f"/api/v1/workspaces/{workspace_id}/offers",
            headers=_headers("offer-create-1"),
            json={
                "project_id": project_id,
                "source_id": source.json()["resource_id"],
                "name": "Tour consultation",
                "destination_url": "https://travel.example/consultation",
                "terms": {"lead_type": "inbound_message"},
            },
        )
        campaign = client.post(
            f"/api/v1/workspaces/{workspace_id}/campaigns",
            headers=_headers("campaign-create-1"),
            json={
                "project_id": project_id,
                "market_id": market.json()["resource_id"],
                "source_id": source.json()["resource_id"],
                "offer_id": offer.json()["resource_id"],
                "monetization_model_key": "DIRECT_LEAD",
                "name": "Tourism inbound",
                "objective": "Receive qualified inbound travel messages",
                "primary_conversion_key": "INBOUND_MESSAGE_RECEIVED",
                "conversion_schema": {"required_fields": ["contact_method"]},
                "budget_minor": 50000,
                "budget_currency": "RUB",
                "starts_at": "2026-08-01T00:00:00Z",
                "ends_at": "2026-09-01T00:00:00Z",
            },
        )
        policy = client.post(
            (
                f"/api/v1/workspaces/{workspace_id}/projects/"
                f"{project_id}/policy/versions"
            ),
            headers=_headers("policy-version-2"),
            json={
                "content": {
                    **_policy(),
                    "goal": "Qualified applications",
                },
                "reason": "Use the validated pilot KPI",
            },
        )
        workspace_read = client.get(
            f"/api/v1/workspaces/{workspace_id}",
        )

    for response in (
        workspace,
        project,
        market,
        source,
        offer,
        campaign,
        policy,
        workspace_read,
    ):
        assert response.status_code == 200, response.text
    assert project.json()["version"] == 1
    assert policy.json()["version"] == 2
    assert workspace_read.json()["role"] == "owner"
    assert [table for table, _row in domain.rows] == [
        "markets",
        "sources",
        "offers",
        "campaigns",
    ]
    assert all(
        row["workspace_id"] == workspace_id
        for _table, row in domain.rows
    )
    assert [event.outcome for event in audit.events] == [
        outcome
        for _operation in range(7)
        for outcome in ("requested", "succeeded")
    ]
    assert all(event.event_type.startswith("domain.") for event in audit.events)


def test_activate_project_is_owner_only_idempotent_and_typed():
    project_id = "44444444-4444-4444-8444-444444444444"

    owner_domain = FakeDomainStore(role="owner")
    owner_client, owner_audit = _client(owner_domain)
    with owner_client:
        _authenticate(owner_client)
        first = owner_client.post(
            f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{project_id}/activate",
            headers=_headers("activate-1"),
        )
        replay = owner_client.post(
            f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{project_id}/activate",
            headers=_headers("activate-1"),
        )

    assert first.status_code == 200, first.text
    assert first.json() == {
        "project_id": project_id,
        "workspace_id": str(WORKSPACE_ID),
        "previous_status": "draft",
        "project_status": "active",
        "replayed": False,
    }
    assert replay.json() == first.json()
    assert len(
        [name for name, _kwargs in owner_domain.calls if name == "activate_project"]
    ) == 1
    assert [event.outcome for event in owner_audit.events] == [
        "requested",
        "succeeded",
        "succeeded",
    ]

    admin_domain = FakeDomainStore(role="admin")
    admin_client, _admin_audit = _client(admin_domain)
    with admin_client:
        _authenticate(admin_client)
        denied = admin_client.post(
            f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{project_id}/activate",
            headers=_headers("activate-2"),
        )

    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "owner_required"
    assert not any(name == "activate_project" for name, _kwargs in admin_domain.calls)

    rejecting_domain = FakeDomainStore(role="owner")
    rejecting_domain.activate_error = ApiProblem(
        409,
        "project_activation_invalid_state",
        "Only a draft project can be activated through this transition",
    )
    rejecting_client, _rejecting_audit = _client(rejecting_domain)
    with rejecting_client:
        _authenticate(rejecting_client)
        rejected = rejecting_client.post(
            f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{project_id}/activate",
            headers=_headers("activate-3"),
        )

    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "project_activation_invalid_state"


def test_domain_api_is_flagged_session_bound_and_workspace_isolated():
    disabled, _audit = _client(FakeDomainStore(), domain_v2=False)
    with disabled:
        _authenticate(disabled)
        hidden = disabled.post(
            "/api/v1/workspaces",
            headers=_headers("workspace-hidden-1"),
            json={"slug": "hidden-space", "name": "Hidden"},
        )

    denied_store = FakeDomainStore(allowed=False)
    denied, _audit = _client(denied_store)
    with denied:
        _authenticate(denied)
        cross_workspace = denied.get(
            f"/api/v1/workspaces/{WORKSPACE_ID}",
        )

    viewer_store = FakeDomainStore(role="viewer")
    viewer, _audit = _client(viewer_store)
    with viewer:
        _authenticate(viewer)
        read_allowed = viewer.get(f"/api/v1/workspaces/{WORKSPACE_ID}")
        write_denied = viewer.post(
            f"/api/v1/workspaces/{WORKSPACE_ID}/projects",
            headers=_headers("viewer-project-1"),
            json={
                "slug": "viewer-project",
                "name": "Viewer project",
                "initial_policy": _policy(),
            },
        )

    assert hidden.status_code == 404
    assert hidden.json()["error"]["code"] == "domain_v2_disabled"
    assert cross_workspace.status_code == 403
    assert cross_workspace.json()["error"]["code"] == "workspace_access_denied"
    assert read_allowed.status_code == 200
    assert write_denied.status_code == 403
    assert write_denied.json()["error"]["code"] == "workspace_write_denied"


def test_domain_mutations_require_session_origin_key_and_are_idempotent():
    domain = FakeDomainStore()
    client, audit = _client(domain)
    payload = {"slug": "idempotent-space", "name": "Idempotent Space"}
    with client:
        unauthenticated = client.post(
            "/api/v1/workspaces",
            headers=_headers("workspace-auth-1"),
            json=payload,
        )
        _authenticate(client)
        missing_origin = client.post(
            "/api/v1/workspaces",
            headers={"Idempotency-Key": "workspace-origin-1"},
            json=payload,
        )
        missing_key = client.post(
            "/api/v1/workspaces",
            headers={"Origin": TRUSTED_ORIGIN},
            json=payload,
        )
        first = client.post(
            "/api/v1/workspaces",
            headers=_headers("workspace-replay-1"),
            json=payload,
        )
        replay = client.post(
            "/api/v1/workspaces",
            headers=_headers("workspace-replay-1"),
            json=payload,
        )
        conflict = client.post(
            "/api/v1/workspaces",
            headers=_headers("workspace-replay-1"),
            json={**payload, "name": "Changed"},
        )

    assert unauthenticated.status_code == 401
    assert missing_origin.status_code == 403
    assert missing_key.status_code == 422
    assert first.status_code == 200
    assert replay.json() == first.json()
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"
    assert len(
        [name for name, _kwargs in domain.calls if name == "create_workspace"]
    ) == 1
    assert [event.outcome for event in audit.events] == [
        "requested",
        "succeeded",
        "succeeded",
    ]


@pytest.mark.parametrize(
    "body",
    [
        {
            "project_id": "33333333-3333-4333-8333-333333333333",
            "source_type": "owned_business",
            "name": "Unsafe source",
            "configuration": {"access_token": "must-not-enter-domain-state"},
        },
        {
            "project_id": "33333333-3333-4333-8333-333333333333",
            "source_type": "owned_business",
            "name": "Nested unsafe source",
            "configuration": {"provider": {"password": "secret"}},
        },
    ],
)
def test_domain_contract_rejects_secret_shaped_configuration(body: dict[str, Any]):
    domain = FakeDomainStore()
    client, _audit = _client(domain)
    with client:
        _authenticate(client)
        response = client.post(
            f"/api/v1/workspaces/{WORKSPACE_ID}/sources",
            headers=_headers("unsafe-source-1"),
            json=body,
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert domain.rows == []


@pytest.mark.asyncio
async def test_supabase_rpc_adapter_uses_fixed_server_side_path_and_sanitizes():
    captured: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json=[{"id": str(WORKSPACE_ID), "slug": "travel-lab"}],
        )

    adapter = SupabaseDataClient(
        _settings().supabase_data,
        transport=httpx.MockTransport(handler),
    )
    rows = await adapter.call_rpc(
        "create_workspace_v2",
        {
            "p_workspace_id": str(WORKSPACE_ID),
            "p_owner_auth_user_id": USER_ID,
            "p_slug": "travel-lab",
            "p_name": "Travel Lab",
        },
        trace_id="trace-domain-rpc",
    )

    assert rows == [{"id": str(WORKSPACE_ID), "slug": "travel-lab"}]
    assert captured[0].url.path == "/rest/v1/rpc/create_workspace_v2"
    assert captured[0].headers["apikey"] == "service-role-test"
    assert captured[0].headers["authorization"] == "Bearer service-role-test"
    assert json.loads(captured[0].content)["p_owner_auth_user_id"] == USER_ID

    with pytest.raises(ApiProblem) as raised:
        await adapter.call_rpc(
            "../unsafe",
            {},
            trace_id="trace-domain-rpc-invalid",
        )
    assert raised.value.code == "dashboard_data_contract_error"
