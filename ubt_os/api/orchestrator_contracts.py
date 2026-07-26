"""Typed contracts for the Phase 3 orchestrator control plane."""
from __future__ import annotations

import math
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ControlModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ThreadKind(StrEnum):
    STRATEGY_LAB = "strategy_lab"
    PROJECT = "project"


class ActionStatus(StrEnum):
    NEEDS_APPROVAL = "needs_approval"
    APPROVED = "approved"
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIALLY_SUCCEEDED = "partially_succeeded"
    FAILED = "failed"
    PAUSED = "paused"
    EVALUATED = "evaluated"
    BLOCKED = "blocked"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


def _public_json(value: dict[str, Any]) -> dict[str, Any]:
    remaining = [500]

    def walk(item: Any, depth: int) -> None:
        remaining[0] -= 1
        if remaining[0] < 0 or depth > 6:
            raise ValueError("Payload is too complex")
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
                    )
                ):
                    raise ValueError("Secret-shaped payload keys are forbidden")
                walk(child, depth + 1)
            return
        if isinstance(item, list):
            if len(item) > 100:
                raise ValueError("Payload list is too large")
            for child in item:
                walk(child, depth + 1)
            return
        if not isinstance(item, (str, int, float, bool, type(None))):
            raise ValueError("Payload value is invalid")
        if isinstance(item, float) and not math.isfinite(item):
            raise ValueError("Payload number is invalid")
        if isinstance(item, str) and len(item) > 8000:
            raise ValueError("Payload string is too large")

    walk(value, 0)
    return value


class ThreadCreateRequest(ControlModel):
    kind: ThreadKind
    project_id: UUID | None = None
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return value.strip()


class ThreadResponse(ControlModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID | None
    kind: ThreadKind
    title: str
    status: str
    created_by_auth_user_id: UUID
    created_at: datetime
    updated_at: datetime


class MessageCreateRequest(ControlModel):
    role: str = Field(pattern=r"^(user|assistant|system)$")
    content: str = Field(min_length=1, max_length=20000)

    @field_validator("content")
    @classmethod
    def normalize_content(cls, value: str) -> str:
        return value.strip()


class ActionProposalCreateRequest(ControlModel):
    project_id: UUID
    thread_id: UUID | None = None
    action_domain: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,79}$")
    action_type: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,99}$")
    intent: str = Field(min_length=1, max_length=2000)
    payload: dict[str, Any] = Field(default_factory=dict)
    estimated_cost_minor: int = Field(default=0, ge=0)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    risk_score: int = Field(ge=0, le=100)

    @field_validator("intent")
    @classmethod
    def normalize_intent(cls, value: str) -> str:
        return value.strip()

    @field_validator("payload")
    @classmethod
    def validate_payload(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _public_json(value)


class ActionResponse(ControlModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID
    thread_id: UUID | None
    policy_version_id: UUID
    action_domain: str
    action_type: str
    intent: str
    payload: dict[str, Any]
    estimated_cost_minor: int
    currency: str | None
    risk_score: int
    autonomy_level: str
    status: ActionStatus
    policy_decision: dict[str, Any]
    created_by_auth_user_id: UUID
    created_at: datetime
    updated_at: datetime


class ApprovalDecisionRequest(ControlModel):
    expected_status: str = Field(default="needs_approval")
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        return value.strip()


class PauseRequest(ControlModel):
    paused: bool
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        return value.strip()


class PauseStateResponse(ControlModel):
    workspace_id: UUID
    paused: bool
    reason: str | None
    version: int
    changed_by_auth_user_id: UUID | None
    changed_at: datetime
