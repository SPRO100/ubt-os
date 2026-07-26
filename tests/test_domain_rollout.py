"""Deployment contracts for the Phase 2 canonical domain foundation."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import yaml

from ubt_os.cli.domain_foundation import verify_schema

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

    def limit(self, _count: int) -> FakeQuery:
        return self

    def execute(self) -> SimpleNamespace:
        if self.current_table == "roles":
            return SimpleNamespace(
                data=[
                    {"role_key": role}
                    for role in ("owner", "admin", "editor", "viewer")
                ]
            )
        if self.current_table == "monetization_models":
            return SimpleNamespace(
                data=[
                    {"model_key": model}
                    for model in (
                        "CPL",
                        "CPA",
                        "CPS",
                        "REV_SHARE",
                        "CPC",
                        "CPM",
                        "FIXED_REWARD",
                        "DIRECT_LEAD",
                        "MARGIN",
                        "SUBSCRIPTION",
                        "CUSTOM",
                    )
                ]
            )
        return SimpleNamespace(data=[])


def test_domain_schema_verifier_exposes_only_status_and_counts():
    query = FakeQuery()
    assert verify_schema(query) == {
        "domain_schema": "ok",
        "tenant_tables": 9,
        "required_roles": 4,
        "monetization_models": 11,
    }
    assert [table for table, _columns in query.calls] == [
        "workspaces",
        "workspace_members",
        "projects",
        "markets",
        "sources",
        "offers",
        "campaigns",
        "project_policies",
        "policy_versions",
        "roles",
        "monetization_models",
    ]


def test_domain_flag_is_api_only_hidden_and_disabled_by_default():
    compose = yaml.safe_load(
        (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    )
    api = compose["services"]["api"]["environment"]
    agents = compose["services"]["agents"]["environment"]
    guard = (
        ROOT / "dashboard" / "scripts" / "check-bff-bundle.mjs"
    ).read_text(encoding="utf-8")

    assert api["DOMAIN_V2"].endswith(":-false}")
    assert "DOMAIN_V2" not in agents
    assert "DOMAIN_V2" in guard
    assert "workspace_members" in guard
    assert "policy_versions" in guard


def test_domain_migration_and_deploy_scripts_are_guarded():
    apply_script = (
        ROOT / "scripts" / "apply-domain-foundation-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_script = (
        ROOT / "scripts" / "rollback-domain-foundation-migration.sh"
    ).read_text(encoding="utf-8")
    preflight = (
        ROOT / "scripts" / "domain-foundation-preflight.sh"
    ).read_text(encoding="utf-8")

    assert "DOMAIN_FOUNDATION_BACKUP_MANIFEST" in apply_script
    assert "sha256sum --check" in apply_script
    assert "16_domain_foundation.sql" in apply_script
    assert 'DOMAIN_V2:-}" != "false"' in rollback_script
    assert "CONFIRM_DOMAIN_FOUNDATION_ROLLBACK" in rollback_script
    assert "16_domain_foundation.rollback.sql" in rollback_script
    assert "REQUIRE_DOMAIN_V2" in preflight
    assert "python -m ubt_os.cli.domain_foundation" in preflight
    for script_name in ("deploy-all.sh", "deploy-dashboard.sh"):
        script = (ROOT / "scripts" / script_name).read_text(encoding="utf-8")
        assert (
            script.index("domain-foundation-preflight.sh")
            < script.index("docker compose")
        )
