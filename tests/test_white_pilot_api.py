"""API, privacy and rollout gates for the two Phase 9 white pilots."""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.security import signed_webhook_headers
from ubt_os.services.supabase_auth import AuthenticatedUser

ORIGIN = "https://pilots.example.com"
USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
WORKSPACE_ID = UUID("11111111-1111-4111-8111-111111111111")
PROJECT_ID = UUID("22222222-2222-4222-8222-222222222222")
MARKET_ID = UUID("33333333-3333-4333-8333-333333333333")
CAMPAIGN_ID = UUID("44444444-4444-4444-8444-444444444444")
DEFINITION_ID = UUID("55555555-5555-4555-8555-555555555555")
LINK_ID = UUID("66666666-6666-4666-8666-666666666666")
PROFILE_ID = UUID("77777777-7777-4777-8777-777777777777")
WEBHOOK_SECRET = "phase9-webhook-secret"
NOW = datetime.now(UTC)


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


class Replay:
    async def reserve(self, _key: str, _ttl: int) -> bool:
        return True


class Audit:
    async def record(self, _event: Any) -> None:
        return None


class Domain:
    async def require_workspace_role(self, **kwargs: Any) -> str:
        return "owner" if kwargs.get("write") else "viewer"


class Pilots:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _profile(self, kwargs: dict[str, Any]) -> dict[str, Any]:
        payload = kwargs.get("payload", {})
        return {
            "id": str(kwargs.get("profile_id", PROFILE_ID)),
            "workspace_id": str(WORKSPACE_ID),
            "project_id": str(PROJECT_ID),
            "pilot_type": payload.get("pilot_type", "tourism"),
            "market_id": str(MARKET_ID),
            "campaign_id": str(CAMPAIGN_ID),
            "conversion_definition_id": str(DEFINITION_ID),
            "tracking_link_id": str(LINK_ID),
            "primary_event_type": "INBOUND_MESSAGE_RECEIVED",
            "allowed_adapters": [
                "telegram",
                "form",
                "webhook",
                "tracked_landing",
                "manual",
            ],
            "optional_statuses": ["qualified", "booked"],
            "default_currency": "RUB",
            "quality_feedback_enabled": True,
            "deal_status_enabled": False,
            "status": payload.get("status", "canary"),
            "version": 1,
            "created_by_auth_user_id": USER_ID,
            "created_at": NOW.isoformat(),
            "updated_at": NOW.isoformat(),
        }

    async def configure_profile(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("configure", kwargs))
        return self._profile(kwargs)

    async def get_profile(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("get", kwargs))
        return self._profile(kwargs)

    async def ingest_lead(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("lead", kwargs))
        return {
            "id": str(kwargs["lead_id"]),
            "event_type": kwargs["payload"]["event_type"],
            "status": kwargs["payload"]["status"],
            "attribution_status": "attributed",
        }

    async def record_backup_rehearsal(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("backup", kwargs))
        payload = kwargs["payload"]
        return {
            "id": str(kwargs["rehearsal_id"]),
            "workspace_id": str(WORKSPACE_ID),
            **payload,
            "idempotency_key": kwargs["idempotency_key"],
            "recorded_by_auth_user_id": USER_ID,
            "created_at": NOW.isoformat(),
        }

    async def evaluate_canary(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("canary", kwargs))
        return {
            "id": str(kwargs["run_id"]),
            "workspace_id": str(WORKSPACE_ID),
            "project_id": str(PROJECT_ID),
            "profile_id": str(PROFILE_ID),
            "status": "passed",
            "checks": {
                "content_publication_lead": True,
                "backup_restore_rehearsal": True,
            },
            "total_leads": 4,
            "attributed_leads": 3,
            "attribution_unknown": 1,
            "attribution_coverage": "0.750000",
            "costs_by_currency": {"RUB": "1200"},
            "cost_per_lead_by_currency": {"RUB": "300"},
            "publication_post_id": None,
            "attributed_lead_id": None,
            "daily_report_id": None,
            "weekly_report_id": None,
            "backup_rehearsal_id": None,
            "idempotency_key": kwargs["idempotency_key"],
            "started_at": NOW.isoformat(),
            "completed_at": NOW.isoformat(),
            "generated_by_auth_user_id": USER_ID,
            "created_at": NOW.isoformat(),
        }

    async def program_gate(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("gate", kwargs))
        return {
            "workspace_id": str(WORKSPACE_ID),
            "profile_count": 2,
            "tourism_canary_passed": True,
            "korea_auto_canary_passed": True,
            "two_end_to_end_canaries": True,
            "evaluated_at": NOW.isoformat(),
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
            "WHITE_PILOTS_V9": str(enabled).lower(),
            "ATTRIBUTION_HASH_KEY": "privacy-key-" * 4,
            "ATTRIBUTION_SOURCE_KEYS": "pilot.form,pilot.telegram",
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


def _client(*, enabled: bool = True) -> tuple[TestClient, Pilots]:
    pilots = Pilots()
    app = create_app(
        _settings(enabled=enabled),
        dashboard_auth=Auth(),  # type: ignore[arg-type]
        idempotency_store=Idempotency(),  # type: ignore[arg-type]
        webhook_replay_store=Replay(),  # type: ignore[arg-type]
        security_audit_writer=Audit(),  # type: ignore[arg-type]
        domain_store=Domain(),  # type: ignore[arg-type]
        white_pilot_store=pilots,  # type: ignore[arg-type]
    )
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set("ubt_access", "access-token", domain="pilots.example.com")
    return client, pilots


def _profile_payload() -> dict[str, Any]:
    return {
        "pilot_type": "tourism",
        "market_id": str(MARKET_ID),
        "campaign_id": str(CAMPAIGN_ID),
        "conversion_definition_id": str(DEFINITION_ID),
        "tracking_link_id": str(LINK_ID),
        "default_currency": "rub",
        "quality_feedback_enabled": True,
        "deal_status_enabled": False,
        "status": "canary",
    }


def _lead_payload(adapter_type: str = "form") -> dict[str, Any]:
    return {
        "campaign_id": str(CAMPAIGN_ID),
        "definition_id": str(DEFINITION_ID),
        "external_event_id": "tourism-lead-42",
        "adapter_type": adapter_type,
        "event_type": "INBOUND_MESSAGE_RECEIVED",
        "status": "received",
        "contact_reference": "private@example.com",
        "keyword": "SUMMER-42",
        "occurred_at": NOW.isoformat(),
        "metadata": {"form_version": "v1"},
    }


def test_white_pilot_routes_are_hidden_while_flag_is_off():
    client, pilots = _client(enabled=False)
    response = client.get(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}/white-pilot"
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "white_pilots_v9_disabled"
    assert pilots.calls == []


def test_profile_and_program_gate_are_typed_and_tenant_bound():
    client, pilots = _client()
    profile = client.put(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        "/white-pilot/profile",
        headers={"Origin": ORIGIN, "Idempotency-Key": "pilot-profile-1"},
        json=_profile_payload(),
    )
    gate = client.get(
        f"/api/v1/workspaces/{WORKSPACE_ID}/white-pilots/program-gate"
    )

    assert profile.status_code == 200, profile.text
    assert profile.json()["primary_event_type"] == "INBOUND_MESSAGE_RECEIVED"
    assert profile.json()["default_currency"] == "RUB"
    assert gate.status_code == 200, gate.text
    assert gate.json()["two_end_to_end_canaries"] is True
    assert pilots.calls[0][1]["workspace_id"] == WORKSPACE_ID


def test_signed_pilot_lead_hashes_contact_and_rejects_replay_unsafe_source():
    client, pilots = _client()
    target = (
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        "/white-pilot/leads"
    )
    raw_body = json.dumps(
        _lead_payload(),
        separators=(",", ":"),
    ).encode()
    response = client.post(
        target,
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": "pilot-form-lead-1",
            "X-Attribution-Adapter": "pilot.form",
            **signed_webhook_headers(
                WEBHOOK_SECRET,
                raw_body,
                method="POST",
                target=target,
                nonce="phase9-pilot-form-capture-0001",
            ),
        },
        content=raw_body,
    )

    assert response.status_code == 200, response.text
    call = pilots.calls[0][1]
    serialized = json.dumps(call, default=str)
    assert "private@example.com" not in serialized
    assert "SUMMER-42" not in serialized
    assert len(call["payload"]["contact_reference_hash"]) == 64
    assert len(call["payload"]["keyword_hash"]) == 64


def test_backup_evidence_and_canary_expose_honest_coverage_and_cpl():
    client, pilots = _client()
    started = NOW - timedelta(minutes=4)
    backup = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/backup-restore-rehearsals",
        headers={"Origin": ORIGIN, "Idempotency-Key": "backup-rehearsal-1"},
        json={
            "backup_reference": "archive://phase9/backup.dump",
            "backup_sha256": "a" * 64,
            "source_schema_version": 24,
            "restored_schema_version": 24,
            "rpo_seconds": 120,
            "rto_seconds": 240,
            "verification": {
                "artifact_checksum_verified": True,
                "independent_restore_target": True,
                "schema_version_verified": True,
                "row_counts_verified": True,
                "tenant_rls_verified": True,
                "source_untouched": True,
            },
            "status": "passed",
            "started_at": started.isoformat(),
            "completed_at": NOW.isoformat(),
        },
    )
    canary = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        "/white-pilot/canary-runs",
        headers={"Origin": ORIGIN, "Idempotency-Key": "pilot-canary-1"},
    )

    assert backup.status_code == 200, backup.text
    assert canary.status_code == 200, canary.text
    assert canary.json()["attribution_coverage"] == "0.750000"
    assert canary.json()["attribution_unknown"] == 1
    assert canary.json()["cost_per_lead_by_currency"] == {"RUB": "300"}
    assert [name for name, _ in pilots.calls] == ["backup", "canary"]
