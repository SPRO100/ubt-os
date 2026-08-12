"""Typed project-scoped publication calendar API contracts."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CalendarModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CalendarAccountEditionBinding(CalendarModel):
    status: Literal["available", "partial", "unavailable", "not_applicable"]
    binding_id: UUID | None = None
    account_id: UUID | None = None
    account_edition_id: UUID | None = None
    version: int | None = Field(default=None, ge=1)
    provenance: Literal["account_edition_bindings"]
    reason: str | None = None


class CalendarMasterCreate(CalendarModel):
    master_id: UUID
    content_lineage_ref: str = Field(min_length=1, max_length=300)
    desired_local_at: datetime
    timezone: str = Field(min_length=1, max_length=100)
    dst_fold: Literal[0, 1] | None = None
    subproject_id: str | None = Field(default=None, min_length=1, max_length=200)
    policy_version_id: UUID | None = None


class CalendarEditionOverrideCreate(CalendarModel):
    edition_schedule_id: UUID
    master_id: UUID
    account_id: UUID
    account_edition_id: UUID
    content_lineage_ref: str = Field(min_length=1, max_length=300)
    desired_local_at: datetime
    timezone: str = Field(min_length=1, max_length=100)
    dst_fold: Literal[0, 1] | None = None


class CalendarTransition(CalendarModel):
    expected_version: int = Field(ge=1)
    entry_kind: Literal["master", "edition"] = "master"
    target_state: Literal["approved", "scheduled", "paused", "published", "failed"]
    approval_id: UUID | None = None
    confirmed_platform_post_id: str | None = Field(default=None, min_length=1, max_length=500)
    error_code: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_.-]{1,99}$")


class CalendarReadItem(CalendarModel):
    """Server-owned entry envelope; version is never synthesized by a client."""

    entry_id: UUID
    entry_kind: Literal["master", "edition"]
    version: int = Field(ge=1)
    data: dict[str, Any]

    @model_validator(mode="after")
    def validate_canonical_binding(self) -> "CalendarReadItem":
        binding = self.data.get("account_edition_binding")
        if binding is not None:
            CalendarAccountEditionBinding.model_validate(binding)
        return self


class CalendarReadResponse(CalendarModel):
    status: Literal["ready", "empty", "partial", "unavailable"]
    workspace_id: UUID
    project_id: UUID
    items: list[CalendarReadItem] = Field(default_factory=list)
    freshness: dict[str, Any] | None = None
    unavailable: dict[str, Any] | None = None
