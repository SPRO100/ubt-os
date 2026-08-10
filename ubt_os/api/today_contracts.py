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


class ProjectTodayResponse(TodayContractModel):
    authorized: bool
    workspace_id: UUID
    project_id: UUID
    generated_at: datetime | None = None
    recommendation: TodayRecommendationBlock
    risk_alerts: TodayRiskAlertsBlock
    decision_audit: TodayDecisionAuditBlock
    kpi: TodayUnavailableContract
    evidence: TodayUnavailableContract
    error_code: str | None = None
    error_message: str | None = None
