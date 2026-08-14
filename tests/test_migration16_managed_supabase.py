from pathlib import Path


MIGRATION = Path(__file__).parents[1] / "deploy" / "16_domain_foundation.sql"


def test_migration_16_uses_managed_supabase_compatible_function_security() -> None:
    sql = MIGRATION.read_text(encoding="utf-8")

    assert "OWNER TO service_role" not in sql
    assert sql.count("SECURITY DEFINER") >= 5
    assert sql.count("SET search_path = public, pg_temp") >= 5
    assert "REVOKE ALL PRIVILEGES ON FUNCTION current_auth_user_id() FROM PUBLIC" in sql
    assert "GRANT EXECUTE ON FUNCTION" in sql
