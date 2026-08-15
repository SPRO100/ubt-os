"""The integration-maturity read must not turn silence into reassurance."""
from __future__ import annotations

from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.failure_model import IntegrationMaturityRegistry, Maturity, MaturityEvidence
from ubt_os.services.health import DependencyHealth
from ubt_os.services.supabase_auth import AuthenticatedUser

USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"


class _DashboardAuth:
    async def get_user(self, _token: str) -> AuthenticatedUser:
        return AuthenticatedUser(id=USER_ID, email="owner@example.com")


def _settings() -> GatewaySettings:
    return GatewaySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "true",
            "NEW_API_ENABLED": "true",
            "AGENTS_API_TOKEN": "gateway-token",
            "CORS_ALLOW_ORIGINS": "https://app.example.com",
            "MAX_REQUEST_BODY_BYTES": "4096",
            "LEGACY_API_BASE_URL": "http://legacy.internal:8080",
        }
    )


def _client(registry: object | None = None) -> TestClient:
    app = create_app(
        _settings(),
        dependency_checker=lambda: DependencyHealth(supabase="ok", redis="ok"),
    )
    if registry is not None:
        app.state.integration_maturity = registry
    return TestClient(app)


def _headers() -> dict[str, str]:
    return {"Authorization": "Bearer gateway-token"}


URL = "/api/v1/health/integrations"


def test_an_unassessed_deployment_does_not_report_a_clean_bill_of_health() -> None:
    """No registry and an empty one both list nothing; only one is reassuring."""
    with _client() as client:
        body = client.get(URL, headers=_headers()).json()

    assert body["declared"] is False
    assert body["items"] == []


def test_an_empty_registry_is_still_undeclared() -> None:
    with _client(IntegrationMaturityRegistry()) as client:
        body = client.get(URL, headers=_headers()).json()

    assert body["declared"] is False


def test_declared_integrations_are_reported_with_their_maturity() -> None:
    registry = IntegrationMaturityRegistry()
    registry.declare("video-generation", Maturity.EXPERIMENTAL)
    registry.declare(
        "object-storage",
        Maturity.STABLE,
        evidence=MaturityEvidence(
            verified_at_tick=1,
            successful_operations=25,
            observed_failures=0,
            runtime_verified=True,
        ),
    )

    with _client(registry) as client:
        body = client.get(URL, headers=_headers()).json()

    assert body["declared"] is True
    by_name = {item["integration"]: item for item in body["items"]}
    assert by_name["video-generation"]["maturity"] == Maturity.EXPERIMENTAL.value
    assert by_name["video-generation"]["may_take_production_traffic"] is False
    assert by_name["object-storage"]["may_take_production_traffic"] is True


def test_the_read_is_protected() -> None:
    with _client(IntegrationMaturityRegistry()) as client:
        response = client.get(URL)

    assert response.status_code in {401, 403}


def test_the_dashboards_own_cookie_session_can_read_it_too() -> None:
    """The browser never holds a Bearer token (credentials: 'same-origin'
    only) -- before `require_authenticated_or_dashboard_session`, a signed-in
    owner's dashboard could never actually load this read, 401 every time.
    """
    settings = GatewaySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "true",
            "NEW_API_ENABLED": "true",
            "AGENTS_API_TOKEN": "gateway-token",
            "CORS_ALLOW_ORIGINS": "https://app.example.com",
            "MAX_REQUEST_BODY_BYTES": "4096",
            "LEGACY_API_BASE_URL": "http://legacy.internal:8080",
            "DASHBOARD_BFF_ENABLED": "true",
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
            "SUPABASE_SERVICE_KEY": "service-role-test",
            "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
        }
    )
    app = create_app(
        settings,
        dependency_checker=lambda: DependencyHealth(supabase="ok", redis="ok"),
        dashboard_auth=_DashboardAuth(),
    )
    app.state.integration_maturity = IntegrationMaturityRegistry()
    with TestClient(app) as client:
        client.cookies.set("ubt_access", "access-token")
        response = client.get(URL)

    assert response.status_code == 200
    assert response.json()["declared"] is False
