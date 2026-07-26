"""Verify the server-only Phase 2 canonical domain schema."""
from __future__ import annotations

import json
import sys
from typing import Any

from ubt_os.core.database import get_db
from ubt_os.utils.supabase_utils import rows

_SCHEMA_CHECKS = {
    "workspaces": "id,slug,name,status,created_by_auth_user_id",
    "workspace_members": "workspace_id,auth_user_id,role_key,status",
    "projects": "id,workspace_id,slug,name,status",
    "markets": "id,workspace_id,project_id,timezone,status",
    "sources": "id,workspace_id,project_id,source_type,status",
    "offers": "id,workspace_id,project_id,source_id,status",
    "campaigns": (
        "id,workspace_id,project_id,market_id,"
        "monetization_model_key,primary_conversion_key,status"
    ),
    "project_policies": "id,workspace_id,project_id,active_version_id",
    "policy_versions": (
        "id,workspace_id,project_policy_id,version,"
        "authored_by_auth_user_id"
    ),
}
_REQUIRED_ROLES = {"owner", "admin", "editor", "viewer"}
_REQUIRED_MONETIZATION_MODELS = {
    "CPL",
    "CPA",
    "CPS",
    "REV_SHARE",
    "CPC",
    "CPM",
    "FIXED_REWARD",
    "DIRECT_LEAD",
    "MARGIN",
    "SUBSCRIPTION",
    "CUSTOM",
}


def verify_schema(db: Any) -> dict[str, int | str]:
    for table, columns in _SCHEMA_CHECKS.items():
        result = rows(
            db.table(table)
            .select(columns)
            .limit(1)
            .execute()
        )
        if result and not set(columns.split(",")).issubset(result[0]):
            raise RuntimeError("Domain foundation schema is unavailable")
    role_catalog = rows(
        db.table("roles")
        .select("role_key")
        .limit(10)
        .execute()
    )
    monetization_catalog = rows(
        db.table("monetization_models")
        .select("model_key")
        .limit(20)
        .execute()
    )
    if {row.get("role_key") for row in role_catalog} != _REQUIRED_ROLES:
        raise RuntimeError("Domain foundation schema is unavailable")
    available_models = {
        row.get("model_key")
        for row in monetization_catalog
    }
    if not _REQUIRED_MONETIZATION_MODELS.issubset(available_models):
        raise RuntimeError("Domain foundation schema is unavailable")
    return {
        "domain_schema": "ok",
        "tenant_tables": len(_SCHEMA_CHECKS),
        "required_roles": len(_REQUIRED_ROLES),
        "monetization_models": len(available_models),
    }


def main() -> int:
    try:
        summary = verify_schema(get_db())
        print(json.dumps(summary, separators=(",", ":"), sort_keys=True))
        return 0
    except Exception:
        print(
            "domain-foundation verification failed: schema is unavailable",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
