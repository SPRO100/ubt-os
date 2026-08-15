"""Proves `create_app()` actually installs the real resolver.

Every other control-surfaces test either configures no Supabase credentials
(so `control_surface_resolver` correctly stays `None`, the pre-existing
fail-closed behavior) or overrides it directly on `app.state`. Neither path
would catch someone accidentally deleting the wiring in `app.py` -- this is
the one test that would.
"""
from __future__ import annotations

from ubt_os.api.app import create_app
from ubt_os.api.settings import GatewaySettings
from ubt_os.services.control_surface_resolver import ProductionControlSurfaceResolver
from ubt_os.services.health import DependencyHealth


def _settings(**overrides: str) -> GatewaySettings:
    environ = {
        "SECURITY_STRICT_AUTH": "true",
        "NEW_API_ENABLED": "true",
        "AGENTS_API_TOKEN": "gateway-token",
        "CORS_ALLOW_ORIGINS": "https://app.example.com",
        "MAX_REQUEST_BODY_BYTES": "4096",
        "LEGACY_API_BASE_URL": "http://legacy.internal:8080",
    }
    environ.update(overrides)
    return GatewaySettings.from_env(environ)


def test_the_real_resolver_is_installed_when_supabase_is_configured() -> None:
    settings = _settings(SUPABASE_URL="https://project.supabase.co", SUPABASE_SERVICE_KEY="service-role-test")
    app = create_app(settings, dependency_checker=lambda: DependencyHealth(supabase="ok", redis="ok"))

    assert isinstance(app.state.control_surface_resolver, ProductionControlSurfaceResolver)


def test_the_resolver_stays_unset_without_supabase_credentials() -> None:
    """Unchanged pre-existing behavior: the router's own `resolver is None`
    branch handles this honestly (`control_surface_resolver_unavailable`).
    """
    settings = _settings()
    app = create_app(settings, dependency_checker=lambda: DependencyHealth(supabase="ok", redis="ok"))

    assert app.state.control_surface_resolver is None


def test_an_explicit_resolver_override_is_never_replaced() -> None:
    settings = _settings(SUPABASE_URL="https://project.supabase.co", SUPABASE_SERVICE_KEY="service-role-test")
    sentinel = object()
    app = create_app(
        settings,
        dependency_checker=lambda: DependencyHealth(supabase="ok", redis="ok"),
        control_surface_resolver=sentinel,  # type: ignore[arg-type]
    )

    assert app.state.control_surface_resolver is sentinel
