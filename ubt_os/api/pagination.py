"""Opaque cursor helpers shared by tenant-scoped API collections."""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ubt_os.api.errors import ApiProblem


@dataclass(frozen=True, slots=True)
class CursorPosition:
    created_at: datetime
    resource_id: UUID


def encode_cursor(created_at: datetime, resource_id: UUID) -> str:
    payload = json.dumps(
        {
            "created_at": created_at.isoformat(),
            "id": str(resource_id),
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_cursor(value: str | None) -> CursorPosition | None:
    if value is None:
        return None
    try:
        padding = "=" * (-len(value) % 4)
        payload = json.loads(
            base64.urlsafe_b64decode(value + padding).decode("utf-8")
        )
        if not isinstance(payload, dict) or set(payload) != {"created_at", "id"}:
            raise ValueError
        created_at = datetime.fromisoformat(payload["created_at"])
        resource_id = UUID(payload["id"])
        if created_at.tzinfo is None or created_at.utcoffset() is None:
            raise ValueError
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        raise ApiProblem(
            422,
            "invalid_cursor",
            "Collection cursor is invalid",
        ) from None
    return CursorPosition(created_at=created_at, resource_id=resource_id)
