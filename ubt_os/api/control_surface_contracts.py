"""Typed server-owned contracts for repository-only control-surface mutations."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

class ControlSurfaceMutationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    workspace_id: str
    project_id: str
    command: str = Field(min_length=1, max_length=100)
    idempotency_key: str = Field(min_length=8, max_length=200)
    trace_id: str = Field(min_length=1, max_length=200)
    payload: dict[str, Any] = Field(default_factory=dict, max_length=32)

    @field_validator("workspace_id", "project_id", "command", "idempotency_key", "trace_id")
    @classmethod
    def require_text(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("control-surface text fields are required")
        return value.strip()


class CapabilityPermission(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    capability: str
    allowed_roles: tuple[str, ...]
    available: bool
    reason: str | None = None


class ControlSurfaceMutationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    state: str
    trace_id: str
    idempotent: bool
    error_code: str | None = None
    error_message: str | None = None


class CursorPage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    items: tuple[dict[str, Any], ...]
    next_cursor: str | None = None

    @field_validator("items")
    @classmethod
    def bound_items(cls, value: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
        if len(value) > 200:
            raise ValueError("page exceeds bounded limit")
        return value
