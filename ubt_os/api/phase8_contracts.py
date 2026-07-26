"""Typed HTTP contracts for Telegram V2 reporting and Dashboard V3."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Phase8Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectListItem(Phase8Model):
    id: UUID
    workspace_id: UUID
    slug: str
    name: str
    description: str | None = None
    status: Literal["draft", "active", "paused"]
    created_at: datetime
    updated_at: datetime


class ProjectPage(Phase8Model):
    items: list[ProjectListItem]
    next_cursor: str | None = None


class AlertResponse(Phase8Model):
    id: UUID
    workspace_id: UUID
    project_id: UUID | None = None
    severity: Literal["info", "warning", "critical"]
    category: str
    entity_type: str
    entity_id: UUID | None = None
    reason_code: str
    message: str
    details: dict[str, Any]
    status: Literal["open", "acknowledged", "resolved"]
    dedupe_key: str | None = None
    cause: str
    recommended_action: str
    version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime
    acknowledged_at: datetime | None = None
    resolved_at: datetime | None = None


class AlertPage(Phase8Model):
    items: list[AlertResponse]
    next_cursor: str | None = None


class AlertDecisionRequest(Phase8Model):
    expected_version: int = Field(ge=1)


class ReportScheduleRequest(Phase8Model):
    project_id: UUID | None = None
    report_type: Literal["daily", "weekly", "on_demand"]
    period_start: datetime
    period_end: datetime
    timezone: str = Field(default="UTC", min_length=1, max_length=100)

    @field_validator("period_start", "period_end")
    @classmethod
    def require_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Report period must include a timezone")
        return value

    @field_validator("timezone")
    @classmethod
    def normalize_timezone(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_period(self) -> ReportScheduleRequest:
        duration = self.period_end - self.period_start
        if duration <= timedelta(0) or duration > timedelta(days=370):
            raise ValueError("Report period must be between 1 second and 370 days")
        return self


class ReportResponse(Phase8Model):
    id: UUID
    workspace_id: UUID
    project_id: UUID | None = None
    report_type: Literal["daily", "weekly", "on_demand"]
    status: Literal[
        "queued",
        "generating",
        "generated",
        "retrying",
        "failed",
        "cancelled",
    ]
    period_start: datetime
    period_end: datetime
    timezone: str
    payload: dict[str, Any]
    coverage: Decimal | None = Field(default=None, ge=0, le=1)
    missing_events: list[str]
    attribution_unknown: int = Field(ge=0)
    pending_conversions: int = Field(ge=0)
    sample_size: int = Field(ge=0)
    confidence: Literal["low", "medium", "high"] | None = None
    requested_channel: Literal["dashboard", "telegram"]
    version: int = Field(ge=1)
    error_summary: str | None = None
    created_at: datetime
    updated_at: datetime
    generated_at: datetime | None = None


class ReportPage(Phase8Model):
    items: list[ReportResponse]
    next_cursor: str | None = None


class TodayAccountHealth(Phase8Model):
    total: int = Field(ge=0)
    impaired: int = Field(ge=0)


class TodayAlert(Phase8Model):
    id: UUID
    project_id: UUID | None = None
    severity: Literal["info", "warning", "critical"]
    category: str
    message: str
    cause: str
    recommended_action: str
    status: Literal["open", "acknowledged"]
    version: int = Field(ge=1)
    created_at: datetime


class TodayPublication(Phase8Model):
    id: UUID
    project_id: UUID
    platform: str
    state: str
    scheduled_for: datetime
    published_at: datetime | None = None
    last_error_summary: str | None = None


class TodayResponse(Phase8Model):
    workspace_id: UUID
    generated_at: datetime
    timezone: str
    local_date: str
    waiting_decisions: int = Field(ge=0)
    paused_actions: int = Field(ge=0)
    publications_today: int = Field(ge=0)
    failed_jobs: int = Field(ge=0)
    account_health: TodayAccountHealth
    budget_alerts: int = Field(ge=0)
    conversions_today: int = Field(ge=0)
    knowledge_updates: int = Field(ge=0)
    integration_issues: int = Field(ge=0)
    alerts: list[TodayAlert]
    publications: list[TodayPublication]
    recommendations: list[str]


class ProjectIdentity(Phase8Model):
    id: UUID
    slug: str
    name: str
    description: str | None = None
    status: str


class ProjectAccounts(Phase8Model):
    total: int = Field(ge=0)
    active: int = Field(ge=0)
    impaired: int = Field(ge=0)
    items: list[dict[str, Any]]


class ProjectContent(Phase8Model):
    blueprints: int = Field(ge=0)
    masters: int = Field(ge=0)
    revisions: int = Field(ge=0)
    platform_variants: int = Field(ge=0)
    account_editions: int = Field(ge=0)


class ProjectConversions(Phase8Model):
    period_days: int = Field(ge=1)
    total: int = Field(ge=0)
    by_status: dict[str, int]
    attribution_unknown: int = Field(ge=0)


class ProjectCosts(Phase8Model):
    period_days: int = Field(ge=1)
    by_currency: dict[str, Decimal]


class IntegrationHealthResponse(Phase8Model):
    id: UUID
    integration_key: str
    status: Literal["healthy", "degraded", "auth_failed", "unavailable"]
    cause: str
    recommended_action: str
    observed_at: datetime
    version: int = Field(ge=1)


class ConversionTrend(Phase8Model):
    current: int = Field(ge=0)
    previous: int = Field(ge=0)
    delta: int


class ProjectTrends(Phase8Model):
    conversions_7d: ConversionTrend


class Project360Response(Phase8Model):
    workspace_id: UUID
    generated_at: datetime
    project: ProjectIdentity
    policy: dict[str, Any] | None = None
    markets: list[dict[str, Any]]
    campaigns: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    accounts: ProjectAccounts
    content: ProjectContent
    publications: dict[str, int]
    conversions: ProjectConversions
    costs: ProjectCosts
    reports: list[ReportResponse]
    project_brain: dict[str, Any] | None = None
    alerts: list[TodayAlert]
    integration_health: list[IntegrationHealthResponse]
    trends: ProjectTrends


class TelegramWebhookResponse(Phase8Model):
    ok: Literal[True] = True
    duplicate: bool = False
