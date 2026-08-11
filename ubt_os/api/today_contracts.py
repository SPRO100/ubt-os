"""Typed, project-scoped read contracts for Dashboard V4 Today."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TodayContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TodayUnavailableContract(TodayContractModel):
    state: Literal["unavailable"] = "unavailable"
    reason_code: str = Field(min_length=1, max_length=120)


class TodayRecommendationContract(TodayContractModel):
    state: Literal["available"] = "available"
    action_id: UUID
    workspace_id: UUID
    project_id: UUID
    action_type: str = Field(min_length=1, max_length=100)
    intent: str = Field(min_length=1, max_length=2000)
    status: str = Field(min_length=1, max_length=40)
    risk_score: int = Field(ge=0, le=100)
    policy_decision: dict[str, Any]
    created_at: datetime


class TodayRecommendationBlock(TodayContractModel):
    item: TodayRecommendationContract | None = None
    unavailable: TodayUnavailableContract | None = None

    @model_validator(mode="after")
    def require_one_state(self) -> TodayRecommendationBlock:
        if (self.item is None) == (self.unavailable is None):
            raise ValueError("recommendation must be available or unavailable")
        return self


class TodayRiskAlertContract(TodayContractModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID
    severity: Literal["info", "warning", "critical"]
    kind: str = Field(min_length=1, max_length=100)
    category: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=2000)
    status: Literal["open", "acknowledged"]
    uncertainty: tuple[str, ...] = ()
    occurred_at: datetime


class TodayRiskAlertsBlock(TodayContractModel):
    items: tuple[TodayRiskAlertContract, ...] = ()
    unavailable: TodayUnavailableContract | None = None


class TodayDecisionAuditContract(TodayContractModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID
    event_type: str = Field(min_length=1, max_length=100)
    actor_type: str = Field(min_length=1, max_length=40)
    actor_id: str = Field(min_length=1, max_length=200)
    explanation: str = Field(min_length=1, max_length=2000)
    occurred_at: datetime


class TodayDecisionAuditBlock(TodayContractModel):
    items: tuple[TodayDecisionAuditContract, ...] = ()
    unavailable: TodayUnavailableContract | None = None


class TodayKpiMoneyContract(TodayContractModel):
    currency: str = Field(min_length=3, max_length=12, pattern=r"^[A-Z0-9]{3,12}$")
    revenue_minor: int
    cost_minor: int
    net_minor: int
    scale: int = Field(ge=0, le=18)
    source_count: int = Field(ge=1)


class TodayKpiMetricsContract(TodayContractModel):
    clicks: int | None = Field(default=None, ge=0)
    conversions: int | None = Field(default=None, ge=0)
    attributed_conversions: int | None = Field(default=None, ge=0)
    attribution_unknown: int | None = Field(default=None, ge=0)
    pending_conversions: int | None = Field(default=None, ge=0)
    reversed_conversions: int | None = Field(default=None, ge=0)
    attribution_coverage: float | None = Field(default=None, ge=0, le=1)


class TodayKpiContract(TodayContractModel):
    state: Literal["ready", "partial"]
    workspace_id: UUID
    project_id: UUID
    period_start: datetime
    period_end: datetime
    timezone: str = Field(min_length=1, max_length=80)
    metrics: TodayKpiMetricsContract
    money_by_currency: tuple[TodayKpiMoneyContract, ...]
    captured_at: datetime
    latest_source_at: datetime | None = None
    freshness: Literal["fresh", "stale", "unknown"]
    completeness: Literal["complete", "partial", "unavailable"]
    missing_sources: tuple[str, ...] = ()
    unavailable_reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_consistency(self) -> "TodayKpiContract":
        if self.period_end <= self.period_start:
            raise ValueError("KPI period must be positive")
        if self.state == "ready" and (self.completeness != "complete" or self.missing_sources or self.unavailable_reasons):
            raise ValueError("ready KPI cannot carry incomplete source state")
        return self


class TodayKpiBlock(TodayContractModel):
    item: TodayKpiContract | None = None
    unavailable: TodayUnavailableContract | None = None

    @model_validator(mode="after")
    def require_one_state(self) -> "TodayKpiBlock":
        if (self.item is None) == (self.unavailable is None):
            raise ValueError("kpi must be available or unavailable")
        return self


class TodayEvidenceContract(TodayContractModel):
    evidence_id: UUID
    source_kind: str = Field(min_length=1, max_length=40)
    source_id: str = Field(min_length=1, max_length=200)
    source_field: str = Field(min_length=1, max_length=120)
    workspace_id: UUID
    project_id: UUID
    provenance: dict[str, Any]
    occurred_at: datetime | None = None
    captured_at: datetime
    freshness: Literal["fresh", "stale", "unknown"]
    completeness: Literal["complete", "partial", "unavailable"]
    status: Literal["verified", "unverified", "conflicted", "unavailable"]
    reason: str | None = None


class TodayEvidenceBlock(TodayContractModel):
    items: tuple[TodayEvidenceContract, ...] = ()
    unavailable: TodayUnavailableContract | None = None

    @model_validator(mode="after")
    def require_items_or_unavailable(self) -> "TodayEvidenceBlock":
        if (bool(self.items)) == (self.unavailable is not None):
            raise ValueError("evidence must contain items or an unavailable state")
        return self


class ProjectTodayResponse(TodayContractModel):
    authorized: bool
    workspace_id: UUID
    project_id: UUID
    generated_at: datetime | None = None
    recommendation: TodayRecommendationBlock
    risk_alerts: TodayRiskAlertsBlock
    decision_audit: TodayDecisionAuditBlock
    kpi: TodayKpiBlock
    evidence: TodayEvidenceBlock
    error_code: str | None = None
    error_message: str | None = None
