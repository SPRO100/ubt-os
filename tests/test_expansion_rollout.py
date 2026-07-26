"""Static rollout, scope and rollback gates for Phase 10."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_phase10_migration_requires_backup_dark_flag_and_confirmation():
    apply_script = (
        ROOT / "scripts" / "apply-phase10-expansion-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_script = (
        ROOT / "scripts" / "rollback-phase10-expansion-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_sql = (
        ROOT / "deploy" / "25_expansion_saas_hardening.rollback.sql"
    ).read_text(encoding="utf-8")

    assert "PHASE10_BACKUP_MANIFEST" in apply_script
    assert "sha256sum --check" in apply_script
    assert 'EXPANSION_V10:-false}" != "false"' in apply_script
    assert 'EXPANSION_V10:-}" != "false"' in rollback_script
    assert "CONFIRM_PHASE10_ROLLBACK" in rollback_script
    assert "drop-empty-expansion-schema" in rollback_script
    assert "25_expansion_saas_hardening.rollback.sql" in rollback_script
    assert "contains history" in rollback_sql
    assert "DROP TABLE IF EXISTS campaigns" not in rollback_sql
    assert "DROP TABLE IF EXISTS workspace_members" not in rollback_sql


def test_phase10_environment_defaults_are_inert_everywhere():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    env_template = (ROOT / ".env.template").read_text(encoding="utf-8")
    production_env = (
        ROOT / "deploy" / "production.env.example"
    ).read_text(encoding="utf-8")
    dashboard_bff = (
        ROOT / "dashboard" / ".env.bff"
    ).read_text(encoding="utf-8")
    dashboard_example = (
        ROOT / "dashboard" / ".env.example"
    ).read_text(encoding="utf-8")

    assert compose.count("${EXPANSION_V10:-false}") >= 2
    assert "EXPANSION_V10=false" in env_template
    assert "EXPANSION_V10=false" in production_env
    assert "VITE_EXPANSION_V10=false" in dashboard_bff
    assert "VITE_EXPANSION_V10=false" in dashboard_example


def test_phase10_runbook_keeps_platform_risk_and_saas_claims_honest():
    adr = (
        ROOT / "docs" / "adr" / "0025-controlled-expansion-saas-hardening.md"
    ).read_text(encoding="utf-8")
    runbook = (
        ROOT / "docs" / "runbooks" / "expansion-v10-rollout.md"
    ).read_text(encoding="utf-8")
    combined = f"{adr}\n{runbook}"

    for value in (
        "EXPERIMENTAL",
        "CANARY",
        "STABLE",
        "shadow",
        "Threads",
        "HIGH_RISK_PROFILE_APPROVED",
        "account_farming",
        "ban_circumvention",
        "cloaking",
        "Supabase Auth UUID",
        "Usage metering",
        "billing_enabled=false",
        "public_launch_allowed=false",
        "external security probe",
        "Runtime rollback",
        "Empty-only schema compensation",
    ):
        assert value.lower() in combined.lower()

    assert "публичная регистрация" in combined.lower()
    assert "production billing" in combined.lower()
    assert "high-risk режим не разрешает обход" in combined.lower()
    assert "восстанавливайте поверх production" in combined.lower()
