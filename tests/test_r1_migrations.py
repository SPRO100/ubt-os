"""R1 migration compatibility and guarded rollback checks."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_r1_migration_is_additive_and_has_guarded_rollback() -> None:
    forward = (ROOT / "deploy" / "27_r1_contract_foundation.sql").read_text(encoding="utf-8")
    rollback = (ROOT / "deploy" / "27_r1_contract_foundation.rollback.sql").read_text(encoding="utf-8")
    assert "BEGIN;" in forward and "COMMIT;" in forward
    assert "ADD COLUMN IF NOT EXISTS" in forward
    assert "DROP CONSTRAINT IF EXISTS" in rollback
    assert "DROP COLUMN IF EXISTS" in rollback
    assert "DROP TABLE" not in forward.upper()
    assert "CREATE EXTENSION" not in forward.upper()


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
