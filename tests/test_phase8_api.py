"""API gates for Telegram V2, canonical reports and Dashboard V3."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.settings import GatewaySettings
from ubt_os.services.supabase_auth import AuthenticatedUser

ORIGIN = "https://dashboard.example.com"
USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
WORKSPACE_ID = UUID("11111111-1111-4111-8111-111111111111")
PROJECT_ID = UUID("22222222-2222-4222-8222-222222222222")
ALERT_ID = UUID("33333333-3333-4333-8333-333333333333")
REPORT_ID = UUID("44444444-4444-4444-8444-444444444444")
WEBHOOK_SECRET = "phase8_webhook_secret"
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


class Audit:
    async def record(self, _event: Any) -> None:
        return None


class Domain:
    async def require_workspace_role(self, **kwargs: Any) -> str:
        return "owner" if kwargs.get("write") else "viewer"


def _report(*, status: str = "generated") -> dict[str, Any]:
    return {
        "id": str(REPORT_ID),
        "workspace_id": str(WORKSPACE_ID),
        "project_id": str(PROJECT_ID),
        "report_type": "daily",
        "status": status,
        "period_start": (NOW - timedelta(days=1)).isoformat(),
        "period_end": NOW.isoformat(),
        "timezone": "UTC",
        "payload": (
            {
                "quality": {
                    "coverage": 1,
                    "missing_events": [],
                    "sample_size": 42,
                    "sample_sufficient": True,
                    "confidence": "high",
                }
            }
            if status == "generated"
            else {}
        ),
        "coverage": 1 if status == "generated" else None,
        "missing_events": [],
        "attribution_unknown": 0,
        "pending_conversions": 1,
        "sample_size": 42 if status == "generated" else 0,
        "confidence": "high" if status == "generated" else None,
        "requested_channel": "dashboard",
        "version": 2 if status == "generated" else 1,
        "error_summary": None,
        "created_at": NOW.isoformat(),
        "updated_at": NOW.isoformat(),
        "generated_at": NOW.isoformat() if status == "generated" else None,
    }


def _alert(*, status: str = "open", version: int = 1) -> dict[str, Any]:
    return {
        "id": str(ALERT_ID),
        "workspace_id": str(WORKSPACE_ID),
        "project_id": str(PROJECT_ID),
        "severity": "warning",
        "category": "budget",
        "entity_type": "project",
        "entity_id": str(PROJECT_ID),
        "reason_code": "budget_threshold",
        "message": "Budget threshold reached",
        "details": {"threshold_percent": 90},
        "status": status,
        "dedupe_key": "budget-threshold:project",
        "cause": "Daily spend reached 90 percent",
        "recommended_action": "Review spend before continuing",
        "version": version,
        "created_at": NOW.isoformat(),
        "updated_at": NOW.isoformat(),
        "acknowledged_at": NOW.isoformat() if status == "acknowledged" else None,
        "resolved_at": NOW.isoformat() if status == "resolved" else None,
    }


class Phase8:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def today(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("today", kwargs))
        return {
            "workspace_id": str(WORKSPACE_ID),
            "generated_at": NOW.isoformat(),
            "timezone": "UTC",
            "local_date": NOW.date().isoformat(),
            "waiting_decisions": 1,
            "paused_actions": 0,
            "publications_today": 2,
            "failed_jobs": 0,
            "account_health": {"total": 4, "impaired": 1},
            "budget_alerts": 1,
            "conversions_today": 7,
            "knowledge_updates": 3,
            "integration_issues": 0,
            "alerts": [
                {
                    key: value
                    for key, value in _alert().items()
                    if key
                    in {
                        "id",
                        "project_id",
                        "severity",
                        "category",
                        "message",
                        "cause",
                        "recommended_action",
                        "status",
                        "version",
                        "created_at",
                    }
                }
            ],
            "publications": [],
            "recommendations": ["Review spend before continuing"],
        }

    async def list_projects(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(("list_projects", kwargs))
        return [
            {
                "id": str(PROJECT_ID),
                "workspace_id": str(WORKSPACE_ID),
                "slug": "project-one",
                "name": "Project One",
                "description": "Canonical pilot",
                "status": "active",
                "created_at": NOW.isoformat(),
                "updated_at": NOW.isoformat(),
            }
        ]

    async def project_360(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("project_360", kwargs))
        return {
            "workspace_id": str(WORKSPACE_ID),
            "generated_at": NOW.isoformat(),
            "project": {
                "id": str(PROJECT_ID),
                "slug": "project-one",
                "name": "Project One",
                "description": "Canonical pilot",
                "status": "active",
            },
            "policy": None,
            "markets": [],
            "campaigns": [],
            "sources": [],
            "accounts": {
                "total": 0,
                "active": 0,
                "impaired": 0,
                "items": [],
            },
            "content": {
                "blueprints": 0,
                "masters": 0,
                "revisions": 0,
                "platform_variants": 0,
                "account_editions": 0,
            },
            "publications": {},
            "conversions": {
                "period_days": 30,
                "total": 0,
                "by_status": {},
                "attribution_unknown": 0,
            },
            "costs": {"period_days": 30, "by_currency": {}},
            "reports": [_report()],
            "project_brain": None,
            "alerts": [],
            "integration_health": [],
            "trends": {
                "conversions_7d": {
                    "current": 3,
                    "previous": 5,
                    "delta": -2,
                }
            },
        }

    async def list_alerts(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(("list_alerts", kwargs))
        return [_alert()]

    async def transition_alert(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("transition_alert", kwargs))
        return _alert(
            status=kwargs["target_status"],
            version=kwargs["expected_version"] + 1,
        )

    async def list_reports(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(("list_reports", kwargs))
        return [_report()]

    async def get_report(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("get_report", kwargs))
        return _report()

    async def schedule_report(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("schedule_report", kwargs))
        row = _report(status="queued")
        row["id"] = str(kwargs["report_id"])
        row["project_id"] = (
            str(kwargs["project_id"]) if kwargs["project_id"] else None
        )
        row["report_type"] = kwargs["report_type"]
        row["period_start"] = kwargs["period_start"].isoformat()
        row["period_end"] = kwargs["period_end"].isoformat()
        row["timezone"] = kwargs["timezone"]
        return row


class Telegram:
    def __init__(self) -> None:
        self.payloads: list[dict[str, Any]] = []

    async def handle_update(self, payload: dict[str, Any]) -> bool:
        self.payloads.append(payload)
        return False


def _settings(
    *,
    telegram: bool = True,
    dashboard: bool = True,
) -> GatewaySettings:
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
            "TELEGRAM_V2": str(telegram).lower(),
            "DASHBOARD_V3": str(dashboard).lower(),
            "TELEGRAM_BOT_TOKEN": "123456:test-bot-token",
            "TELEGRAM_WEBHOOK_SECRET": WEBHOOK_SECRET,
            "ATTRIBUTION_HASH_KEY": "privacy-key-" * 4,
            "CORS_ALLOW_ORIGINS": ORIGIN,
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
            "SUPABASE_SERVICE_KEY": "service-role-test",
            "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
            "AGENTS_API_TOKEN": "gateway-token",
        }
    )


def _client(
    *,
    telegram_enabled: bool = True,
    dashboard_enabled: bool = True,
) -> tuple[TestClient, Phase8, Telegram]:
    phase8 = Phase8()
    telegram = Telegram()
    app = create_app(
        _settings(
            telegram=telegram_enabled,
            dashboard=dashboard_enabled,
        ),
        dashboard_auth=Auth(),  # type: ignore[arg-type]
        idempotency_store=Idempotency(),  # type: ignore[arg-type]
        security_audit_writer=Audit(),  # type: ignore[arg-type]
        domain_store=Domain(),  # type: ignore[arg-type]
        phase8_store=phase8,  # type: ignore[arg-type]
        telegram_bot_service=telegram,  # type: ignore[arg-type]
    )
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set("ubt_access", "session", domain="dashboard.example.com")
    return client, phase8, telegram


def test_telegram_webhook_requires_telegram_secret_and_is_feature_gated():
    client, _, telegram = _client()
    denied = client.post("/api/v1/telegram/webhook", json={"update_id": 1})
    accepted = client.post(
        "/api/v1/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET},
        json={"update_id": 1},
    )
    assert denied.status_code == 401
    assert accepted.status_code == 200
    assert accepted.json() == {"ok": True, "duplicate": False}
    assert telegram.payloads == [{"update_id": 1}]

    disabled, _, _ = _client(telegram_enabled=False)
    response = disabled.post(
        "/api/v1/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET},
        json={"update_id": 2},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "telegram_v2_disabled"


def test_dashboard_v3_reads_typed_server_snapshots_and_actual_negative_delta():
    client, phase8, _ = _client()
    today = client.get(f"/api/v1/workspaces/{WORKSPACE_ID}/today")
    projects = client.get(f"/api/v1/workspaces/{WORKSPACE_ID}/projects")
    overview = client.get(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}/overview"
    )
    alerts = client.get(
        f"/api/v1/workspaces/{WORKSPACE_ID}/alerts?status=open"
    )

    assert today.status_code == 200, today.text
    assert today.json()["waiting_decisions"] == 1
    assert projects.json()["items"][0]["name"] == "Project One"
    assert overview.json()["trends"]["conversions_7d"]["delta"] == -2
    assert alerts.json()["items"][0]["cause"] == (
        "Daily spend reached 90 percent"
    )
    assert {name for name, _ in phase8.calls} >= {
        "today",
        "list_projects",
        "project_360",
        "list_alerts",
    }


def test_alert_mutation_and_report_schedule_use_server_state_and_idempotency():
    client, phase8, _ = _client()
    acknowledged = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/alerts/"
        f"{ALERT_ID}/acknowledge",
        headers={"Origin": ORIGIN, "Idempotency-Key": "alert-ack-phase8"},
        json={"expected_version": 1},
    )
    scheduled = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/reports",
        headers={"Origin": ORIGIN, "Idempotency-Key": "report-phase8-1"},
        json={
            "project_id": str(PROJECT_ID),
            "report_type": "weekly",
            "period_start": (NOW - timedelta(days=7)).isoformat(),
            "period_end": NOW.isoformat(),
            "timezone": "UTC",
        },
    )

    assert acknowledged.status_code == 200, acknowledged.text
    assert acknowledged.json()["status"] == "acknowledged"
    assert acknowledged.json()["version"] == 2
    assert scheduled.status_code == 200, scheduled.text
    assert scheduled.json()["status"] == "queued"
    assert scheduled.json()["report_type"] == "weekly"
    schedule_call = next(
        call for name, call in phase8.calls if name == "schedule_report"
    )
    assert schedule_call["requested_channel"] == "dashboard"
    assert schedule_call["delivery"] == {}


def test_dashboard_v3_routes_are_hidden_while_flag_is_off():
    client, phase8, _ = _client(dashboard_enabled=False)
    response = client.get(f"/api/v1/workspaces/{WORKSPACE_ID}/today")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "dashboard_v3_disabled"
    assert phase8.calls == []
