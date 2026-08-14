"""Typed contracts for the Phase 3 orchestrator control plane."""
from __future__ import annotations

import math
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from ubt_os.api.domain_contracts import (
    MarketCreateRequest,
    ProjectPolicyDocument,
    SourceType,
)
from ubt_os.api.money_contracts import CurrencyCode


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
    REVISION_REQUESTED = "revision_requested"


C1_ACTION_TYPES = frozenset(
    {
        "runbook.checklist",
        "project.propose",
        "project.create",
        "policy.propose",
        "policy.activate",
        "project_brain.bootstrap",
        "task.create",
        "report.preview",
        "project.pause",
        "project.resume",
    }
)


def _registered_action_type(value: str) -> str:
    if value not in C1_ACTION_TYPES:
        raise ValueError("Action type is not present in the closed C1 registry")
    return value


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


def _trimmed(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError("Value must not be blank")
    return normalized


ShortText = Annotated[
    str,
    Field(min_length=1, max_length=200),
    AfterValidator(_trimmed),
]


class ProjectSourceDraft(ControlModel):
    source_type: SourceType
    name: ShortText
    external_ref: str | None = Field(default=None, max_length=300)
    configuration: dict[str, Any] = Field(default_factory=dict)

    @field_validator("configuration")
    @classmethod
    def validate_configuration(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _public_json(value)


class ProjectOfferDraft(ControlModel):
    name: ShortText
    external_ref: str | None = Field(default=None, max_length=300)
    destination_url: AnyHttpUrl | None = None
    terms: dict[str, Any] = Field(default_factory=dict)

    @field_validator("destination_url")
    @classmethod
    def require_safe_https(
        cls,
        value: AnyHttpUrl | None,
    ) -> AnyHttpUrl | None:
        if value is not None and value.scheme != "https":
            raise ValueError("Offer destination must use HTTPS")
        if value is not None and (value.username is not None or value.password is not None):
            raise ValueError("Offer destination must not contain credentials")
        return value

    @field_validator("terms")
    @classmethod
    def validate_terms(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _public_json(value)


class ProjectCampaignDraft(ControlModel):
    monetization_model_key: Literal[
        "CPL",
        "CPA",
        "CPS",
        "REV_SHARE",
        "CPC",
        "CPM",
        "FIXED_REWARD",
        "DIRECT_LEAD",
        "MARGIN",
        "SUBSCRIPTION",
        "CUSTOM",
    ]
    name: ShortText
    objective: str = Field(min_length=1, max_length=1000)
    primary_conversion_key: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,99}$")
    conversion_schema: dict[str, Any]
    budget_minor: int | None = Field(default=None, ge=0)
    budget_scale: int = Field(default=0, ge=0, le=18)
    budget_currency: CurrencyCode | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @field_validator("objective")
    @classmethod
    def normalize_objective(cls, value: str) -> str:
        return value.strip()

    @field_validator("conversion_schema")
    @classmethod
    def validate_conversion_schema(
        cls,
        value: dict[str, Any],
    ) -> dict[str, Any]:
        return _public_json(value)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def require_aware_datetime(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if (
            value is not None
            and (value.tzinfo is None or value.utcoffset() is None)
        ):
            raise ValueError("Campaign timestamps must include a timezone")
        return value

    @model_validator(mode="after")
    def validate_budget_and_period(self) -> ProjectCampaignDraft:
        if (self.budget_minor is None) != (self.budget_currency is None):
            raise ValueError(
                "Budget amount and currency must be provided together"
            )
        if (
            self.starts_at is not None
            and self.ends_at is not None
            and self.ends_at <= self.starts_at
        ):
            raise ValueError("Campaign end must follow its start")
        return self


class ProjectBootstrapRequest(ControlModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$")
    name: ShortText
    description: str | None = Field(default=None, max_length=2000)
    market: MarketCreateRequest
    source: ProjectSourceDraft
    offer: ProjectOfferDraft
    campaign: ProjectCampaignDraft
    initial_policy: ProjectPolicyDocument
    policy_reason: str = Field(
        default="Approved orchestrator project bootstrap",
        min_length=1,
        max_length=1000,
    )

    @field_validator("description", "policy_reason")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _trimmed(value)

    @model_validator(mode="after")
    def require_consistent_intake(self) -> ProjectBootstrapRequest:
        if self.campaign.primary_conversion_key not in set(
            self.initial_policy.conversion_events
        ):
            raise ValueError(
                "Campaign conversion must be declared in the initial policy"
            )
        if (
            self.campaign.budget_minor is not None
            and self.initial_policy.budget_envelope is not None
            and self.campaign.budget_currency
            != self.initial_policy.budget_envelope.currency
        ):
            raise ValueError("Campaign and policy currencies must match")
        return self


class ActionDraft(ControlModel):
    project_id: UUID | None = None
    action_domain: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,79}$")
    action_type: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,99}$")
    intent: str = Field(min_length=1, max_length=2000)
    rationale: str = Field(min_length=1, max_length=2000)
    expected_effect: str = Field(min_length=1, max_length=2000)
    payload: dict[str, Any] = Field(default_factory=dict)
    estimated_cost_minor: int = Field(default=0, ge=0)
    estimated_cost_scale: int = Field(default=0, ge=0, le=18)
    currency: CurrencyCode | None = None
    risk_score: int = Field(ge=0, le=100)
    evidence: dict[str, Any] = Field(default_factory=dict)
    rollback_plan: str = Field(min_length=1, max_length=2000)

    @field_validator("intent", "rationale", "expected_effect", "rollback_plan")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("action_type")
    @classmethod
    def require_registered_action(cls, value: str) -> str:
        return _registered_action_type(value)

    @field_validator("currency", mode="before")
    @classmethod
    def require_canonical_currency(cls, value: str | None) -> str | None:
        if value is not None and value.strip() != value.strip().upper():
            raise ValueError("Currency code must use canonical uppercase form")
        return value

    @field_validator("payload", "evidence")
    @classmethod
    def validate_public_objects(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _public_json(value)

    @model_validator(mode="after")
    def require_currency_for_cost(self) -> ActionDraft:
        if self.estimated_cost_minor > 0 and self.currency is None:
            raise ValueError("Currency is required for a non-zero estimate")
        return self


class ActionProposalCreateRequest(ControlModel):
    project_id: UUID | None = None
    thread_id: UUID | None = None
    action_domain: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,79}$")
    action_type: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,99}$")
    intent: str = Field(min_length=1, max_length=2000)
    rationale: str = Field(
        default="Operator supplied an explicit typed action",
        min_length=1,
        max_length=2000,
    )
    expected_effect: str = Field(
        default="The registered internal handler returns an audited result",
        min_length=1,
        max_length=2000,
    )
    payload: dict[str, Any] = Field(default_factory=dict)
    estimated_cost_minor: int = Field(default=0, ge=0)
    estimated_cost_scale: int = Field(default=0, ge=0, le=18)
    currency: CurrencyCode | None = None
    risk_score: int = Field(ge=0, le=100)
    evidence: dict[str, Any] = Field(default_factory=dict)
    rollback_plan: str = Field(
        default="Disable ORCHESTRATOR_V3 and reconcile the durable action",
        min_length=1,
        max_length=2000,
    )

    @field_validator("intent", "rationale", "expected_effect", "rollback_plan")
    @classmethod
    def normalize_intent(cls, value: str) -> str:
        return value.strip()

    @field_validator("action_type")
    @classmethod
    def require_registered_action(cls, value: str) -> str:
        return _registered_action_type(value)

    @field_validator("payload", "evidence")
    @classmethod
    def validate_payload(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _public_json(value)

    @model_validator(mode="after")
    def require_action_scope(self) -> ActionProposalCreateRequest:
        workspace_actions = {"project.propose", "project.create"}
        if self.action_type in workspace_actions:
            if self.project_id is not None:
                raise ValueError("Workspace project actions must not bind a project")
            if self.thread_id is None:
                raise ValueError("Workspace project actions require a Strategy Lab")
        elif self.project_id is None or self.thread_id is None:
            raise ValueError("Project action requires a project and Project Thread")
        if self.estimated_cost_minor > 0 and self.currency is None:
            raise ValueError("Currency is required for a non-zero estimate")
        return self


class ActionResponse(ControlModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID | None
    thread_id: UUID | None
    policy_version_id: UUID | None
    action_domain: str
    action_type: str
    intent: str
    rationale: str = "No rationale was persisted by the legacy control record"
    expected_effect: str = "No expected effect was persisted by the legacy control record"
    payload: dict[str, Any]
    estimated_cost_minor: int
    estimated_cost_scale: int = Field(default=0, ge=0, le=18)
    currency: CurrencyCode | None
    risk_score: int
    autonomy_level: str
    status: ActionStatus
    policy_decision: dict[str, Any]
    evidence: dict[str, Any] = Field(default_factory=dict)
    rollback_plan: str = "Disable ORCHESTRATOR_V3 and reconcile the durable action"
    latest_result: dict[str, Any] | None = None
    latest_error_summary: str | None = None
    created_by_auth_user_id: UUID
    created_at: datetime
    updated_at: datetime


class ConversationContext(ControlModel):
    workspace_id: UUID
    thread_id: UUID
    thread_kind: ThreadKind
    project_id: UUID | None
    project_name: str | None = None
    policy_version_id: UUID | None = None
    knowledge_items: int = Field(default=0, ge=0)
    knowledge_available: bool = False
    uncertainty: list[str] = Field(default_factory=list, max_length=20)


class ConversationMessageResponse(ControlModel):
    id: UUID
    workspace_id: UUID
    thread_id: UUID
    role: Literal["user", "assistant", "system"]
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    authored_by_auth_user_id: UUID
    created_at: datetime


class StrategyIdea(ControlModel):
    name: ShortText
    summary: str = Field(min_length=1, max_length=2000)
    expected_effect: str | None = Field(default=None, max_length=1000)
    evidence: list[str] = Field(default_factory=list, max_length=20)
    estimated_cost_minor: int | None = Field(default=None, ge=0)
    estimated_cost_scale: int = Field(default=0, ge=0, le=18)
    currency: CurrencyCode | None = None
    risk_score: int | None = Field(default=None, ge=0, le=100)
    time_to_signal_days: int | None = Field(default=None, ge=1, le=3650)

    @field_validator("summary", "expected_effect")
    @classmethod
    def normalize_idea_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("evidence")
    @classmethod
    def normalize_evidence(cls, value: list[str]) -> list[str]:
        normalized = [item.strip() for item in value if item.strip()]
        if any(len(item) > 500 for item in normalized):
            raise ValueError("Idea evidence item is too long")
        return normalized

    @model_validator(mode="after")
    def require_idea_currency(self) -> StrategyIdea:
        if self.estimated_cost_minor is not None and self.currency is None:
            raise ValueError("Idea currency is required with an estimate")
        return self


class ConversationTurnRequest(ControlModel):
    content: str = Field(min_length=1, max_length=20000)
    ideas: list[StrategyIdea] = Field(default_factory=list, max_length=10)
    project_intake: ProjectBootstrapRequest | None = None
    action: ActionDraft | None = None

    @field_validator("content")
    @classmethod
    def normalize_content(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def require_single_typed_action(self) -> ConversationTurnRequest:
        if self.project_intake is not None and self.action is not None:
            raise ValueError(
                "A turn can propose either a project bootstrap or one action"
            )
        return self


class ConversationTurnResponse(ControlModel):
    user_message: ConversationMessageResponse
    assistant_message: ConversationMessageResponse
    active_context: ConversationContext
    action: ActionResponse | None = None


class ThreadDetailResponse(ControlModel):
    thread: ThreadResponse
    messages: list[ConversationMessageResponse]
    actions: list[ActionResponse]


class ApprovalDecisionRequest(ControlModel):
    expected_status: str = Field(default="needs_approval")
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        return value.strip()


class ProjectActionDecisionRequest(ControlModel):
    """Decision-only input for a project-scoped Today action."""

    expected_status: Literal["needs_approval"] = "needs_approval"
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        return value.strip()


class ProjectActionDecisionResponse(ControlModel):
    action_id: UUID
    workspace_id: UUID
    project_id: UUID
    status: Literal["approved", "rejected", "revision_requested"]
    previous_status: Literal["needs_approval"]
    decided_by_auth_user_id: UUID
    decided_at: datetime
    reason: str
    replayed: bool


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
