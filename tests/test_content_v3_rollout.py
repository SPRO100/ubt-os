"""Статические deployment-гейты Content 3.0 Phase 5."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_phase5_scripts_require_backup_disabled_flag_and_confirmation():
    apply_script = (
        ROOT / "scripts" / "apply-phase5-content-v3-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_script = (
        ROOT / "scripts" / "rollback-phase5-content-v3-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_sql = (
        ROOT / "deploy" / "20_content_v3.rollback.sql"
    ).read_text(encoding="utf-8")

    assert "PHASE5_BACKUP_MANIFEST" in apply_script
    assert "sha256sum --check" in apply_script
    assert 'CONTENT_V3:-false}" != "false"' in apply_script
    assert 'CONTENT_V3:-}" != "false"' in rollback_script
    assert "CONFIRM_PHASE5_ROLLBACK" in rollback_script
    assert "20_content_v3.rollback.sql" in rollback_script
    assert "contains history" in rollback_sql
    assert "DROP TABLE IF EXISTS content_plans" not in rollback_sql
    assert "DROP TABLE IF EXISTS creative_assets" not in rollback_sql


def test_phase5_compose_and_environment_defaults_are_inert():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    env_template = (ROOT / ".env.template").read_text(encoding="utf-8")
    production_env = (
        ROOT / "deploy" / "production.env.example"
    ).read_text(encoding="utf-8")

    assert "${CONTENT_V3:-false}" in compose
    assert "CONTENT_V3=false" in env_template
    assert "CONTENT_V3=false" in production_env


def test_phase5_runbook_has_canary_runtime_and_empty_only_rollback():
    runbook = (
        ROOT / "docs" / "runbooks" / "content-v3-rollout.md"
    ).read_text(encoding="utf-8")

    assert "CONTENT_V3=false" in runbook
    assert "изменить revision" in runbook
    assert "A/B" in runbook
    assert "Runtime rollback" in runbook
    assert "Empty-only schema compensation" in runbook
