"""Typed Phase 2 workspace and project domain contracts."""
from __future__ import annotations

import math
import re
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

from ubt_os.api.money_contracts import CurrencyCode

_SLUG_PATTERN = r"^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$"
_KEY_PATTERN = r"^[a-z][a-z0-9_.-]{1,79}$"
_EVENT_KEY_PATTERN = r"^[A-Z][A-Z0-9_]{1,99}$"
_SECRET_KEY_FRAGMENTS = (
    "authorization",
    "cookie",
    "credential",
    "password",
    "secret",
    "token",
)


class DomainModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _trimmed(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError("Value must not be blank")
    return normalized


ShortName = Annotated[
    str,
    Field(min_length=1, max_length=160),
    AfterValidator(_trimmed),
]
DisplayName = Annotated[
    str,
    Field(min_length=1, max_length=200),
    AfterValidator(_trimmed),
]
Identifier = Annotated[
    str,
    Field(min_length=1, max_length=200, pattern=r"^[^\x00-\x1f]+$"),
]
Slug = Annotated[str, Field(pattern=_SLUG_PATTERN)]
DomainKey = Annotated[str, Field(pattern=_KEY_PATTERN)]
EventKey = Annotated[str, Field(pattern=_EVENT_KEY_PATTERN)]


def _validate_public_json(
    value: dict[str, Any],
    *,
    depth: int = 0,
    item_budget: int = 200,
) -> dict[str, Any]:
    remaining = [item_budget]

    def walk(item: Any, *, current_depth: int) -> None:
        remaining[0] -= 1
        if remaining[0] < 0 or current_depth > 5:
            raise ValueError("Configuration is too complex")
        if isinstance(item, dict):
            if len(item) > 100:
                raise ValueError("Configuration is too complex")
            for key, child in item.items():
                normalized_key = key.strip().lower()
                if (
                    not normalized_key
                    or len(normalized_key) > 100
                    or any(
                        fragment in normalized_key
                        for fragment in _SECRET_KEY_FRAGMENTS
                    )
                ):
                    raise ValueError(
                        "Secret-shaped configuration keys are forbidden"
                    )
                walk(child, current_depth=current_depth + 1)
            return
        if isinstance(item, list):
            if len(item) > 100:
                raise ValueError("Configuration list is too large")
            for child in item:
                walk(child, current_depth=current_depth + 1)
            return
        if not isinstance(item, (str, int, float, bool, type(None))):
            raise ValueError("Configuration value is invalid")
        if isinstance(item, float) and not math.isfinite(item):
            raise ValueError("Configuration number is invalid")
        if isinstance(item, str) and len(item) > 4000:
            raise ValueError("Configuration string is too large")

    walk(value, current_depth=depth)
    return value


class AutonomyLevel(StrEnum):
    L0_ADVISORY = "L0_ADVISORY"
    L1_APPROVED_RUNBOOK = "L1_APPROVED_RUNBOOK"
    L2_BOUNDED_AUTONOMY = "L2_BOUNDED_AUTONOMY"
    L3_EMERGENCY_CONTROL = "L3_EMERGENCY_CONTROL"


class RiskClass(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class BudgetEnvelope(DomainModel):
    limit_minor: int = Field(ge=0)
    scale: int = Field(default=0, ge=0, le=18)
    currency: CurrencyCode
    period: Literal["daily", "weekly", "monthly", "campaign"]


class ProjectPolicyDocument(DomainModel):
    goal: DisplayName
    primary_kpi: DomainKey
    conversion_events: list[EventKey] = Field(min_length=1, max_length=50)
    source_ids: list[UUID] = Field(default_factory=list, max_length=100)
    allowed_platforms: list[
        Literal[
            "tiktok",
            "youtube",
            "instagram",
            "telegram",
            "facebook",
            "pinterest",
            "rutube",
            "vk",
            "dzen",
            "threads",
            "twitter",
            "linkedin",
        ]
    ] = Field(default_factory=list, max_length=20)
    account_ids: list[Identifier] = Field(default_factory=list, max_length=500)
    formats: list[DomainKey] = Field(default_factory=list, max_length=100)
    brand_rules: dict[str, Any] = Field(default_factory=dict)
    persona_rules: dict[str, Any] = Field(default_factory=dict)
    claims_rules: dict[str, Any] = Field(default_factory=dict)
    risk_class: RiskClass
    autonomy_levels: dict[str, AutonomyLevel] = Field(min_length=1, max_length=20)
    approved_runbooks: list[DomainKey] = Field(
        default_factory=list,
        max_length=100,
    )
    budget_envelope: BudgetEnvelope | None = None
    expensive_action_threshold_minor: int | None = Field(default=None, ge=0)
    publication_rules: dict[str, Any] = Field(default_factory=dict)
    pause_rules: dict[str, Any] = Field(default_factory=dict)
    reporting_schedule: str = Field(min_length=1, max_length=200)
    research_budget_minor: int = Field(default=0, ge=0)
    allowed_external_tools: list[DomainKey] = Field(
        default_factory=list,
        max_length=100,
    )
    prohibited_actions: list[DomainKey] = Field(
        default_factory=list,
        max_length=100,
    )

    @field_validator(
        "brand_rules",
        "persona_rules",
        "claims_rules",
        "publication_rules",
        "pause_rules",
    )
    @classmethod
    def validate_public_policy_json(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_public_json(value)

    @field_validator("autonomy_levels")
    @classmethod
    def validate_autonomy_domains(
        cls,
        value: dict[str, AutonomyLevel],
    ) -> dict[str, AutonomyLevel]:
        if any(re.fullmatch(_KEY_PATTERN, key) is None for key in value):
            raise ValueError("Autonomy domain key is invalid")
        return value

    @field_validator("approved_runbooks")
    @classmethod
    def require_unique_runbooks(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("Approved runbooks must be unique")
        return value


class WorkspaceCreateRequest(DomainModel):
    slug: Slug
    name: ShortName


class ProjectCreateRequest(DomainModel):
    slug: Slug
    name: ShortName
    description: str | None = Field(default=None, max_length=2000)
    initial_policy: ProjectPolicyDocument
    policy_reason: str = Field(
        default="Initial project policy",
        min_length=1,
        max_length=1000,
    )

    @field_validator("description", "policy_reason")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _trimmed(value)


class MarketCreateRequest(DomainModel):
    """Canonical v3 subproject: one project-local GEO/language market."""
    name: ShortName
    geo_country_codes: list[
        Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
    ] = Field(min_length=1, max_length=20)
    languages: list[
        Annotated[str, Field(pattern=r"^[a-z]{2,3}(?:-[A-Z]{2})?$")]
    ] = Field(min_length=1, max_length=20)
    timezone: str = Field(
        min_length=1,
        max_length=100,
        pattern=(
            r"^(?:UTC|[A-Za-z][A-Za-z0-9._+-]*"
            r"(?:/[A-Za-z][A-Za-z0-9._+-]*)+)$"
        ),
    )
    local_policy: dict[str, Any] = Field(default_factory=dict)
    # Optional for legacy-compatible callers; hierarchy-aware callers provide
    # the canonical subproject_id and PostgreSQL composite scope checks it.
    subproject_id: UUID | None = None

    @field_validator("geo_country_codes", "languages")
    @classmethod
    def require_unique_values(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("Values must be unique")
        return value

    @field_validator("local_policy")
    @classmethod
    def validate_local_policy(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_public_json(value)


class SubprojectCreateRequest(MarketCreateRequest):
    """Explicit R1 name for the canonical v3 Market subproject entity."""

    slug: Slug
    project_policy_id: UUID
    policy_version_id: UUID


class SourceType(StrEnum):
    PARTNER_NETWORK = "partner_network"
    ADVERTISER = "advertiser"
    MARKETPLACE = "marketplace"
    OWNED_BUSINESS = "owned_business"
    CONTENT_REWARDS = "content_rewards"
    OTHER = "other"


class SourceCreateRequest(DomainModel):
    project_id: UUID | None = None
    source_type: SourceType
    name: ShortName
    external_ref: str | None = Field(default=None, max_length=300)
    configuration: dict[str, Any] = Field(default_factory=dict)

    @field_validator("configuration")
    @classmethod
    def validate_configuration(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_public_json(value)


class OfferCreateRequest(DomainModel):
    project_id: UUID
    source_id: UUID | None = None
    name: DisplayName
    external_ref: str | None = Field(default=None, max_length=300)
    destination_url: AnyHttpUrl | None = None
    terms: dict[str, Any] = Field(default_factory=dict)

    @field_validator("destination_url")
    @classmethod
    def require_https(
        cls,
        value: AnyHttpUrl | None,
    ) -> AnyHttpUrl | None:
        if value is not None and value.scheme != "https":
            raise ValueError("Offer destination must use HTTPS")
        if value is not None and (value.username is not None or value.password is not None):
            raise ValueError("Offer destination must not contain credentials")
        if value is not None and len(str(value)) > 2000:
            raise ValueError("Offer destination is too long")
        return value

    @field_validator("terms")
    @classmethod
    def validate_terms(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_public_json(value)


class CampaignCreateRequest(DomainModel):
    project_id: UUID
    subproject_id: UUID | None = None
    market_id: UUID | None = None
    source_id: UUID | None = None
    offer_id: UUID | None = None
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
    name: DisplayName
    objective: str = Field(min_length=1, max_length=1000)
    primary_conversion_key: EventKey
    conversion_schema: dict[str, Any]
    budget_minor: int | None = Field(default=None, ge=0)
    budget_scale: int = Field(default=0, ge=0, le=18)
    budget_currency: CurrencyCode | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @field_validator("conversion_schema")
    @classmethod
    def validate_conversion_schema(
        cls,
        value: dict[str, Any],
    ) -> dict[str, Any]:
        return _validate_public_json(value)

    @field_validator("objective")
    @classmethod
    def normalize_objective(cls, value: str) -> str:
        return _trimmed(value)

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
    def validate_budget_and_period(self) -> CampaignCreateRequest:
        if (self.budget_minor is None) != (self.budget_currency is None):
            raise ValueError("Budget amount and currency must be provided together")
        if (
            self.starts_at is not None
            and self.ends_at is not None
            and self.ends_at <= self.starts_at
        ):
            raise ValueError("Campaign end must follow its start")
        return self


class PolicyVersionCreateRequest(DomainModel):
    content: ProjectPolicyDocument
    reason: str = Field(min_length=1, max_length=1000)
    applies_to_existing_actions: bool = False

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        return _trimmed(value)


class DomainMutationResponse(DomainModel):
    status: Literal["ok"] = "ok"
    resource_type: Literal[
        "workspace",
        "project",
        "subproject",
        "market",
        "source",
        "offer",
        "campaign",
        "policy_version",
    ]
    resource_id: UUID
    workspace_id: UUID
    version: int | None = Field(default=None, ge=1)


class ProjectActivateResponse(DomainModel):
    project_id: UUID
    workspace_id: UUID
    previous_status: Literal["draft", "active"]
    project_status: Literal["active"]
    replayed: bool = False


class WorkspaceResponse(DomainModel):
    id: UUID
    slug: Slug
    name: ShortName
    status: Literal["active", "suspended", "archived"]
    role: Literal["owner", "admin", "editor", "viewer"]


class WorkspaceListItem(WorkspaceResponse):
    created_at: datetime


class WorkspacePage(DomainModel):
    items: list[WorkspaceListItem]
    next_cursor: str | None = None


class TaskStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    REJECTED = "rejected"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskCreateRequest(DomainModel):
    project_id: UUID | None = None
    task_type: DomainKey = "content_pipeline"
    title: DisplayName
    description: str | None = Field(default=None, max_length=4000)
    plan: str | None = Field(default=None, max_length=12000)
    params: dict[str, Any] = Field(default_factory=dict)

    @field_validator("description", "plan")
    @classmethod
    def normalize_task_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _trimmed(value)

    @field_validator("params")
    @classmethod
    def validate_task_params(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_public_json(value, item_budget=500)


class TaskDecisionRequest(DomainModel):
    expected_version: int = Field(ge=1)


class TaskResponse(DomainModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID | None = None
    task_type: DomainKey
    title: DisplayName
    description: str | None = None
    plan: str | None = None
    params: dict[str, Any]
    status: TaskStatus
    progress_step: int = Field(ge=0)
    error_summary: str | None = None
    created_by_auth_user_id: UUID
    version: int = Field(ge=1)
    archived_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class TaskPage(DomainModel):
    items: list[TaskResponse]
    next_cursor: str | None = None


class JobStatus(StrEnum):
    SCHEDULED = "scheduled"
    QUEUED = "queued"
    RUNNING = "running"
    RETRY_WAIT = "retry_wait"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"
    CANCELLED = "cancelled"


class TaskApprovalResponse(DomainModel):
    task_id: UUID
    job_id: UUID
    task_version: int = Field(ge=1)
    task_status: TaskStatus
    job_status: JobStatus


class JobResponse(DomainModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID | None = None
    task_id: UUID | None = None
    job_type: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,99}$")
    handler_version: int = Field(ge=1)
    status: JobStatus
    priority: int = Field(ge=0, le=100)
    attempts_count: int = Field(ge=0)
    max_attempts: int = Field(ge=1)
    available_at: datetime
    leased_until: datetime | None = None
    run_deadline_at: datetime | None = None
    last_error_code: str | None = None
    last_error_summary: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None


class JobPage(DomainModel):
    items: list[JobResponse]
    next_cursor: str | None = None
