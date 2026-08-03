"""Typed contracts for the two Phase 9 white pilots."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ubt_os.api.money_contracts import CurrencyCode


class WhitePilotModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WhitePilotProfileRequest(WhitePilotModel):
    pilot_type: Literal["tourism", "korea_auto"]
    market_id: UUID
    campaign_id: UUID
    conversion_definition_id: UUID
    tracking_link_id: UUID
    default_currency: CurrencyCode
    quality_feedback_enabled: bool = False
    deal_status_enabled: bool = False
    status: Literal["draft", "canary", "paused"] = "draft"
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("default_currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def validate_optional_feedback(self) -> WhitePilotProfileRequest:
        if self.pilot_type == "tourism" and self.deal_status_enabled:
            raise ValueError("tourism pilot does not use deal status")
        if self.pilot_type == "korea_auto" and self.quality_feedback_enabled:
            raise ValueError("korea auto pilot does not use quality feedback")
        return self


class WhitePilotProfileResponse(WhitePilotModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID
    pilot_type: Literal["tourism", "korea_auto"]
    market_id: UUID
    campaign_id: UUID
    conversion_definition_id: UUID
    tracking_link_id: UUID
    primary_event_type: Literal[
        "INBOUND_MESSAGE_RECEIVED",
        "APPLICATION_RECEIVED",
    ]
    allowed_adapters: list[
        Literal["telegram", "form", "webhook", "tracked_landing", "manual"]
    ]
    optional_statuses: list[str]
    default_currency: CurrencyCode
    quality_feedback_enabled: bool
    deal_status_enabled: bool
    status: Literal["draft", "canary", "paused", "passed"]
    version: int = Field(ge=1)
    created_by_auth_user_id: UUID
    created_at: datetime
    updated_at: datetime


class BackupVerification(WhitePilotModel):
    artifact_checksum_verified: bool
    independent_restore_target: bool
    schema_version_verified: bool
    row_counts_verified: bool
    tenant_rls_verified: bool
    source_untouched: bool


class BackupRestoreRehearsalRequest(WhitePilotModel):
    backup_reference: str = Field(
        pattern=(
            r"^(vault|s3|supabase-storage|archive)"
            r"://[A-Za-z0-9._:/-]+$"
        )
    )
    backup_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    source_schema_version: int = Field(ge=24)
    restored_schema_version: int = Field(ge=24)
    rpo_seconds: int = Field(ge=0)
    rto_seconds: int = Field(gt=0)
    verification: BackupVerification
    status: Literal["passed", "failed"]
    started_at: datetime
    completed_at: datetime

    @field_validator("backup_sha256")
    @classmethod
    def normalize_checksum(cls, value: str) -> str:
        return value.lower()

    @model_validator(mode="after")
    def validate_rehearsal(self) -> BackupRestoreRehearsalRequest:
        if self.started_at.tzinfo is None or self.completed_at.tzinfo is None:
            raise ValueError("rehearsal timestamps must include a timezone")
        if self.completed_at < self.started_at:
            raise ValueError("completed_at must not precede started_at")
        if self.restored_schema_version != self.source_schema_version:
            raise ValueError("restored schema version must match the source")
        if self.status == "passed" and not all(
            self.verification.model_dump().values()
        ):
            raise ValueError("passed rehearsal requires every verification")
        return self


class BackupRestoreRehearsalResponse(WhitePilotModel):
    id: UUID
    workspace_id: UUID
    backup_reference: str
    backup_sha256: str
    source_schema_version: int
    restored_schema_version: int
    rpo_seconds: int
    rto_seconds: int
    verification: dict[str, bool]
    status: Literal["passed", "failed"]
    idempotency_key: str
    started_at: datetime
    completed_at: datetime
    recorded_by_auth_user_id: UUID
    created_at: datetime


class WhitePilotCanaryRunResponse(WhitePilotModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID
    profile_id: UUID
    status: Literal["passed", "failed"]
    checks: dict[str, bool]
    total_leads: int = Field(ge=0)
    attributed_leads: int = Field(ge=0)
    attribution_unknown: int = Field(ge=0)
    attribution_coverage: Decimal = Field(ge=0, le=1)
    costs_by_currency: dict[str, Decimal]
    cost_per_lead_by_currency: dict[str, Decimal | None]
    publication_post_id: UUID | None = None
    attributed_lead_id: UUID | None = None
    daily_report_id: UUID | None = None
    weekly_report_id: UUID | None = None
    backup_rehearsal_id: UUID | None = None
    idempotency_key: str
    started_at: datetime
    completed_at: datetime
    generated_by_auth_user_id: UUID
    created_at: datetime


class WhitePilotProgramGateResponse(WhitePilotModel):
    workspace_id: UUID
    profile_count: int = Field(ge=0)
    tourism_canary_passed: bool
    korea_auto_canary_passed: bool
    two_end_to_end_canaries: bool
    evaluated_at: datetime
