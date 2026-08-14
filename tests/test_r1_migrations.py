"""R1 migration compatibility and guarded rollback checks."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_r1_migration_is_additive_and_has_guarded_rollback() -> None:
    forward = (ROOT / "deploy" / "27_r1_contract_foundation.sql").read_text(encoding="utf-8")
    rollback = (ROOT / "deploy" / "27_r1_contract_foundation.rollback.sql").read_text(encoding="utf-8")
    assert "BEGIN;" in forward and "COMMIT;" in forward
    assert "pre-existing R1-owned schema" in forward
    assert "r1_migration_27_ownership" in forward
    assert "migration ownership ledger is absent" in rollback
    assert "r1_migration_27_service_role" in forward
    assert "ownership ledger is pre-existing and unrecognized" in forward
    assert "requires the service_role database role" in forward
    assert "ADD COLUMN IF NOT EXISTS" in forward
    assert "DROP CONSTRAINT IF EXISTS" in rollback
    assert "DROP COLUMN IF EXISTS" in rollback
    assert "DROP TABLE" not in forward.upper()
    assert "CREATE EXTENSION" not in forward.upper()
    assert "CREATE TABLE IF NOT EXISTS subprojects" in forward
    assert "campaigns_market_project_scope_fk" in forward
    assert "campaigns_offer_project_scope_fk" in forward
    assert "campaigns_source_scope_trigger" in forward
    assert "propose_action_c1_with_scale" in forward
    assert "project_policy_id" in forward and "policy_version_id" in forward
    assert "subprojects_policy_immutable" in forward
    assert "VALIDATE CONSTRAINT campaigns_market_project_scope_fk" in forward
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE subprojects TO service_role" in forward
    assert "GRANT EXECUTE ON FUNCTION propose_action_c1_with_scale" in forward
    assert "GRANT EXECUTE ON FUNCTION list_thread_actions_c1" in forward
    assert "estimated_cost_scale" in forward
    assert "DROP FUNCTION IF EXISTS list_thread_actions_c1" in forward
    assert "power(10::NUMERIC, estimated_cost_scale)" in (
        ROOT / "deploy" / "26_orchestrator_integration_spine.sql"
    ).read_text(encoding="utf-8")
    assert "R1 migration 27 owned column" in forward and "ownership marker is absent" in rollback
    assert "subprojects contain data" in rollback


def test_shared_currency_columns_are_widened_without_touching_future_tables() -> None:
    sql = (ROOT / "deploy" / "26_orchestrator_integration_spine.sql").read_text(encoding="utf-8")
    rollback = (ROOT / "deploy" / "26_orchestrator_integration_spine.rollback.sql").read_text(encoding="utf-8")
    assert "ALTER COLUMN budget_currency TYPE VARCHAR(12)" in sql
    assert "ALTER COLUMN currency TYPE VARCHAR(12)" in sql
    assert "^[A-Z0-9]{3,12}$" in sql
    assert "char_length(btrim(budget_currency::TEXT)) > 3" in rollback
    assert "ALTER COLUMN budget_currency TYPE CHAR(3)" in rollback


def test_r1_does_not_enable_flags_or_external_runtime() -> None:
    sql = (ROOT / "deploy" / "27_r1_contract_foundation.sql").read_text(encoding="utf-8").lower()
    assert "feature_flags" not in sql
    assert "telegram" not in sql
    assert "http" not in sql
