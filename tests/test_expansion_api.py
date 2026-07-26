"""API, privacy and authorization gates for controlled Phase 10 expansion."""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.security import signed_webhook_headers
from ubt_os.services.supabase_auth import AuthenticatedUser

ORIGIN = "https://expansion.example.com"
USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
TARGET_ID = "9c0d7e19-3159-4b46-88b9-f9229b5ca10f"
WORKSPACE_ID = UUID("11111111-1111-4111-8111-111111111111")
PROJECT_ID = UUID("22222222-2222-4222-8222-222222222222")
GROUP_ID = UUID("33333333-3333-4333-8333-333333333333")
WEBHOOK_SECRET = "phase10-webhook-secret"
NOW = datetime.now(UTC)


class Auth:
    async def get_user(self, _token: str) -> AuthenticatedUser:
        return AuthenticatedUser(id=USER_ID, email="owner@example.com")


class Idempotency:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def execute(
        self,
        *,
        route: str,
        key: str,
        payload: dict[str, Any],
        operation: Callable[[], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        self.calls.append({"route": route, "key": key, "payload": payload})
        return await operation()


class Replay:
    async def reserve(self, _key: str, _ttl: int) -> bool:
        return True


class Audit:
    def __init__(self) -> None:
        self.events: list[Any] = []

    async def record(self, event: Any) -> None:
        self.events.append(event)


class Domain:
    def __init__(self, role: str) -> None:
        self.role = role

    async def require_workspace_role(self, **_kwargs: Any) -> str:
        return self.role


class Expansion:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    @staticmethod
    def _member(
        *,
        auth_user_id: str = USER_ID,
        role_key: str = "owner",
        status: str = "active",
    ) -> dict[str, Any]:
        return {
            "workspace_id": str(WORKSPACE_ID),
            "auth_user_id": auth_user_id,
            "role_key": role_key,
            "status": status,
            "invited_by_auth_user_id": None,
            "joined_at": NOW.isoformat(),
            "created_at": NOW.isoformat(),
            "updated_at": NOW.isoformat(),
        }

    async def overview(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("overview", kwargs))
        return {
            "workspace_id": str(WORKSPACE_ID),
            "members": [self._member()],
            "platform_catalog": [
                {
                    "platform_key": "threads",
                    "display_name": "Threads",
                    "adapter_key": "native.threads",
                    "capabilities": {"publish": True},
                    "supported_risk_classes": ["white_general"],
                    "maturity": "EXPERIMENTAL",
                    "live_write_enabled": False,
                    "configuration_source": "legacy_client",
                    "created_at": NOW.isoformat(),
                    "updated_at": NOW.isoformat(),
                }
            ],
            "workspace_platforms": [],
            "domain_groups": [],
            "risk_profiles": [],
            "usage": {
                "quotas": [],
                "unbounded_last_30_days": [],
            },
            "tariff_previews": [
                {
                    "tariff_key": "PRIVATE",
                    "name": "Private",
                    "description": "Private preview",
                    "availability": "future_preview",
                    "quota_defaults": {},
                    "entitlements": {},
                    "billing_enabled": False,
                    "created_at": NOW.isoformat(),
                    "updated_at": NOW.isoformat(),
                }
            ],
            "latest_saas_assessment": None,
            "public_saas_launch_allowed": False,
            "out_of_scope": [
                "public_registration",
                "online_subscription_payment",
                "production_billing",
            ],
            "generated_at": NOW.isoformat(),
        }

    async def manage_staff_member(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("staff", kwargs))
        return self._member(
            auth_user_id=str(kwargs["target_auth_user_id"]),
            role_key=kwargs["role_key"],
            status=kwargs["status"],
        )

    async def configure_risk_profile(
        self,
        **kwargs: Any,
    ) -> dict[str, Any]:
        self.calls.append(("risk", kwargs))
        raise AssertionError("Denied request must not reach the store")

    async def record_usage(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("usage", kwargs))
        payload = kwargs["payload"]
        return {
            "id": str(kwargs["event_id"]),
            "workspace_id": str(WORKSPACE_ID),
            "project_id": str(kwargs["project_id"]),
            "metric_key": payload["metric_key"],
            "quantity": payload["quantity"],
            "unit": payload["unit"],
            "source_type": payload["source_type"],
            "source_reference_hash": payload["source_reference_hash"],
            "idempotency_key": kwargs["idempotency_key"],
            "occurred_at": payload["occurred_at"],
            "metadata": payload["metadata"],
            "recorded_by_type": "service",
            "recorded_by_id": kwargs["actor_id"],
            "recorded_at": NOW.isoformat(),
        }

    async def assess_saas_hardening(
        self,
        **kwargs: Any,
    ) -> dict[str, Any]:
        self.calls.append(("assessment", kwargs))
        return {
            "id": str(kwargs["assessment_id"]),
            "workspace_id": str(WORKSPACE_ID),
            "status": "blocked",
            "checks": {"billing_disabled": True},
            "blockers": ["external_security_probe_required"],
            "public_launch_allowed": False,
            "idempotency_key": kwargs["idempotency_key"],
            "assessed_by_auth_user_id": USER_ID,
            "assessed_at": NOW.isoformat(),
        }


def _settings(*, enabled: bool = True) -> GatewaySettings:
    return GatewaySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "true",
            "NEW_API_ENABLED": "true",
            "DASHBOARD_BFF_ENABLED": "true",
            "DOMAIN_V2": "true",
            "ORCHESTRATOR_V3": "true",
            "PROJECT_BRAIN_V4": "true",
            "CONTENT_V3": "true",
            "PUBLICATION_V6": "true",
            "ATTRIBUTION_V7": "true",
            "TELEGRAM_V2": "true",
            "DASHBOARD_V3": "true",
            "WHITE_PILOTS_V9": "true",
            "EXPANSION_V10": str(enabled).lower(),
            "ATTRIBUTION_HASH_KEY": "privacy-key-" * 4,
            "ATTRIBUTION_SOURCE_KEYS": "meter.worker,meter.other",
            "CORS_ALLOW_ORIGINS": ORIGIN,
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
            "SUPABASE_SERVICE_KEY": "service-role-test",
            "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
            "AGENTS_API_TOKEN": "gateway-token",
            "WEBHOOK_SECRET": WEBHOOK_SECRET,
            "WEBHOOK_SIGNATURE_V2": "true",
            "TELEGRAM_BOT_TOKEN": "123456:telegram-token-value",
            "TELEGRAM_WEBHOOK_SECRET": "telegram_webhook_secret_123",
        }
    )


def _client(
    *,
    enabled: bool = True,
    role: str = "owner",
) -> tuple[TestClient, Expansion, Idempotency, Audit]:
    expansion = Expansion()
    idempotency = Idempotency()
    audit = Audit()
    app = create_app(
        _settings(enabled=enabled),
        dashboard_auth=Auth(),  # type: ignore[arg-type]
        idempotency_store=idempotency,  # type: ignore[arg-type]
        webhook_replay_store=Replay(),  # type: ignore[arg-type]
        security_audit_writer=audit,  # type: ignore[arg-type]
        domain_store=Domain(role),  # type: ignore[arg-type]
        expansion_store=expansion,  # type: ignore[arg-type]
    )
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set("ubt_access", "access-token", domain="expansion.example.com")
    return client, expansion, idempotency, audit


def _high_risk_payload(*, max_daily_publications: int = 5) -> dict[str, Any]:
    return {
        "profile_key": "bounded-high-risk",
        "title": "Bounded high-risk",
        "risk_class": "high_risk",
        "domain_group_id": str(GROUP_ID),
        "allowed_platforms": ["tiktok"],
        "autonomy_ceiling": "L1_APPROVED_RUNBOOK",
        "manual_approval_required": True,
        "max_daily_publications": max_daily_publications,
        "prohibited_actions": [
            "account_farming",
            "ban_circumvention",
            "cloaking",
        ],
        "status": "canary",
        "confirmation": "HIGH_RISK_PROFILE_APPROVED",
    }


def _usage_payload() -> dict[str, Any]:
    return {
        "project_id": str(PROJECT_ID),
        "source_key": "meter.worker",
        "metric_key": "publications.monthly",
        "quantity": "1.000000",
        "unit": "publication",
        "source_type": "publication",
        "source_reference": "provider/private-post-42",
        "occurred_at": NOW.isoformat(),
        "metadata": {"adapter": "tiktok", "input_tokens": 128},
    }


def test_expansion_routes_are_hidden_while_flag_is_off():
    client, expansion, _, _ = _client(enabled=False)
    response = client.get(f"/api/v1/workspaces/{WORKSPACE_ID}/expansion")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "expansion_v10_disabled"
    assert expansion.calls == []


def test_overview_is_manager_only_typed_and_keeps_public_saas_closed():
    client, expansion, _, _ = _client()
    response = client.get(f"/api/v1/workspaces/{WORKSPACE_ID}/expansion")

    assert response.status_code == 200, response.text
    assert response.json()["platform_catalog"][0]["maturity"] == "EXPERIMENTAL"
    assert response.json()["tariff_previews"][0]["billing_enabled"] is False
    assert response.json()["public_saas_launch_allowed"] is False
    assert expansion.calls[0][1]["workspace_id"] == WORKSPACE_ID

    viewer, _, _, _ = _client(role="viewer")
    denied = viewer.get(f"/api/v1/workspaces/{WORKSPACE_ID}/expansion")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "expansion_manager_required"


def test_staff_mutation_requires_origin_role_and_idempotency():
    client, expansion, idempotency, _ = _client()
    target = f"/api/v1/workspaces/{WORKSPACE_ID}/staff/{TARGET_ID}"
    payload = {"role_key": "editor", "status": "active"}

    no_origin = client.put(
        target,
        headers={"Idempotency-Key": "staff-change-01"},
        json=payload,
    )
    response = client.put(
        target,
        headers={
            "Origin": ORIGIN,
            "Idempotency-Key": "staff-change-02",
        },
        json=payload,
    )

    assert no_origin.status_code == 403
    assert response.status_code == 200, response.text
    assert response.json()["role_key"] == "editor"
    assert idempotency.calls[0]["key"] == "staff-change-02"
    assert [name for name, _ in expansion.calls] == ["staff"]

    editor, denied_store, _, _ = _client(role="editor")
    denied = editor.put(
        target,
        headers={"Origin": ORIGIN, "Idempotency-Key": "staff-change-03"},
        json=payload,
    )
    assert denied.status_code == 403
    assert denied_store.calls == []


def test_high_risk_profile_requires_owner_and_bounded_contract():
    target = (
        f"/api/v1/workspaces/{WORKSPACE_ID}"
        "/risk-profiles/bounded-high-risk"
    )
    admin, admin_store, _, _ = _client(role="admin")
    denied = admin.put(
        target,
        headers={"Origin": ORIGIN, "Idempotency-Key": "risk-profile-01"},
        json=_high_risk_payload(),
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "risk_profile_owner_required"
    assert admin_store.calls == []

    owner, owner_store, _, _ = _client()
    invalid = owner.put(
        target,
        headers={"Origin": ORIGIN, "Idempotency-Key": "risk-profile-02"},
        json=_high_risk_payload(max_daily_publications=6),
    )
    assert invalid.status_code == 422
    assert owner_store.calls == []


def test_usage_meter_requires_hmac_and_never_forwards_raw_reference():
    target = f"/api/v1/workspaces/{WORKSPACE_ID}/usage-events"
    client, expansion, idempotency, _ = _client()
    payload = _usage_payload()

    bearer = client.post(
        target,
        headers={
            "Authorization": "Bearer gateway-token",
            "Idempotency-Key": "usage-meter-01",
            "X-Usage-Source": "meter.worker",
        },
        json=payload,
    )
    assert bearer.status_code == 403
    assert bearer.json()["error"]["code"] == "signed_usage_event_required"

    raw_body = json.dumps(payload, separators=(",", ":")).encode()
    mismatch = client.post(
        target,
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": "usage-meter-02",
            "X-Usage-Source": "meter.other",
            **signed_webhook_headers(
                WEBHOOK_SECRET,
                raw_body,
                method="POST",
                target=target,
                nonce="phase10-meter-event-mismatch-0001",
            ),
        },
        content=raw_body,
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "usage_source_mismatch"

    signed = client.post(
        target,
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": "usage-meter-03",
            "X-Usage-Source": "meter.worker",
            **signed_webhook_headers(
                WEBHOOK_SECRET,
                raw_body,
                method="POST",
                target=target,
                nonce="phase10-meter-event-0001",
            ),
        },
        content=raw_body,
    )

    assert signed.status_code == 200, signed.text
    call = next(kwargs for name, kwargs in expansion.calls if name == "usage")
    serialized_call = json.dumps(call, default=str)
    serialized_audit = json.dumps(idempotency.calls, default=str)
    assert "provider/private-post-42" not in serialized_call
    assert "provider/private-post-42" not in serialized_audit
    assert len(call["payload"]["source_reference_hash"]) == 64
    assert signed.json()["source_reference_hash"] == (
        call["payload"]["source_reference_hash"]
    )


def test_saas_assessment_cannot_claim_public_launch():
    client, _, _, _ = _client()
    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/saas-hardening-assessments",
        headers={
            "Origin": ORIGIN,
            "Idempotency-Key": "saas-assessment-01",
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "blocked"
    assert response.json()["public_launch_allowed"] is False
    assert "external_security_probe_required" in response.json()["blockers"]
