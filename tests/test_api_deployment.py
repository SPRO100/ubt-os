"""Static deployment-contract checks for the versioned API gateway."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_compose_keeps_gateway_internal_and_feature_flagged():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    api = compose["services"]["api"]
    nginx = compose["services"]["nginx"]

    assert api["command"] == ["python", "-m", "ubt_os.api"]
    assert api["expose"] == ["8081"]
    assert "ports" not in api
    assert api["environment"]["NEW_API_ENABLED"].endswith(":-false}")
    assert api["environment"]["LEGACY_API_BASE_URL"].endswith(
        ":-http://agents:8080}"
    )
    assert "api" in nginx["depends_on"]
    assert "SUPABASE_PUBLISHABLE_KEY" in api["environment"]
    assert "SUPABASE_SERVICE_KEY" in api["environment"]
    assert "SUPABASE_DATA_TIMEOUT_SECONDS" in api["environment"]
    assert "SUPABASE_DATA_MAX_RESPONSE_BYTES" in api["environment"]
    assert api["environment"]["SESSION_COOKIE_SECURE"].endswith(":-true}")
    assert "DASHBOARD_ALLOWED_USER_IDS" in api["environment"]
    assert (
        "DASHBOARD_ALLOWED_USER_IDS"
        not in compose["services"]["agents"]["environment"]
    )
    assert api["environment"]["N8N_API_BASE_URL"].endswith(
        ":-http://n8n:5678/api/v1}"
    )
    assert "N8N_API_KEY" in api["environment"]
    assert "N8N_API_KEY" not in compose["services"]["agents"]["environment"]


def test_nginx_routes_api_v1_to_gateway_before_legacy_regex():
    config = (ROOT / "deploy" / "nginx.conf").read_text(encoding="utf-8")
    login_location = config.index("location = /api/v1/auth/login")
    gateway_location = config.index("location ^~ /api/v1/")
    legacy_location = config.index("location ~* ^/(run|strategy")

    assert login_location < gateway_location
    assert gateway_location < legacy_location
    assert "proxy_pass http://api:8081;" in config
    assert "client_max_body_size 15m;" in config
    assert "zone=auth_login:10m rate=5r/m;" in config
    assert "location = /api/v1/auth/login" in config
    assert "client_max_body_size 16k;" in config


def test_dashboard_bff_client_rollout_is_disabled_by_default():
    env_example = (ROOT / "dashboard" / ".env.example").read_text(encoding="utf-8")
    accounts = (
        ROOT / "dashboard" / "src" / "components" / "sections" / "Accounts.jsx"
    ).read_text(encoding="utf-8")
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )

    assert "VITE_DASHBOARD_BFF_ENABLED=false" in env_example
    assert "AGENTS_SERVER" not in accounts
    assert "agentsHeaders" not in accounts
    assert "npm run check:bff-bundle" in workflow


def test_n8n_browser_proxy_is_explicitly_legacy_until_bff_parity():
    config = (ROOT / "deploy" / "nginx.conf").read_text(encoding="utf-8")
    bundle_guard = (
        ROOT / "dashboard" / "scripts" / "check-bff-bundle.mjs"
    ).read_text(encoding="utf-8")

    assert "LEGACY ROLLBACK: browser → n8n REST API" in config
    assert "location /n8n-api/" in config
    assert "n8n_api_key" in bundle_guard
    assert "X-N8N-API-KEY" in bundle_guard
