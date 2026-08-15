from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "deploy" / "33_media_operations_registry.sql"
ROLLBACK = ROOT / "deploy" / "33_media_operations_registry.rollback.sql"


def test_media_registry_migration_is_additive_guarded_and_rls_scoped() -> None:
    migration = MIGRATION.read_text(encoding="utf-8")
    rollback = ROLLBACK.read_text(encoding="utf-8")
    assert "BEGIN;" in migration and "COMMIT;" in migration
    assert "to_regclass('public.workspaces')" in migration
    assert "to_regprocedure('public.is_active_workspace_member(uuid)')" in migration
    assert "CREATE TABLE IF NOT EXISTS media_operations" in migration
    assert "CREATE TABLE IF NOT EXISTS media_operation_attempts" in migration
    assert "workspace_id UUID NOT NULL" in migration
    assert "FOREIGN KEY (project_id, workspace_id)" in migration
    assert "ENABLE ROW LEVEL SECURITY" in migration
    assert "FORCE ROW LEVEL SECURITY" in migration
    assert "is_active_workspace_member(workspace_id)" in migration
    assert "create_media_operation_v1" in migration
    assert "transition_media_operation_v1" in migration
    assert "CREATE POLICY media_operations_member_select" in migration
    assert "CREATE POLICY media_operation_attempts_member_select" in migration
    assert "rollback 33 refused: media operation evidence exists" in rollback
    assert "DROP TABLE IF EXISTS media_operation_attempts" in rollback
    assert "DROP TABLE IF EXISTS media_operations" in rollback
    assert "DROP TABLE IF EXISTS jobs" not in rollback


def test_media_registry_lifecycle_and_provider_unavailable_are_closed() -> None:
    migration = MIGRATION.read_text(encoding="utf-8")
    for status in ("queued", "running", "retry_wait", "succeeded", "failed", "cancelled", "unavailable"):
        assert status in migration
    assert "Media operation transition is not allowed" in migration
    assert "Media operation status is stale" in migration
    assert "p_project_id UUID" in migration
    assert "cleanup_media_operations_v1" in migration
    assert "archived_at" in migration
    assert "security_audit_events" in migration
    assert "media.operations.archive" in migration
    assert "provider_job_id" in migration
    assert "UNIQUE (workspace_id, project_id, operation_type, idempotency_key)" in migration
