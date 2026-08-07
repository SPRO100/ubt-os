"""The capability read must not turn silence into reassurance, same as /health/integrations."""
from __future__ import annotations

from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.failure_model import Capability, IntegrationMaturityRegistry, Maturity, MaturityEvidence
from ubt_os.services.health import DependencyHealth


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


URL = "/api/v1/health/capabilities"


def test_an_unassessed_deployment_does_not_report_a_clean_bill_of_health() -> None:
    with _client() as client:
        body = client.get(URL, headers=_headers()).json()

    assert body["declared"] is False
    assert body["capabilities"] == {}


def test_an_empty_registry_is_still_undeclared() -> None:
    with _client(IntegrationMaturityRegistry()) as client:
        body = client.get(URL, headers=_headers()).json()

    assert body["declared"] is False


def test_every_closed_capability_is_reported_even_with_nothing_declared_for_it() -> None:
    registry = IntegrationMaturityRegistry()
    registry.declare("anthropic", Maturity.STABLE, evidence=_evidence(), capabilities=frozenset({Capability.LANGUAGE}))

    with _client(registry) as client:
        body = client.get(URL, headers=_headers()).json()

    assert body["declared"] is True
    assert set(body["capabilities"]) == {capability.value for capability in Capability}
    assert body["capabilities"]["language"]["available"] is True
    assert body["capabilities"]["research"]["available"] is False
    assert body["capabilities"]["research"]["reason"] == "no_integration_registered"


def test_a_capability_served_only_by_an_experimental_integration_names_the_blocker() -> None:
    registry = IntegrationMaturityRegistry()
    registry.declare("higgsfield", Maturity.EXPERIMENTAL, capabilities=frozenset({Capability.MEDIA}))

    with _client(registry) as client:
        body = client.get(URL, headers=_headers()).json()

    media = body["capabilities"]["media"]
    assert media["available"] is False
    assert media["blocking"] == ["higgsfield"]
    assert media["requires_external"] is True


def test_the_read_is_protected() -> None:
    with _client(IntegrationMaturityRegistry()) as client:
        response = client.get(URL)

    assert response.status_code in {401, 403}


def _evidence() -> MaturityEvidence:
    return MaturityEvidence(verified_at_tick=1, successful_operations=25, observed_failures=0, runtime_verified=True)
