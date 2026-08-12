"""Типизированные контракты Project Brain и ограниченного обучения Phase 4."""
from __future__ import annotations

import math
from datetime import datetime, time
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ubt_os.api.money_contracts import CurrencyCode


class BrainModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KnowledgeScope(StrEnum):
    GLOBAL = "GLOBAL"
    NICHE = "NICHE"
    WORKSPACE = "WORKSPACE"
    PROJECT = "PROJECT"
    MARKET = "MARKET"
    CAMPAIGN = "CAMPAIGN"
    PLATFORM = "PLATFORM"
    SOURCE = "SOURCE"
    ACCOUNT = "ACCOUNT"


class KnowledgeType(StrEnum):
    FACT = "FACT"
    RULE = "RULE"
    HYPOTHESIS = "HYPOTHESIS"
    OBSERVATION = "OBSERVATION"
    DECISION = "DECISION"
    FAILURE = "FAILURE"
    PATTERN = "PATTERN"
    PLAYBOOK = "PLAYBOOK"
    TERM = "TERM"
    CLAIM_EVIDENCE = "CLAIM_EVIDENCE"


class KnowledgeStatus(StrEnum):
    CANDIDATE = "candidate"
    ACTIVE = "active"
    VERIFIED = "verified"
    REJECTED = "rejected"


def _public_json(value: Any) -> Any:
    remaining = [1000]

    def walk(item: Any, depth: int) -> None:
        remaining[0] -= 1
        if remaining[0] < 0 or depth > 8:
            raise ValueError("Payload is too complex")
        if isinstance(item, dict):
            for key, child in item.items():
                normalized = str(key).strip().lower()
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
                    )
                ):
                    raise ValueError("Secret-shaped payload keys are forbidden")
                walk(child, depth + 1)
        elif isinstance(item, list):
            if len(item) > 200:
                raise ValueError("Payload list is too large")
            for child in item:
                walk(child, depth + 1)
        elif not isinstance(item, (str, int, float, bool, type(None))):
            raise ValueError("Payload value is invalid")
        elif isinstance(item, float) and not math.isfinite(item):
            raise ValueError("Payload number is invalid")
        elif isinstance(item, str) and len(item) > 20_000:
            raise ValueError("Payload string is too large")

    walk(value, 0)
    return value


class KnowledgeSourceInput(BrainModel):
    source_type: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,39}$")
    source_reference: str = Field(min_length=1, max_length=2000)
    title: str = Field(min_length=1, max_length=300)
    metadata: dict[str, Any] = Field(default_factory=dict)
    content_hash: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{32}([0-9a-f]{32})?$",
    )

    @field_validator("source_reference", "title")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _public_json(value)


class KnowledgeItemCreateRequest(BrainModel):
    project_id: UUID | None = None
    scope: KnowledgeScope
    scope_ref: str | None = Field(default=None, max_length=300)
    knowledge_type: KnowledgeType
    title: str = Field(min_length=1, max_length=300)
    normalized_content: str = Field(min_length=1, max_length=50_000)
    content_hash: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{32}([0-9a-f]{32})?$",
    )
    captured_at: datetime | None = None
    valid_from: datetime | None = None
    expires_at: datetime | None = None
    review_at: datetime | None = None
    confidence: float = Field(ge=0, le=1)
    status: KnowledgeStatus = KnowledgeStatus.CANDIDATE
    language: str = Field(default="und", pattern=r"^[A-Za-z]{2,3}([_-][A-Za-z0-9]{2,8})?$|^und$")
    geo: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{2,20}$")
    tags: list[str] = Field(default_factory=list, max_length=50)
    related_entities: dict[str, Any] = Field(default_factory=dict)
    supersedes_id: UUID | None = None
    contradiction_group: UUID | None = None
    policy_critical: bool = False
    source: KnowledgeSourceInput

    @field_validator("title", "normalized_content")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("tags")
    @classmethod
    def validate_tags(cls, value: list[str]) -> list[str]:
        normalized = [tag.strip() for tag in value]
        if any(not tag or len(tag) > 100 for tag in normalized):
            raise ValueError("Knowledge tag is invalid")
        return normalized

    @field_validator("related_entities")
    @classmethod
    def validate_related(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _public_json(value)

    @model_validator(mode="after")
    def validate_scope_and_dates(self) -> KnowledgeItemCreateRequest:
        if self.scope in {
            KnowledgeScope.PROJECT,
            KnowledgeScope.MARKET,
            KnowledgeScope.CAMPAIGN,
            KnowledgeScope.SOURCE,
            KnowledgeScope.ACCOUNT,
        } and self.project_id is None:
            raise ValueError("Project-scoped knowledge requires project_id")
        if self.expires_at and self.captured_at and self.expires_at <= self.captured_at:
            raise ValueError("expires_at must be after captured_at")
        if self.review_at and self.captured_at and self.review_at < self.captured_at:
            raise ValueError("review_at cannot precede captured_at")
        return self


class KnowledgeVerificationRequest(BrainModel):
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        return value.strip()


class KnowledgeItemResponse(BrainModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID | None
    source_id: UUID
    scope: KnowledgeScope
    scope_ref: str | None
    knowledge_type: KnowledgeType
    title: str
    normalized_content: str
    content_hash: str
    captured_at: datetime
    valid_from: datetime | None
    expires_at: datetime | None
    review_at: datetime | None
    confidence: float
    status: KnowledgeStatus
    language: str
    geo: str | None
    tags: list[str]
    related_entities: dict[str, Any]
    created_by_type: str
    created_by_id: str
    approved_by_auth_user_id: UUID | None
    supersedes_id: UUID | None
    contradiction_group: UUID | None
    policy_critical: bool
    created_at: datetime


class KnowledgeSearchItem(BrainModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID | None
    source_id: UUID
    scope: KnowledgeScope
    knowledge_type: KnowledgeType
    title: str
    normalized_content: str
    confidence: float
    status: KnowledgeStatus
    language: str
    geo: str | None
    tags: list[str]
    captured_at: datetime
    valid_from: datetime | None
    expires_at: datetime | None
    review_at: datetime | None
    policy_critical: bool
    approved_by_auth_user_id: UUID | None
    conflict_status: str | None
    source_type: str | None = None
    source_reference: str | None = None
    source_title: str | None = None
    source_metadata: dict[str, Any] | None = None
    is_stale: bool


class KnowledgeSearchResponse(BrainModel):
    items: list[KnowledgeSearchItem]
    sources_included: bool


class KnowledgeContextItem(BrainModel):
    """Provider-neutral, project-scoped retrieval item for Strategy Lab."""

    id: UUID
    role: Literal["finding", "hypothesis", "lesson"]
    scope: KnowledgeScope
    project_id: UUID | None = None
    title: str
    content: str
    confidence: float = Field(ge=0, le=1)
    status: str
    language: str
    geo: str | None = None
    captured_at: datetime
    freshness: Literal["fresh", "stale", "unknown"]
    provenance_source: str | None = None
    provenance_timestamp: datetime | None = None
    source_project_id: UUID | None = None
    owner_approved: bool = False


class KnowledgeContextResponse(BrainModel):
    status: Literal["ready", "empty", "partial", "unavailable"]
    workspace_id: UUID
    project_id: UUID
    query: str
    language: str | None = None
    geo: str | None = None
    items: list[KnowledgeContextItem]
    uncertainty: list[str] = Field(default_factory=list)


class KnowledgeLessonPromotionRequest(BrainModel):
    source_project_id: UUID
    source_item_id: UUID
    target_scope: Literal["NICHE", "GLOBAL"]
    language: str = Field(default="und", pattern=r"^[A-Za-z]{2,3}([_-][A-Za-z0-9]{2,8})?$|^und$")
    geo: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{2,20}$")
    title: str = Field(min_length=1, max_length=300)
    generalized_content: str = Field(min_length=1, max_length=50_000)
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(min_length=1, max_length=2000)
    expires_at: datetime | None = None

    @field_validator("title", "generalized_content", "reason")
    @classmethod
    def normalize_promotion_text(cls, value: str) -> str:
        return value.strip()


class KnowledgeLessonPromotionResponse(BrainModel):
    id: UUID
    workspace_id: UUID
    source_project_id: UUID
    source_item_id: UUID
    target_scope: Literal["NICHE", "GLOBAL"]
    language: str
    geo: str | None
    title: str
    generalized_content: str
    confidence: float
    status: Literal["approved", "invalidated"]
    approved_by_auth_user_id: UUID
    approved_at: datetime
    expires_at: datetime | None
    invalidated_at: datetime | None
    invalidation_reason: str | None
    idempotency_key: str
    reason: str
    created_at: datetime


class KnowledgeSnapshotResponse(BrainModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID
    snapshot_type: str
    version: int = Field(ge=1)
    title: str
    snapshot: dict[str, Any]
    knowledge_item_ids: list[UUID]
    created_by_auth_user_id: UUID
    created_at: datetime


class LearningSettingsRequest(BrainModel):
    enabled: bool = False
    schedule_time: time = time(3, 0)
    timezone: str = Field(default="Europe/Moscow", min_length=1, max_length=100)
    max_seconds: int = Field(ge=1, le=3600)
    max_cost_minor: int = Field(ge=1, le=100_000_000)
    currency: CurrencyCode = "USD"
    digest_min_changes: int = Field(default=1, ge=1, le=100)


class LearningSettingsResponse(LearningSettingsRequest):
    workspace_id: UUID
    updated_by_auth_user_id: UUID
    updated_at: datetime


class LearningRunRequest(BrainModel):
    project_id: UUID | None = None


class LearningRunResponse(BrainModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID | None
    job_id: UUID
    run_kind: str
    status: str
    scheduled_for: datetime
    started_at: datetime | None
    completed_at: datetime | None
    time_cap_seconds: int
    elapsed_seconds: int | None
    cost_cap_minor: int
    spent_minor: int
    currency: CurrencyCode
    significant_changes: int
    digest: dict[str, Any] | None
    error_summary: str | None
    created_at: datetime


class ExperimentLearningRequest(BrainModel):
    experiment_reference: str = Field(min_length=1, max_length=300)
    hypothesis: str = Field(min_length=1, max_length=10_000)
    control_definition: dict[str, Any]
    variants: list[dict[str, Any]] | dict[str, Any]
    changed_variable: str = Field(min_length=1, max_length=200)
    sample_size: int = Field(ge=0)
    social_metrics: dict[str, Any]
    conversion_metrics: dict[str, Any]
    cost_minor: int = Field(default=0, ge=0)
    cost_currency: CurrencyCode = "USD"
    confirmed_result: bool = False
    conclusion: str = Field(min_length=1, max_length=20_000)
    outcome: str = Field(pattern=r"^(winner|loser|inconclusive|failure)$")
    limitations: list[str] = Field(default_factory=list, max_length=100)
    confidence: float = Field(ge=0, le=1)
    decision: str = Field(min_length=1, max_length=2000)
    language: str = Field(default="und", pattern=r"^[A-Za-z]{2,3}([_-][A-Za-z0-9]{2,8})?$|^und$")
    geo: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{2,20}$")

    @field_validator(
        "control_definition",
        "variants",
        "social_metrics",
        "conversion_metrics",
    )
    @classmethod
    def validate_json(cls, value: Any) -> Any:
        return _public_json(value)

    @field_validator(
        "experiment_reference",
        "hypothesis",
        "changed_variable",
        "conclusion",
        "decision",
    )
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return value.strip()


class ExperimentLearningResponse(BrainModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID
    experiment_reference: str
    hypothesis: str
    control_definition: dict[str, Any]
    variants: list[dict[str, Any]] | dict[str, Any]
    changed_variable: str
    sample_size: int
    social_metrics: dict[str, Any]
    conversion_metrics: dict[str, Any]
    cost_minor: int
    cost_currency: CurrencyCode
    confirmed_result: bool
    conclusion: str
    outcome: str
    limitations: list[str]
    confidence: float
    decision: str
    knowledge_item_id: UUID
    recorded_by_auth_user_id: UUID
    recorded_at: datetime
