"""Static deployment boundaries for signed webhook rollout."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_signed_webhook_settings_are_wired_only_to_server_services():
    compose = yaml.safe_load(
        (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    )
    api = compose["services"]["api"]["environment"]
    agents = compose["services"]["agents"]["environment"]
    guard = (
        ROOT / "dashboard" / "scripts" / "check-bff-bundle.mjs"
    ).read_text(encoding="utf-8")

    for environment in (api, agents):
        assert environment["WEBHOOK_SIGNATURE_V2"].endswith(":-false}")
        assert environment["WEBHOOK_MAX_CLOCK_SKEW_SECONDS"].endswith(
            ":-300}"
        )
        assert environment["WEBHOOK_REPLAY_TTL_SECONDS"].endswith(":-660}")
    assert "WEBHOOK_SECRET" in guard
    assert "WEBHOOK_SIGNATURE_V2" in guard
    assert "X-Webhook-Nonce" in guard


def test_deploy_runs_webhook_preflight_before_mutating_services():
    for script_name in ("deploy-all.sh", "deploy-dashboard.sh"):
        script = (ROOT / "scripts" / script_name).read_text(encoding="utf-8")
        preflight = script.index("webhook-signature-preflight.sh")
        compose = script.index("docker compose")
        assert preflight < compose


def test_webhook_preflight_has_staged_and_enforced_gates():
    script = (
        ROOT / "scripts" / "webhook-signature-preflight.sh"
    ).read_text(encoding="utf-8")

    assert "REQUIRE_WEBHOOK_SIGNATURE_V2" in script
    assert "WEBHOOK_SECRET or AGENTS_API_TOKEN is required" in script
    assert "WEBHOOK_SECRET is required" in script
    assert "REDIS_URL or REDIS_PASSWORD is required" in script
    assert "WEBHOOK_MAX_CLOCK_SKEW_SECONDS * 2 + 60" in script
    assert "WEBHOOK_REPLAY_TTL_SECONDS < minimum_replay_ttl" in script
