"""Tenant-ready extension points without implementing SaaS behavior."""
from pathlib import Path

from ubt_os.api.domain_contracts import ProjectCreateRequest, ProjectPolicyDocument

ROOT = Path(__file__).resolve().parents[1]


def test_project_contract_requires_policy_and_has_no_billing_fields() -> None:
    fields = ProjectCreateRequest.model_fields
    assert {"slug", "name", "initial_policy"}.issubset(fields)
    assert "billing_provider" not in fields
    assert "subscription_id" not in fields
    assert "tenant_id" not in fields


def test_workspace_isolation_is_the_tenant_ready_boundary() -> None:
    sql = (ROOT / "deploy" / "16_domain_foundation.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS workspaces" in sql
    assert "CREATE TABLE IF NOT EXISTS workspace_members" in sql
    assert "idx_projects_workspace_status" in sql
    assert "project_policies_project_workspace_fk" in sql
