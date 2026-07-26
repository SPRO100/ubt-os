"""Static deployment gates for Phase 4 Project Brain."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_phase4_migration_scripts_require_backup_and_empty_compensation():
    apply_script = (
        ROOT / "scripts" / "apply-phase4-project-brain-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_script = (
        ROOT / "scripts" / "rollback-phase4-project-brain-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_sql = (
        ROOT / "deploy" / "19_project_brain.rollback.sql"
    ).read_text(encoding="utf-8")

    assert "PHASE4_BACKUP_MANIFEST" in apply_script
    assert "sha256sum --check" in apply_script
    assert 'PROJECT_BRAIN_V4:-false}" != "false"' in apply_script
    assert 'PROJECT_BRAIN_V4:-}" != "false"' in rollback_script
    assert "CONFIRM_PHASE4_ROLLBACK" in rollback_script
    assert "19_project_brain.rollback.sql" in rollback_script
    assert "refusing Phase 4 compensation" in rollback_sql
    assert "Project Brain jobs contain history" in rollback_sql
    assert "DROP TABLE IF EXISTS kb_entries" not in rollback_sql


def test_phase4_compose_and_environment_defaults_are_inert():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    env_template = (ROOT / ".env.template").read_text(encoding="utf-8")
    production_env = (
        ROOT / "deploy" / "production.env.example"
    ).read_text(encoding="utf-8")

    assert "project-brain-worker:" in compose
    assert "ubt_os.workers.project_brain_main" in compose
    assert "${PROJECT_BRAIN_V4:-false}" in compose
    assert "PROJECT_BRAIN_V4=false" in env_template
    assert "PROJECT_BRAIN_V4=false" in production_env
    assert "PROJECT_BRAIN_POLL_SECONDS=30" in env_template
