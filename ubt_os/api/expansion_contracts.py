"""Typed contracts for controlled Phase 10 expansion."""
from __future__ import annotations

import math
import re
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)

from ubt_os.api.money_contracts import CurrencyCode

RiskClass = Literal[
    "white_general",
    "experimental",
    "high_risk",
    "custom_tenant",
]
RolloutMode = Literal["off", "shadow", "canary", "enabled"]
AutonomyLevel = Literal[
    "L0_ADVISORY",
    "L1_APPROVED_RUNBOOK",
    "L2_BOUNDED_AUTONOMY",
    "L3_EMERGENCY_CONTROL",
]
_KEY_PATTERN = r"^[a-z][a-z0-9_.-]{1,79}$"
_SECRET_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "authorization",
        "cookie",
        "credential",
        "credentials",
        "password",
        "secret",
        "token",
    }
)
_SECRET_SUFFIXES = (
    "_api_key",
    "_apikey",
    "_credential",
    "_credentials",
    "_password",
    "_secret",
    "_token",
)


class ExpansionModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _trimmed(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError("Value must not be blank")
    return normalized


def _public_configuration(value: dict[str, Any]) -> dict[str, Any]:
    remaining = [200]

    def walk(item: Any, depth: int) -> None:
        remaining[0] -= 1
        if remaining[0] < 0 or depth > 5:
            raise ValueError("Configuration is too complex")
        if isinstance(item, dict):
            for key, child in item.items():
                normalized = key.strip().lower()
                if (
                    not normalized
                    or len(normalized) > 100
                    or normalized in _SECRET_KEYS
                    or normalized.endswith(_SECRET_SUFFIXES)
                ):
                    raise ValueError(
                        "Secret-shaped configuration keys are forbidden"
                    )
                walk(child, depth + 1)
            return
        if isinstance(item, list):
            if len(item) > 100:
                raise ValueError("Configuration list is too large")
            for child in item:
                walk(child, depth + 1)
            return
        if isinstance(item, float) and not math.isfinite(item):
            raise ValueError("Configuration number is invalid")
        if not isinstance(item, (str, int, float, bool, type(None))):
            raise ValueError("Configuration value is invalid")
        if isinstance(item, str) and len(item) > 4000:
            raise ValueError("Configuration string is too large")

    walk(value, 0)
    return value


Key = Annotated[
    str,
    Field(pattern=_KEY_PATTERN),
    AfterValidator(_trimmed),
]


class StaffMemberRequest(ExpansionModel):
    role_key: Literal["admin", "editor", "viewer"]
    status: Literal["invited", "active", "suspended", "revoked"]
    expected_updated_at: datetime | None = None

    @field_validator("expected_updated_at")
    @classmethod
    def require_aware_version(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if (
            value is not None
            and (value.tzinfo is None or value.utcoffset() is None)
        ):
            raise ValueError("Expected update timestamp must include a timezone")
        return value


class StaffMemberResponse(ExpansionModel):
    workspace_id: UUID
    auth_user_id: UUID
    role_key: Literal["owner", "admin", "editor", "viewer"]
    status: Literal["invited", "active", "suspended", "revoked"]
    invited_by_auth_user_id: UUID | None
    joined_at: datetime | None
    created_at: datetime
    updated_at: datetime


class WorkspacePlatformRequest(ExpansionModel):
    rollout_mode: RolloutMode
    allowed_risk_classes: list[RiskClass] = Field(min_length=1, max_length=4)
    daily_publication_cap: int = Field(ge=1, le=1000)
    configuration: dict[str, Any] = Field(default_factory=dict)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("allowed_risk_classes")
    @classmethod
    def unique_risk_classes(
        cls,
        value: list[RiskClass],
    ) -> list[RiskClass]:
        if len(set(value)) != len(value):
            raise ValueError("Risk classes must be unique")
        return value

    @field_validator("configuration")
    @classmethod
    def validate_configuration(
        cls,
        value: dict[str, Any],
    ) -> dict[str, Any]:
        return _public_configuration(value)


class WorkspacePlatformResponse(ExpansionModel):
    workspace_id: UUID
    platform_key: str
    rollout_mode: RolloutMode
    allowed_risk_classes: list[RiskClass]
    daily_publication_cap: int
    configuration: dict[str, Any]
    version: int
    configured_by_auth_user_id: UUID
    created_at: datetime
    updated_at: datetime


class PlatformCapabilityResponse(ExpansionModel):
    platform_key: str
    display_name: str
    adapter_key: str
    capabilities: dict[str, Any]
    supported_risk_classes: list[RiskClass]
    maturity: Literal[
        "EXPERIMENTAL",
        "CANARY",
        "STABLE",
        "DEGRADED",
        "DISABLED",
    ]
    live_write_enabled: bool
    configuration_source: Literal[
        "canonical_adapter",
        "legacy_client",
        "planned",
    ]
    created_at: datetime
    updated_at: datetime


class DomainGroupRequest(ExpansionModel):
    group_key: Key
    risk_class: RiskClass
    ownership_mode: Literal["workspace", "custom_tenant"] = "workspace"
    status: Literal["planned", "active", "paused", "retired"] = "planned"
    custom_hostname_required: bool = False
    expected_version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_ownership(self) -> DomainGroupRequest:
        if self.risk_class == "custom_tenant":
            if (
                self.ownership_mode != "custom_tenant"
                or not self.custom_hostname_required
            ):
                raise ValueError(
                    "Custom tenant groups require custom ownership and hostname"
                )
        elif self.ownership_mode != "workspace":
            raise ValueError("Shared risk classes require workspace ownership")
        return self


class DomainGroupResponse(ExpansionModel):
    id: UUID
    workspace_id: UUID
    group_key: str
    risk_class: RiskClass
    ownership_mode: Literal["workspace", "custom_tenant"]
    status: Literal["planned", "active", "paused", "retired"]
    custom_hostname_required: bool
    derived_from_existing: bool
    version: int
    created_by_auth_user_id: UUID
    created_at: datetime
    updated_at: datetime


class RiskProfileRequest(ExpansionModel):
    profile_key: Key
    title: str = Field(min_length=1, max_length=160)
    risk_class: RiskClass
    domain_group_id: UUID
    allowed_platforms: list[
        Annotated[str, Field(pattern=r"^[a-z][a-z0-9_.-]{1,39}$")]
    ] = Field(min_length=1, max_length=20)
    autonomy_ceiling: AutonomyLevel
    manual_approval_required: bool = True
    max_daily_publications: int = Field(ge=1, le=1000)
    max_budget_minor: int | None = Field(default=None, ge=0)
    budget_currency: CurrencyCode | None = None
    prohibited_actions: list[Key] = Field(min_length=1, max_length=50)
    status: Literal["draft", "canary", "active", "paused", "retired"] = "draft"
    confirmation: str | None = Field(default=None, max_length=80)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return _trimmed(value)

    @field_validator("allowed_platforms", "prohibited_actions")
    @classmethod
    def unique_values(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("Values must be unique")
        return value

    @model_validator(mode="after")
    def validate_budget_and_high_risk(self) -> RiskProfileRequest:
        if (self.max_budget_minor is None) != (self.budget_currency is None):
            raise ValueError(
                "Budget amount and currency must be provided together"
            )
        if self.risk_class == "high_risk":
            required = {
                "account_farming",
                "ban_circumvention",
                "cloaking",
            }
            if (
                self.confirmation != "HIGH_RISK_PROFILE_APPROVED"
                or not self.manual_approval_required
                or self.autonomy_ceiling
                not in {"L0_ADVISORY", "L1_APPROVED_RUNBOOK"}
                or self.max_daily_publications > 5
                or not required.issubset(self.prohibited_actions)
            ):
                raise ValueError(
                    "High-risk profile requires explicit bounded approval"
                )
        return self


class RiskProfileResponse(ExpansionModel):
    id: UUID
    workspace_id: UUID
    profile_key: str
    title: str
    risk_class: RiskClass
    domain_group_id: UUID
    allowed_platforms: list[str]
    autonomy_ceiling: AutonomyLevel
    manual_approval_required: bool
    max_daily_publications: int
    max_budget_minor: int | None
    budget_currency: CurrencyCode | None
    prohibited_actions: list[str]
    status: Literal["draft", "canary", "active", "paused", "retired"]
    version: int
    configured_by_auth_user_id: UUID
    created_at: datetime
    updated_at: datetime


class UsageMeterRequest(ExpansionModel):
    project_id: UUID | None = None
    source_key: Key
    metric_key: Key
    quantity: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    unit: Annotated[
        str,
        Field(pattern=r"^[a-z][a-z0-9_.-]{1,39}$"),
    ]
    source_type: Literal[
        "api",
        "job",
        "publication",
        "report",
        "storage",
        "llm",
        "media",
        "manual",
    ]
    source_reference: SecretStr = Field(min_length=1, max_length=500)
    occurred_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("occurred_at")
    @classmethod
    def require_aware_occurred_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Usage timestamp must include a timezone")
        return value

    @field_validator("metadata")
    @classmethod
    def validate_metadata(
        cls,
        value: dict[str, Any],
    ) -> dict[str, Any]:
        return _public_configuration(value)


class UsageMeterResponse(ExpansionModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID | None
    metric_key: str
    quantity: Decimal
    unit: str
    source_type: str
    source_reference_hash: str
    idempotency_key: str
    occurred_at: datetime
    metadata: dict[str, Any]
    recorded_by_type: Literal["user", "service", "worker"]
    recorded_by_id: str
    recorded_at: datetime


class UsageQuotaResponse(ExpansionModel):
    quota_key: str
    period: Literal["daily", "weekly", "monthly", "lifetime"]
    limit_value: int
    used_value: Decimal
    remaining_value: Decimal
    status: Literal["ok", "warning", "exhausted"]


class UnboundedUsageResponse(ExpansionModel):
    metric_key: str
    used_value: Decimal
    unit: str


class UsageOverviewResponse(ExpansionModel):
    quotas: list[UsageQuotaResponse]
    unbounded_last_30_days: list[UnboundedUsageResponse]


class TariffPreviewResponse(ExpansionModel):
    tariff_key: str
    name: str
    description: str
    availability: Literal["future_preview", "retired"]
    quota_defaults: dict[str, Any]
    entitlements: dict[str, Any]
    billing_enabled: bool
    created_at: datetime
    updated_at: datetime


class SaaSHardeningAssessmentResponse(ExpansionModel):
    id: UUID
    workspace_id: UUID
    status: Literal["hardened", "blocked"]
    checks: dict[str, bool]
    blockers: list[str]
    public_launch_allowed: bool
    idempotency_key: str
    assessed_by_auth_user_id: UUID
    assessed_at: datetime


class ExpansionOverviewResponse(ExpansionModel):
    workspace_id: UUID
    members: list[StaffMemberResponse]
    platform_catalog: list[PlatformCapabilityResponse]
    workspace_platforms: list[WorkspacePlatformResponse]
    domain_groups: list[DomainGroupResponse]
    risk_profiles: list[RiskProfileResponse]
    usage: UsageOverviewResponse
    tariff_previews: list[TariffPreviewResponse]
    latest_saas_assessment: SaaSHardeningAssessmentResponse | None
    public_saas_launch_allowed: bool
    out_of_scope: list[
        Literal[
            "public_registration",
            "online_subscription_payment",
            "production_billing",
        ]
    ]
    generated_at: datetime


def valid_usage_source(value: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9._:/-]{1,500}", value))


def valid_platform_key(value: str) -> bool:
    return bool(re.fullmatch(r"[a-z][a-z0-9_.-]{1,39}", value))
