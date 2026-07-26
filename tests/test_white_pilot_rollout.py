"""Static rollout, restore rehearsal and rollback gates for Phase 9."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_phase9_migration_scripts_require_backup_flag_and_confirmation():
    apply_script = (
        ROOT / "scripts" / "apply-phase9-white-pilot-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_script = (
        ROOT / "scripts" / "rollback-phase9-white-pilot-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_sql = (
        ROOT / "deploy" / "24_white_pilot_canaries.rollback.sql"
    ).read_text(encoding="utf-8")

    assert "PHASE9_BACKUP_MANIFEST" in apply_script
    assert "sha256sum --check" in apply_script
    assert 'WHITE_PILOTS_V9:-false}" != "false"' in apply_script
    assert 'WHITE_PILOTS_V9:-}" != "false"' in rollback_script
    assert "CONFIRM_PHASE9_ROLLBACK" in rollback_script
    assert "24_white_pilot_canaries.rollback.sql" in rollback_script
    assert "contains history" in rollback_sql
    assert "DROP TABLE IF EXISTS lead_events" not in rollback_sql
    assert "DROP TABLE IF EXISTS reports" not in rollback_sql


def test_phase9_restore_rehearsal_is_isolated_verified_and_non_destructive():
    rehearsal = (
        ROOT / "scripts" / "rehearse-phase9-backup-restore.sh"
    ).read_text(encoding="utf-8")

    assert '"${SOURCE_DATABASE_URL}" == "${RESTORE_DATABASE_URL}"' in rehearsal
    assert "restore-into-empty-target" in rehearsal
    assert "Restore target не пуст" in rehearsal
    assert "pg_dump" in rehearsal
    assert "pg_restore --exit-on-error" in rehearsal
    assert "sha256sum --check" in rehearsal
    assert "row_counts_verified" in rehearsal
    assert "tenant_rls_verified" in rehearsal
    assert "relrowsecurity AND relforcerowsecurity" in rehearsal
    assert "DROP DATABASE" not in rehearsal
    assert "createdb" not in rehearsal


def test_phase9_environment_is_inert_and_runbook_has_two_real_canaries():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    env_template = (ROOT / ".env.template").read_text(encoding="utf-8")
    production_env = (
        ROOT / "deploy" / "production.env.example"
    ).read_text(encoding="utf-8")
    runbook = (
        ROOT / "docs" / "runbooks" / "white-pilots-v9-rollout.md"
    ).read_text(encoding="utf-8")

    assert "${WHITE_PILOTS_V9:-false}" in compose
    assert "WHITE_PILOTS_V9=false" in env_template
    assert "WHITE_PILOTS_V9=false" in production_env
    assert "INBOUND_MESSAGE_RECEIVED" in runbook
    assert "APPLICATION_RECEIVED" in runbook
    assert "attribution_unknown" in runbook
    assert "cost_per_lead_by_currency" in runbook
    assert "two_end_to_end_canaries=true" in runbook
    assert "Runtime rollback" in runbook
    assert "Empty-only schema compensation" in runbook
