"""R1 project/subproject boundary and PostgreSQL isolation evidence."""
from pathlib import Path
from uuid import UUID

from ubt_os.api.domain_contracts import MarketCreateRequest, SubprojectCreateRequest

ROOT = Path(__file__).resolve().parents[1]


def test_market_is_the_canonical_v3_subproject_contract() -> None:
    payload = {
        "slug": "ru-subproject",
        "name": "RU project subproject",
        "geo_country_codes": ["RU"],
        "languages": ["ru-RU"],
        "timezone": "Europe/Moscow",
        "project_policy_id": str(UUID("00000000-0000-0000-0000-000000000001")),
        "policy_version_id": str(UUID("00000000-0000-0000-0000-000000000002")),
    }
    assert isinstance(SubprojectCreateRequest.model_validate(payload), MarketCreateRequest)


def test_domain_migration_has_composite_project_workspace_boundaries_and_rls() -> None:
    sql = (ROOT / "deploy" / "16_domain_foundation.sql").read_text(encoding="utf-8")
    assert "markets_project_workspace_fk" in sql
    assert "REFERENCES projects(id, workspace_id)" in sql
    assert "ENABLE ROW LEVEL SECURITY" in sql
    assert "workspace_members" in sql
    assert "provider" not in (ROOT / "ubt_os" / "api" / "domain_contracts.py").read_text(encoding="utf-8").lower()


def test_r1_migration_makes_subproject_mapping_explicit() -> None:
    sql = (ROOT / "deploy" / "27_r1_contract_foundation.sql").read_text(encoding="utf-8")
    assert "Canonical v3 Subproject" in sql
    assert "budget_scale" in sql
    assert "CREATE TABLE IF NOT EXISTS subprojects" in sql
    assert "subprojects_workspace_member_write" in sql
    assert "campaigns_market_project_scope_fk" in sql
    assert "campaigns_offer_project_scope_fk" in sql
    assert "validate_campaign_source_scope" in sql
    router = (ROOT / "ubt_os" / "api" / "routers" / "domain.py").read_text(encoding="utf-8")
    assert "/workspaces/{workspace_id}/projects/{project_id}/subprojects" in router
    assert "require_project_scope" in router


def test_mutation_response_and_new_children_require_subproject_contract() -> None:
    contracts = (ROOT / "ubt_os" / "api" / "domain_contracts.py").read_text(encoding="utf-8")
    router = (ROOT / "ubt_os" / "api" / "routers" / "domain.py").read_text(encoding="utf-8")
    assert '"subproject"' in contracts
    assert "subproject_id" in contracts
    assert "subproject_scope_fk" in (ROOT / "deploy" / "27_r1_contract_foundation.sql").read_text(encoding="utf-8")
