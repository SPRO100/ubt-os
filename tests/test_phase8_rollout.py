"""Static rollout/rollback gates for Phase 8."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_phase8_scripts_require_backup_disabled_flags_and_confirmation():
    apply_script = (
        ROOT / "scripts" / "apply-phase8-telegram-dashboard-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_script = (
        ROOT / "scripts" / "rollback-phase8-telegram-dashboard-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_sql = (
        ROOT / "deploy" / "23_telegram_dashboard_reporting.rollback.sql"
    ).read_text(encoding="utf-8")

    assert "PHASE8_BACKUP_MANIFEST" in apply_script
    assert "sha256sum --check" in apply_script
    assert 'TELEGRAM_V2:-false}" != "false"' in apply_script
    assert 'DASHBOARD_V3:-false}" != "false"' in apply_script
    assert 'TELEGRAM_V2:-}" != "false"' in rollback_script
    assert 'DASHBOARD_V3:-}" != "false"' in rollback_script
    assert "CONFIRM_PHASE8_ROLLBACK" in rollback_script
    assert "23_telegram_dashboard_reporting.rollback.sql" in rollback_script
    assert "contains history" in rollback_sql
    assert "DROP TABLE IF EXISTS alerts" not in rollback_sql
    assert "DROP TABLE IF EXISTS conversation_messages" not in rollback_sql


def test_phase8_environment_defaults_are_inert_and_secrets_are_empty():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    env_template = (ROOT / ".env.template").read_text(encoding="utf-8")
    production_env = (
        ROOT / "deploy" / "production.env.example"
    ).read_text(encoding="utf-8")
    dashboard_env = (
        ROOT / "dashboard" / ".env.example"
    ).read_text(encoding="utf-8")

    assert "${TELEGRAM_V2:-false}" in compose
    assert "${DASHBOARD_V3:-false}" in compose
    assert "TELEGRAM_V2=false" in env_template
    assert "DASHBOARD_V3=false" in env_template
    assert "TELEGRAM_BOT_TOKEN=\n" in env_template
    assert "TELEGRAM_WEBHOOK_SECRET=\n" in env_template
    assert "TELEGRAM_V2=false" in production_env
    assert "DASHBOARD_V3=false" in production_env
    assert "VITE_DASHBOARD_V3=false" in dashboard_env


def test_phase8_runbook_covers_canaries_quality_and_both_rollbacks():
    runbook = (
        ROOT / "docs" / "runbooks" / "telegram-dashboard-v8-rollout.md"
    ).read_text(encoding="utf-8")

    assert "TELEGRAM_V2=false" in runbook
    assert "DASHBOARD_V3=false" in runbook
    assert "content hash" in runbook
    assert "context_changed" in runbook
    assert "coverage" in runbook
    assert "attribution unknown" in runbook
    assert "localStorage" in runbook
    assert "Runtime rollback" in runbook
    assert "Empty-only schema compensation" in runbook
