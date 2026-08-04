"""Typed server-owned contracts for repository-only control-surface mutations."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ControlSurfaceMutationRequest:
    workspace_id: str
    project_id: str
    command: str
    idempotency_key: str
    trace_id: str
    payload: dict[str, Any]

    def __post_init__(self) -> None:
        required = (self.workspace_id, self.project_id, self.command, self.idempotency_key, self.trace_id)
        if not all(value.strip() for value in required):
            raise ValueError("workspace, project, command, idempotency key and trace id are required")
        if len(self.idempotency_key) > 200 or len(self.trace_id) > 200:
            raise ValueError("request correlation fields are too long")


@dataclass(frozen=True, slots=True)
class CapabilityPermission:
    capability: str
    allowed_roles: tuple[str, ...]
    available: bool
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class ControlSurfaceMutationResponse:
    state: str
    trace_id: str
    idempotent: bool
    error_code: str | None = None
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class CursorPage:
    items: tuple[dict[str, Any], ...]
    next_cursor: str | None = None

    def __post_init__(self) -> None:
        if len(self.items) > 200:
            raise ValueError("page exceeds bounded limit")
