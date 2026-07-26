"""Deployment contracts for durable audit and Telegram identity groundwork."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import yaml

from ubt_os.cli.security_foundation import verify_schema

ROOT = Path(__file__).resolve().parents[1]


class FakeQuery:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.current_table = ""

    def table(self, name: str) -> FakeQuery:
        self.current_table = name
        return self

    def select(self, columns: str) -> FakeQuery:
        self.calls.append((self.current_table, columns))
        return self

    def limit(self, count: int) -> FakeQuery:
        assert count == 1
        return self

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=[])


def test_security_foundation_schema_verifier_exposes_only_status():
    query = FakeQuery()
    assert verify_schema(query) == {
        "audit_schema": "ok",
        "telegram_identity_schema": "ok",
    }
    assert [table for table, _columns in query.calls] == [
        "security_audit_events",
        "telegram_identity_bindings",
    ]


def test_security_audit_flag_is_server_only_and_disabled_by_default():
    compose = yaml.safe_load(
        (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    )
    api = compose["services"]["api"]["environment"]
    agents = compose["services"]["agents"]["environment"]
    guard = (
        ROOT / "dashboard" / "scripts" / "check-bff-bundle.mjs"
    ).read_text(encoding="utf-8")

    assert api["SECURITY_AUDIT_V2"].endswith(":-false}")
    assert "SECURITY_AUDIT_V2" not in agents
    assert "SECURITY_AUDIT_V2" in guard
    assert "security_audit_events" in guard
    assert "telegram_identity_bindings" in guard


def test_security_foundation_preflight_is_staged_and_schema_aware():
    preflight = (
        ROOT / "scripts" / "security-foundation-preflight.sh"
    ).read_text(encoding="utf-8")

    assert "REQUIRE_SECURITY_AUDIT_V2" in preflight
    assert "SUPABASE_SERVICE_KEY is required" in preflight
    assert "python -m ubt_os.cli.security_foundation" in preflight
    for script_name in ("deploy-all.sh", "deploy-dashboard.sh"):
        script = (ROOT / "scripts" / script_name).read_text(encoding="utf-8")
        assert (
            script.index("security-foundation-preflight.sh")
            < script.index("docker compose")
        )
