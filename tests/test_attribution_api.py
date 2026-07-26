"""API gates and privacy contracts for Phase 7 attribution."""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.security import signed_webhook_headers
from ubt_os.services.supabase_auth import AuthenticatedUser

ORIGIN = "https://track.example.com"
USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
WORKSPACE_ID = UUID("11111111-1111-4111-8111-111111111111")
PROJECT_ID = UUID("22222222-2222-4222-8222-222222222222")
DEFINITION_ID = UUID("33333333-3333-4333-8333-333333333333")
CLICK_ID = UUID("44444444-4444-4444-8444-444444444444")
WEBHOOK_SECRET = "phase7-webhook-secret"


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
    def __init__(self) -> None:
        self.keys: set[str] = set()

    async def reserve(self, key: str, _ttl: int) -> bool:
        if key in self.keys:
            return False
        self.keys.add(key)
        return True


class Audit:
    async def record(self, _event: Any) -> None:
        return None


class Domain:
    async def require_workspace_role(self, **kwargs: Any) -> str:
        if kwargs.get("write") is False:
            return "viewer"
        return "owner"


class Attribution:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def record_click(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("record_click", kwargs))
        return {
            "click_id": str(CLICK_ID),
            "destination_url": "https://offer.example/path?fixed=1",
            "allowed_subids": ["subid", "promo_code"],
            "qualified": True,
            "rate_limited": False,
            "duplicate": False,
        }

    async def create_link(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("create_link", kwargs))
        return {
            "id": str(kwargs["link_id"]),
            "slug": kwargs["payload"]["slug"],
            "status": kwargs["payload"]["status"],
        }

    async def ingest_conversion(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("ingest_conversion", kwargs))
        return {
            "conversion": {
                "id": str(kwargs["conversion_id"]),
                "status": kwargs["payload"]["status"],
            },
            "attribution": {"attribution_status": "attributed"},
            "payout": None,
        }

    async def list_provider_candidates(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(("list_provider_candidates", kwargs))
        return [
            {
                "id": "55555555-5555-4555-8555-555555555555",
                "provider_key": "stable.low",
                "category": "llm",
                "price_per_unit": "2",
                "currency": "RUB",
                "quality_score": "90",
                "latency_ms": 100,
                "success_rate": "0.99",
                "supported_formats": ["json"],
                "limits": {"max_units": 10},
                "health": "healthy",
                "maturity": "STABLE",
                "approval_threshold_amount": "10",
            }
        ]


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
            "ATTRIBUTION_V7": str(enabled).lower(),
            "ATTRIBUTION_HASH_KEY": "privacy-key-" * 4,
            "ATTRIBUTION_SOURCE_KEYS": "canonical.s2s,telegram.bot",
            "CORS_ALLOW_ORIGINS": ORIGIN,
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
            "SUPABASE_SERVICE_KEY": "service-role-test",
            "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
            "AGENTS_API_TOKEN": "gateway-token",
            "WEBHOOK_SECRET": WEBHOOK_SECRET,
            "WEBHOOK_SIGNATURE_V2": "true",
        }
    )


def _client(*, enabled: bool = True) -> tuple[TestClient, Attribution]:
    attribution = Attribution()
    app = create_app(
        _settings(enabled=enabled),
        dashboard_auth=Auth(),  # type: ignore[arg-type]
        idempotency_store=Idempotency(),  # type: ignore[arg-type]
        webhook_replay_store=Replay(),  # type: ignore[arg-type]
        security_audit_writer=Audit(),  # type: ignore[arg-type]
        domain_store=Domain(),  # type: ignore[arg-type]
        attribution_store=attribution,  # type: ignore[arg-type]
    )
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set("ubt_access", "access-token", domain="track.example.com")
    return client, attribution


def _conversion_payload() -> dict[str, Any]:
    return {
        "definition_id": str(DEFINITION_ID),
        "external_event_id": "booking-42",
        "source_key": "canonical.s2s",
        "click_id": str(CLICK_ID),
        "attribution_key": "raw-private-attribution-key",
        "event_key": "APPLICATION_RECEIVED",
        "status": "pending",
        "occurred_at": datetime.now(UTC).isoformat(),
        "event_data": {"form": "korea-auto"},
    }


def test_attribution_routes_are_hidden_while_flag_is_off():
    client, attribution = _client(enabled=False)
    response = client.get(
        "/r/offer-42",
        headers={"Host": "track.example.com"},
        follow_redirects=False,
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "attribution_v7_disabled"
    assert attribution.calls == []


def test_public_redirect_stores_only_hmac_metadata_and_filters_subids():
    client, attribution = _client()
    response = client.get(
        "/r/offer-42?subid=partner-7&promo_code=SUMMER"
        "&attribution_key=private-key&utm_source=tiktok&evil=drop",
        headers={
            "Host": "track.example.com",
            "User-Agent": "Mozilla/5.0 Chrome/120.0",
            "X-Request-Id": "edge-request-1",
            "Referer": "https://social.example/private?token=hidden",
        },
        follow_redirects=False,
    )

    assert response.status_code == 307
    location = response.headers["location"]
    assert "ubt_click_id=44444444-4444-4444-8444-444444444444" in location
    assert "subid=partner-7" in location
    assert "promo_code=SUMMER" in location
    assert "evil=" not in location
    assert "attribution_key" not in location
    assert response.headers["x-robots-tag"] == "noindex, nofollow"

    name, call = attribution.calls[0]
    assert name == "record_click"
    assert len(call["fingerprint_hash"]) == 64
    assert len(call["attribution_key_hash"]) == 64
    serialized = json.dumps(call, default=str)
    assert "private-key" not in serialized
    assert "Mozilla/5.0" not in serialized
    assert "/private" not in serialized


def test_manual_conversion_hashes_private_attribution_key_before_audit_and_rpc():
    client, attribution = _client()
    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}/conversions",
        headers={"Origin": ORIGIN, "Idempotency-Key": "manual-conversion-1"},
        json=_conversion_payload(),
    )

    assert response.status_code == 200, response.text
    call = attribution.calls[0][1]
    assert call["actor_type"] == "user"
    assert call["payload"]["ingestion_method"] == "manual"
    assert len(call["payload"]["attribution_key_hash"]) == 64
    assert "attribution_key" not in call["payload"]
    assert "raw-private-attribution-key" not in response.text


def test_signed_postback_requires_hmac_allowlist_and_rejects_replay():
    client, attribution = _client()
    target = (
        f"/api/v1/workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}"
        "/postbacks/conversions"
    )
    raw_body = json.dumps(
        _conversion_payload(),
        separators=(",", ":"),
    ).encode()
    headers = {
        "Content-Type": "application/json",
        "Idempotency-Key": "signed-conversion-1",
        "X-Attribution-Adapter": "canonical.s2s",
        **signed_webhook_headers(
            WEBHOOK_SECRET,
            raw_body,
            method="POST",
            target=target,
            nonce="phase7-signed-conversion-0001",
        ),
    }

    first = client.post(target, headers=headers, content=raw_body)
    replay = client.post(target, headers=headers, content=raw_body)

    assert first.status_code == 200, first.text
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "webhook_replay_detected"
    call = attribution.calls[0][1]
    assert call["actor_type"] == "adapter"
    assert call["actor_id"] == "canonical.s2s"
    assert call["payload"]["ingestion_method"] == "signed_postback"


def test_provider_preview_uses_canonical_catalog_and_returns_approval_signal():
    client, attribution = _client()
    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_ID}/provider-routing/preview",
        headers={"Origin": ORIGIN},
        json={
            "category": "llm",
            "output_format": "json",
            "units": "5",
            "currency": "rub",
            "minimum_quality": "80",
            "minimum_success_rate": "0.95",
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["data"] == {
        "provider_id": "55555555-5555-4555-8555-555555555555",
        "provider_key": "stable.low",
        "estimated_amount": "10",
        "currency": "RUB",
        "approval_required": True,
        "rationale": [
            "all_required_constraints_satisfied",
            "minimum_estimated_cost",
            "deterministic_tiebreak",
        ],
    }
    assert attribution.calls[0][0] == "list_provider_candidates"
