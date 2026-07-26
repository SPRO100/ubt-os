"""Static rollout/rollback gates for Phase 7."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_phase7_scripts_require_backup_disabled_flag_and_confirmation():
    apply_script = (
        ROOT / "scripts" / "apply-phase7-attribution-economics-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_script = (
        ROOT / "scripts" / "rollback-phase7-attribution-economics-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_sql = (
        ROOT / "deploy" / "22_attribution_economics.rollback.sql"
    ).read_text(encoding="utf-8")

    assert "PHASE7_BACKUP_MANIFEST" in apply_script
    assert "sha256sum --check" in apply_script
    assert 'ATTRIBUTION_V7:-false}" != "false"' in apply_script
    assert 'ATTRIBUTION_V7:-}" != "false"' in rollback_script
    assert "CONFIRM_PHASE7_ROLLBACK" in rollback_script
    assert "22_attribution_economics.rollback.sql" in rollback_script
    assert "contains history" in rollback_sql
    assert "DROP TABLE IF EXISTS revenue_events" not in rollback_sql
    assert "DROP TABLE IF EXISTS publications" not in rollback_sql


def test_phase7_environment_defaults_are_inert_and_privacy_key_is_not_committed():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    env_template = (ROOT / ".env.template").read_text(encoding="utf-8")
    production_env = (
        ROOT / "deploy" / "production.env.example"
    ).read_text(encoding="utf-8")

    assert "${ATTRIBUTION_V7:-false}" in compose
    assert "ATTRIBUTION_V7=false" in env_template
    assert "ATTRIBUTION_HASH_KEY=" in env_template
    assert "ATTRIBUTION_V7=false" in production_env
    assert "ATTRIBUTION_HASH_KEY=" not in production_env


def test_phase7_runbook_covers_privacy_canary_and_both_rollbacks():
    runbook = (
        ROOT / "docs" / "runbooks" / "attribution-v7-rollout.md"
    ).read_text(encoding="utf-8")

    assert "ATTRIBUTION_V7=false" in runbook
    assert "raw IP" in runbook
    assert "pending" in runbook
    assert "paid" in runbook
    assert "reversed" in runbook
    assert "attribution_unknown" in runbook
    assert "Keitaro" in runbook
    assert "Runtime rollback" in runbook
    assert "Empty-only schema compensation" in runbook
