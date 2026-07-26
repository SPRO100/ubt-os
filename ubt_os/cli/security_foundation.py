"""Verify the server-only audit and Telegram identity schema."""
from __future__ import annotations

import json
import sys
from typing import Any

from ubt_os.core.database import get_db
from ubt_os.utils.supabase_utils import rows


def verify_schema(db: Any) -> dict[str, str]:
    checks = {
        "security_audit_events": (
            "id,event_key,event_type,actor_type,trace_id,outcome,occurred_at"
        ),
        "telegram_identity_bindings": (
            "id,telegram_user_id,auth_user_id,status,bound_at,revoked_at"
        ),
    }
    for table, columns in checks.items():
        result = rows(
            db.table(table)
            .select(columns)
            .limit(1)
            .execute()
        )
        if result and not set(columns.split(",")).issubset(result[0]):
            raise RuntimeError("Security foundation schema is unavailable")
    return {
        "audit_schema": "ok",
        "telegram_identity_schema": "ok",
    }


def main() -> int:
    try:
        summary = verify_schema(get_db())
        print(json.dumps(summary, separators=(",", ":"), sort_keys=True))
        return 0
    except Exception:
        print(
            "security-foundation verification failed: schema is unavailable",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
