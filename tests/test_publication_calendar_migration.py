from pathlib import Path


ROOT = Path(__file__).parents[1]
MIGRATION = (ROOT / "deploy/34_publication_calendar_core.sql").read_text(encoding="utf-8")
ROLLBACK = (ROOT / "deploy/34_publication_calendar_core.rollback.sql").read_text(encoding="utf-8")
ROUTER = (ROOT / "ubt_os/api/routers/publication_calendar.py").read_text(encoding="utf-8")
SUPABASE_DATA = (ROOT / "ubt_os/services/supabase_data.py").read_text(encoding="utf-8")


def test_migration_is_additive_and_scoped() -> None:
    assert "CREATE TABLE IF NOT EXISTS publication_schedule_masters" in MIGRATION
    assert "CREATE TABLE IF NOT EXISTS publication_schedule_editions" in MIGRATION
    assert "FOREIGN KEY (project_id, workspace_id)" in MIGRATION
    assert "FORCE ROW LEVEL SECURITY" in MIGRATION
    assert "is_active_workspace_member(workspace_id)" in MIGRATION
    assert "CREATE OR REPLACE FUNCTION read_publication_calendar_v7" in MIGRATION
    assert "publication_calendar_transition_keys" in MIGRATION
    assert "request_fingerprint" in MIGRATION
    assert "uq_publication_schedule_editions_live_slot" in MIGRATION
    assert "'version', version" in MIGRATION


def test_migration_guards_published_and_timezone_contract() -> None:
    assert "calendar publication receipt required" in MIGRATION
    assert "published requires a confirmed platform post id" in MIGRATION
    assert "pg_timezone_names" in MIGRATION
    assert "dst_fold" in MIGRATION
    assert "p_expected_version" in MIGRATION
    assert "p_idempotency_key" in MIGRATION
    assert "approved requires a durable approval id" in MIGRATION
    assert "owner_moscow_datetime" in MIGRATION
    assert "scheduled_at_utc" in MIGRATION
    assert "dst_resolution" in MIGRATION


def test_guarded_rollback_refuses_live_rows_and_drops_functions() -> None:
    assert "rollback refused while publication calendar rows exist" in ROLLBACK
    assert "DROP FUNCTION IF EXISTS read_publication_calendar_v7" in ROLLBACK
    assert "DROP TABLE IF EXISTS publication_schedule_editions" in ROLLBACK
    assert "DROP TABLE IF EXISTS publication_schedule_masters" in ROLLBACK


def test_runtime_postgres_is_explicitly_not_simulated() -> None:
    assert "psql" not in MIGRATION.lower()


def test_canonical_binding_read_model_is_additive_and_guarded() -> None:
    canonical = (ROOT / "deploy/38_calendar_canonical_account_edition_binding.sql").read_text(encoding="utf-8")
    rollback = (ROOT / "deploy/38_calendar_canonical_account_edition_binding.rollback.sql").read_text(encoding="utf-8")
    assert "read_publication_calendar_v8" in canonical
    assert "account_edition_bindings" in canonical
    assert "relrowsecurity" in canonical
    assert "canonical_binding_missing" in canonical
    assert "canonical_binding_read_failed" in canonical
    assert "account_edition_ref" in canonical or "account_edition_id" in canonical
    assert "DROP TABLE" not in canonical
    assert "rollback blocked" in rollback
    assert "DROP FUNCTION IF EXISTS read_publication_calendar_v8" in rollback
    assert "FROM publication_schedule_editions e" in canonical
    assert "e.account_edition_id" in canonical
    assert "data->>'account_edition_ref'" not in canonical
    assert "FROM read_publication_calendar_v7" not in canonical


def test_public_route_blocks_client_published_and_rpc_maps_calendar_errors() -> None:
    assert '"calendar_platform_receipt_required"' in ROUTER
    assert "target_state == \"published\"" in ROUTER
    assert "calendar_rpc_problem(" in SUPABASE_DATA
