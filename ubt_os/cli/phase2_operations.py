"""Verify the Phase 2 server task and durable job schema."""
from __future__ import annotations

import json
import sys
from typing import Any

from ubt_os.core.database import get_db
from ubt_os.utils.supabase_utils import rows

_SCHEMA_CHECKS = {
    "tasks": (
        "id,workspace_id,project_id,task_type,status,version,created_at"
    ),
    "jobs": (
        "id,workspace_id,project_id,task_id,job_type,status,priority,"
        "attempts_count,max_attempts,leased_until,run_deadline_at,created_at"
    ),
    "job_attempts": (
        "id,workspace_id,job_id,attempt_no,worker_id,status,started_at"
    ),
    "dead_letter_jobs": (
        "job_id,workspace_id,task_id,job_type,attempts_count,error_code,"
        "failed_at"
    ),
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
            raise RuntimeError("Phase 2 operational schema is unavailable")
    return {
        "operational_schema": "ok",
        "operational_tables": len(_SCHEMA_CHECKS),
    }


def main() -> int:
    try:
        summary = verify_schema(get_db())
        print(json.dumps(summary, separators=(",", ":"), sort_keys=True))
        return 0
    except Exception:
        print(
            "phase2-operations verification failed: schema is unavailable",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
