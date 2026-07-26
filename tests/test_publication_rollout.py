"""Static deployment gates for Publication Service Phase 6."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_phase6_scripts_require_backup_disabled_flag_and_confirmation():
    apply_script = (
        ROOT / "scripts" / "apply-phase6-publication-fleet-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_script = (
        ROOT / "scripts" / "rollback-phase6-publication-fleet-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_sql = (
        ROOT / "deploy" / "21_publication_fleet.rollback.sql"
    ).read_text(encoding="utf-8")

    assert "PHASE6_BACKUP_MANIFEST" in apply_script
    assert "sha256sum --check" in apply_script
    assert 'PUBLICATION_V6:-false}" != "false"' in apply_script
    assert 'PUBLICATION_V6:-}" != "false"' in rollback_script
    assert "CONFIRM_PHASE6_ROLLBACK" in rollback_script
    assert "21_publication_fleet.rollback.sql" in rollback_script
    assert "contains history" in rollback_sql
    assert "DROP TABLE IF EXISTS accounts" not in rollback_sql
    assert "DROP TABLE IF EXISTS publications" not in rollback_sql
    assert "DROP TABLE IF EXISTS direct_publish_accounts" not in rollback_sql


def test_phase6_compose_and_environment_defaults_are_inert():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    env_template = (ROOT / ".env.template").read_text(encoding="utf-8")
    production_env = (
        ROOT / "deploy" / "production.env.example"
    ).read_text(encoding="utf-8")

    assert "${PUBLICATION_V6:-false}" in compose
    assert "ubt_os.workers.publication_main" in compose
    assert "PUBLICATION_V6=false" in env_template
    assert "PUBLICATION_V6=false" in production_env


def test_phase6_runbook_has_real_post_canary_and_both_rollbacks():
    runbook = (
        ROOT / "docs" / "runbooks" / "publication-v6-rollout.md"
    ).read_text(encoding="utf-8")

    assert "PUBLICATION_V6=false" in runbook
    assert "remote_request_id" in runbook
    assert "реальным platform post ID" in runbook
    assert "Telegram" in runbook
    assert "Runtime rollback" in runbook
    assert "Empty-only schema compensation" in runbook
