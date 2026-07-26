"""Shared sanitization for durable worker error persistence."""
from __future__ import annotations

import re
from typing import Any

_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]+")
_CREDENTIAL_URL = re.compile(
    r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@"
)
_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(authorization|cookie|password|secret|token|api[_-]?key)"
    r"\s*[:=]\s*[^\s,;]+"
)
_LONG_SECRET_SHAPE = re.compile(r"\b[A-Za-z0-9_-]{40,}\b")


def sanitize_job_error_summary(value: str) -> str:
    """Bound and redact provider/connection details before persistence."""
    normalized = _CONTROL_CHARACTERS.sub(" ", value).strip()
    normalized = _CREDENTIAL_URL.sub(r"\1[redacted]@", normalized)
    normalized = _SECRET_ASSIGNMENT.sub(r"\1=[redacted]", normalized)
    normalized = _LONG_SECRET_SHAPE.sub("[redacted]", normalized)
    normalized = " ".join(normalized.split())
    return (normalized or "Worker operation failed")[:2000]


def validate_job_result(value: dict[str, Any]) -> dict[str, Any]:
    """Reject secret-shaped or unbounded handler results before persistence."""
    remaining = [500]

    def walk(item: Any, depth: int) -> None:
        remaining[0] -= 1
        if remaining[0] < 0 or depth > 6:
            raise ValueError("Action result is too complex")
        if isinstance(item, dict):
            for key, child in item.items():
                normalized = key.strip().lower()
                if not normalized or len(normalized) > 100 or any(
                    marker in normalized
                    for marker in (
                        "authorization",
                        "cookie",
                        "credential",
                        "password",
                        "secret",
                        "token",
                        "api_key",
                        "apikey",
                    )
                ):
                    raise ValueError("Action result contains a forbidden key")
                walk(child, depth + 1)
            return
        if isinstance(item, list):
            if len(item) > 100:
                raise ValueError("Action result list is too large")
            for child in item:
                walk(child, depth + 1)
            return
        if not isinstance(item, (str, int, float, bool, type(None))):
            raise ValueError("Action result contains an invalid value")
        if isinstance(item, str) and len(item) > 8000:
            raise ValueError("Action result string is too large")

    walk(value, 0)
    return value
