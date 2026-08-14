"""Типизированные контракты Publication Service и Account Fleet Phase 6."""
from __future__ import annotations

import math
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class PublicationModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _safe_json(value: Any) -> Any:
    remaining = [1500]

    def walk(item: Any, depth: int) -> None:
        remaining[0] -= 1
        if remaining[0] < 0 or depth > 8:
            raise ValueError("Payload is too complex")
        if isinstance(item, dict):
            for key, child in item.items():
                normalized = str(key).strip().lower()
                sensitive = (
                    normalized
                    in {
                        "authorization",
                        "cookie",
                        "credential",
                        "credentials",
                        "password",
                        "secret",
                        "token",
                        "api_key",
                        "apikey",
                    }
                    or normalized.endswith(
                        (
                            "_credential",
                            "_credentials",
                            "_password",
                            "_secret",
                            "_token",
                            "_api_key",
                            "_apikey",
                        )
                    )
                )
                if not normalized or len(normalized) > 100 or sensitive:
                    raise ValueError("Secret-shaped payload keys are forbidden")
                walk(child, depth + 1)
        elif isinstance(item, list):
            if len(item) > 300:
                raise ValueError("Payload list is too large")
            for child in item:
                walk(child, depth + 1)
        elif isinstance(item, float) and not math.isfinite(item):
            raise ValueError("Payload number is invalid")
        elif not isinstance(item, (str, int, float, bool, type(None))):
            raise ValueError("Payload value is invalid")
        elif isinstance(item, str) and len(item) > 50_000:
            raise ValueError("Payload string is too large")

    walk(value, 0)
    return value


class IntegrationMaturity(StrEnum):
    EXPERIMENTAL = "EXPERIMENTAL"
    CANARY = "CANARY"
    STABLE = "STABLE"
    DEGRADED = "DEGRADED"
    DISABLED = "DISABLED"


class AccountStatus(StrEnum):
    ACTIVE = "active"
    WARMING = "warming"
    LIMITED = "limited"
    DEGRADED = "degraded"
    TOKEN_EXPIRING = "token_expiring"
    AUTH_FAILED = "auth_failed"
    RESTRICTED = "restricted"
    PAUSED = "paused"
    QUARANTINED = "quarantined"
    ARCHIVED = "archived"


class AccountMode(StrEnum):
    UNIFIED_BRAND = "UNIFIED_BRAND"
    THEMATIC_PAGE = "THEMATIC_PAGE"
    PERSONA = "PERSONA"
    MASTER_DERIVED = "MASTER_DERIVED"
    MIXED = "MIXED"


class ReusePolicy(StrEnum):
    EXACT_REUSE_ALLOWED = "EXACT_REUSE_ALLOWED"
    PLATFORM_ADAPTATION_REQUIRED = "PLATFORM_ADAPTATION_REQUIRED"
    ACCOUNT_EDITION_REQUIRED = "ACCOUNT_EDITION_REQUIRED"
    FULL_UNIQUE_REQUIRED = "FULL_UNIQUE_REQUIRED"


class PlatformConnectionRequest(PublicationModel):
    platform: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,39}$")
    adapter_key: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,79}$")
    external_connection_ref: str = Field(min_length=1, max_length=300)
    credential_reference: str | None = Field(
        default=None,
        pattern=(
            r"^(vault|supabase-vault|env|secret-manager)"
            r"://[A-Za-z0-9._:/-]+$"
        ),
    )
    capabilities: dict[str, Any] = Field(default_factory=dict)
    maturity: Literal["EXPERIMENTAL", "CANARY"] = "EXPERIMENTAL"
    operational_status: Literal["inactive", "validating", "connected"] = "inactive"
    token_status: Literal["unknown", "valid", "expiring", "not_applicable"] = "unknown"
    token_expires_at: datetime | None = None
    refresh_after: datetime | None = None

    @field_validator("external_connection_ref")
    @classmethod
    def normalize_reference(cls, value: str) -> str:
        normalized = value.strip()
        if any(
            marker in normalized.lower()
            for marker in ("token", "secret", "password", "api_key", "apikey")
        ):
            raise ValueError("External reference looks like a secret")
        return normalized

    @field_validator("capabilities")
    @classmethod
    def validate_capabilities(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)

    @model_validator(mode="after")
    def validate_refresh_window(self) -> PlatformConnectionRequest:
        if (
            self.refresh_after
            and self.token_expires_at
            and self.refresh_after >= self.token_expires_at
        ):
            raise ValueError("refresh_after must precede token_expires_at")
        return self


class PlatformConnectionUpdateRequest(PublicationModel):
    expected_version: int = Field(ge=1)
    capabilities: dict[str, Any] | None = None
    maturity: IntegrationMaturity | None = None
    operational_status: Literal[
        "inactive",
        "validating",
        "connected",
        "degraded",
        "auth_failed",
        "disabled",
    ] | None = None
    token_status: Literal[
        "unknown",
        "valid",
        "expiring",
        "expired",
        "refresh_failed",
        "not_applicable",
    ] | None = None
    token_expires_at: datetime | None = None
    refresh_after: datetime | None = None
    validated: bool | None = None
    last_error_code: str | None = Field(
        default=None,
        pattern=r"^[a-z][a-z0-9_.-]{1,99}$",
    )
    last_error_summary: str | None = Field(default=None, max_length=1000)
    stable_promotion_confirmed: bool = False
    promotion_evidence: str | None = Field(default=None, max_length=2000)

    @field_validator("capabilities")
    @classmethod
    def validate_capabilities(
        cls,
        value: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        return _safe_json(value) if value is not None else None


class FleetAccountRequest(PublicationModel):
    external_account_id: str = Field(min_length=1, max_length=300)
    display_name: str = Field(min_length=1, max_length=200)
    brand_profile_id: UUID | None = None
    persona_profile_id: UUID | None = None
    market_id: UUID | None = None
    account_mode: AccountMode
    risk_class: Literal["white", "general", "experimental", "high_risk"] = "white"
    status: AccountStatus = AccountStatus.PAUSED
    health_score: int = Field(default=100, ge=0, le=100)
    publish_daily_cap: int = Field(default=3, ge=1, le=1000)
    min_interval_seconds: int = Field(default=3600, ge=60, le=86400)
    timezone: str = Field(default="UTC", min_length=1, max_length=100)
    reuse_policy: ReusePolicy
    master_account_id: UUID | None = None
    auto_pause_threshold: int = Field(default=3, ge=1, le=20)
    legacy_account_id: str | None = Field(default=None, max_length=300)

    @field_validator(
        "external_account_id",
        "display_name",
        "timezone",
        "legacy_account_id",
    )
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Value must not be blank")
        return normalized


class AccountFleetEditionBinding(PublicationModel):
    """Honest Account Edition linkage for a fleet item.

    ``account_editions.account_reference`` is not a foreign key to
    ``fleet_accounts``.  The read model therefore never invents a binding.
    """

    status: Literal["available", "unavailable"]
    edition_ids: list[UUID] = Field(default_factory=list)
    reason: str | None = None


class AccountFleetAudit(PublicationModel):
    actor_id: str | None = None
    occurred_at: datetime | None = None
    source: Literal["fleet_accounts", "account_health_events"]


class AccountFleetItem(PublicationModel):
    account_id: UUID
    workspace_id: UUID
    project_id: UUID
    display_name: str
    platform: str
    status: str
    risk_class: str
    health: str
    safety: str
    health_score: int | None = Field(default=None, ge=0, le=100)
    publishable: bool
    health_reasons: list[str] = Field(default_factory=list)
    version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime
    freshness: Literal["fresh", "stale", "unknown"]
    provenance: Literal["fleet_accounts", "account_health_events", "mixed"]
    availability: Literal["ready", "partial", "unavailable"]
    edition_binding: AccountFleetEditionBinding
    audit: AccountFleetAudit


class AccountFleetSummary(PublicationModel):
    total: int = Field(ge=0)
    ready: int = Field(ge=0)
    partial: int = Field(ge=0)
    unavailable: int = Field(ge=0)


class AccountFleetListResponse(PublicationModel):
    status: Literal["ready", "empty", "partial", "unavailable"]
    workspace_id: UUID
    project_id: UUID
    items: list[AccountFleetItem] = Field(default_factory=list)
    summary: AccountFleetSummary
    freshness: dict[str, Any]
    unavailable_reason: str | None = None


class AccountFleetDetailResponse(PublicationModel):
    status: Literal["ready", "partial", "unavailable"]
    workspace_id: UUID
    project_id: UUID
    item: AccountFleetItem | None = None
    freshness: dict[str, Any]
    unavailable_reason: str | None = None


class AccountHealthRequest(PublicationModel):
    event_type: Literal[
        "connection_check",
        "token_lifecycle",
        "platform_signal",
        "publication_success",
        "publication_failure",
        "manual_status",
    ] = "manual_status"
    current_status: AccountStatus
    health_score: int = Field(ge=0, le=100)
    reason_code: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,99}$")
    reason_summary: str = Field(min_length=1, max_length=1000)
    details: dict[str, Any] = Field(default_factory=dict)
    observed_at: datetime | None = None

    @field_validator("details")
    @classmethod
    def validate_details(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)


class CalendarSlotRequest(PublicationModel):
    requested_for: datetime
    slot_kind: Literal["baseline", "optimized", "manual"] = "baseline"


class PublicationDraftRequest(PublicationModel):
    account_id: UUID
    account_edition_id: UUID
    calendar_slot_id: UUID
    content_snapshot: dict[str, Any]
    policy_snapshot: dict[str, Any] = Field(default_factory=dict)
    action_proposal_id: UUID | None = None
    max_attempts: int = Field(default=8, ge=1, le=100)

    @field_validator("content_snapshot", "policy_snapshot")
    @classmethod
    def validate_snapshots(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)


class PublicationVersionRequest(PublicationModel):
    expected_version: int = Field(ge=1)


class PublicationRetryRequest(PublicationVersionRequest):
    reason: str = Field(min_length=10, max_length=1000)


class PublicationCancelRequest(PublicationVersionRequest):
    reason: str = Field(min_length=5, max_length=1000)


class PublicationResourceResponse(PublicationModel):
    resource_type: str
    resource_id: UUID
    workspace_id: UUID
    project_id: UUID
    data: dict[str, Any]
