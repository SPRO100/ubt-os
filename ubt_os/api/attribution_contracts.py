"""Typed contracts for Phase 7 attribution and project economics."""
from __future__ import annotations

import math
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)

Currency = str
RiskClass = Literal[
    "white_general",
    "experimental",
    "high_risk",
    "custom_tenant",
]


class AttributionModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _safe_object(value: dict[str, Any]) -> dict[str, Any]:
    remaining = [1500]

    def walk(item: Any, depth: int) -> None:
        remaining[0] -= 1
        if remaining[0] < 0 or depth > 8:
            raise ValueError("Payload is too complex")
        if isinstance(item, dict):
            for key, child in item.items():
                normalized = str(key).strip().lower()
                if (
                    not normalized
                    or len(normalized) > 100
                    or normalized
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
                ):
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


def _currency(value: str | None) -> str | None:
    return value.strip().upper() if value is not None else None


class TrackingDomainRequest(AttributionModel):
    group_key: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,79}$")
    hostname: str = Field(min_length=3, max_length=253)
    risk_class: RiskClass = "white_general"
    status: Literal["active", "paused"] = "paused"
    tls_verified: bool = False

    @field_validator("hostname")
    @classmethod
    def normalize_hostname(cls, value: str) -> str:
        normalized = value.strip().lower().rstrip(".")
        if (
            "://" in normalized
            or "/" in normalized
            or "." not in normalized
        ):
            raise ValueError("hostname must be a bare DNS name")
        return normalized

    @model_validator(mode="after")
    def active_requires_tls(self) -> TrackingDomainRequest:
        if self.status == "active" and not self.tls_verified:
            raise ValueError("active domain requires verified TLS")
        return self


class TrackingDomainUpdateRequest(AttributionModel):
    expected_version: int = Field(ge=1)
    status: Literal["active", "paused", "retired"] | None = None
    tls_verified: bool | None = None


class TrackingLinkRequest(AttributionModel):
    domain_id: UUID
    market_id: UUID | None = None
    campaign_id: UUID | None = None
    source_id: UUID | None = None
    offer_id: UUID | None = None
    revision_id: UUID | None = None
    platform_variant_id: UUID | None = None
    account_edition_id: UUID | None = None
    publication_job_id: UUID | None = None
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{2,119}$")
    destination_url: str = Field(min_length=9, max_length=2000)
    risk_class: RiskClass = "white_general"
    status: Literal["active", "paused"] = "paused"
    attribution_window_days: int = Field(default=30, ge=1, le=365)
    allowed_subids: list[
        Literal[
            "subid",
            "subid1",
            "subid2",
            "subid3",
            "subid4",
            "subid5",
            "keyword",
            "promo_code",
        ]
    ] = Field(default_factory=list, max_length=10)
    max_clicks_per_minute: int = Field(default=120, ge=1, le=10_000)
    expires_at: datetime | None = None

    @field_validator("destination_url")
    @classmethod
    def validate_destination(cls, value: str) -> str:
        parsed = urlsplit(value.strip())
        if (
            parsed.scheme != "https"
            or not parsed.netloc
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("destination_url must be an HTTPS URL without credentials")
        return value.strip()

    @field_validator("allowed_subids")
    @classmethod
    def unique_subids(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("allowed_subids must be unique")
        return value


class TrackingLinkUpdateRequest(AttributionModel):
    expected_version: int = Field(ge=1)
    status: Literal["active", "paused", "expired", "archived"] | None = None
    expires_at: datetime | None = None
    max_clicks_per_minute: int | None = Field(default=None, ge=1, le=10_000)


class ConversionDefinitionRequest(AttributionModel):
    campaign_id: UUID | None = None
    event_key: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,99}$")
    display_name: str = Field(min_length=1, max_length=200)
    validation_schema: dict[str, Any]
    is_primary: bool = False
    is_monetary: bool = False
    default_currency: Currency | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9]{3,12}$",
    )
    version: int = Field(default=1, ge=1)
    supersedes_id: UUID | None = None

    @field_validator("validation_schema")
    @classmethod
    def validate_schema(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_object(value)

    @field_validator("default_currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        return _currency(value)

    @model_validator(mode="after")
    def validate_version_and_money(self) -> ConversionDefinitionRequest:
        if self.is_monetary != (self.default_currency is not None):
            raise ValueError("monetary definitions require exactly one default currency")
        if (self.version == 1) != (self.supersedes_id is None):
            raise ValueError("version and supersedes_id do not form a valid lineage")
        return self


class ConversionIngestRequest(AttributionModel):
    definition_id: UUID
    campaign_id: UUID | None = None
    supersedes_id: UUID | None = None
    external_event_id: str = Field(min_length=1, max_length=300)
    source_key: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,79}$")
    click_id: UUID | None = None
    attribution_key: SecretStr | None = Field(default=None, max_length=500)
    event_key: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,99}$")
    status: Literal[
        "pending",
        "qualified",
        "approved",
        "paid",
        "rejected",
        "cancelled",
        "reversed",
    ]
    value_amount: Decimal | None = Field(default=None, ge=0)
    currency: Currency | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9]{3,12}$",
    )
    occurred_at: datetime
    attribution_window_days: int = Field(default=30, ge=1, le=365)
    raw_payload_reference: str | None = Field(
        default=None,
        pattern=(
            r"^(vault|s3|supabase-storage|archive)"
            r"://[A-Za-z0-9._:/-]+$"
        ),
    )
    event_data: dict[str, Any] = Field(default_factory=dict)
    source_reported_attribution: dict[str, Any] = Field(default_factory=dict)

    @field_validator("event_data", "source_reported_attribution")
    @classmethod
    def validate_objects(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_object(value)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        return _currency(value)

    @model_validator(mode="after")
    def validate_status_lineage(self) -> ConversionIngestRequest:
        if (self.value_amount is None) != (self.currency is None):
            raise ValueError("value_amount and currency must be supplied together")
        if self.status == "reversed" and self.supersedes_id is None:
            raise ValueError("reversed conversion must supersede a paid event")
        return self


class LeadIngestRequest(AttributionModel):
    campaign_id: UUID | None = None
    definition_id: UUID | None = None
    supersedes_id: UUID | None = None
    click_id: UUID | None = None
    external_event_id: str = Field(min_length=1, max_length=300)
    adapter_type: Literal[
        "telegram",
        "form",
        "webhook",
        "tracked_landing",
        "manual",
    ]
    event_type: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,99}$")
    status: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,39}$")
    contact_reference: SecretStr | None = Field(default=None, max_length=500)
    keyword: SecretStr | None = Field(default=None, max_length=500)
    occurred_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_object(value)


class ProviderRequest(AttributionModel):
    provider_key: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,79}$")
    category: Literal[
        "llm",
        "image",
        "video",
        "stock_media",
        "tts",
        "transcription",
        "scheduler",
        "tracking",
        "external_tool",
    ]
    display_name: str = Field(min_length=1, max_length=160)
    price_per_unit: Decimal = Field(ge=0)
    currency: Currency = Field(pattern=r"^[A-Za-z0-9]{3,12}$")
    unit: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,39}$")
    quality_score: Decimal = Field(ge=0, le=100)
    latency_ms: int = Field(ge=0)
    success_rate: Decimal = Field(ge=0, le=1)
    supported_formats: list[str] = Field(min_length=1, max_length=100)
    limits: dict[str, Any] = Field(default_factory=dict)
    health: Literal["healthy", "degraded", "unavailable", "disabled"] = "healthy"
    maturity: Literal[
        "EXPERIMENTAL",
        "CANARY",
        "STABLE",
        "DEGRADED",
        "DISABLED",
    ] = "EXPERIMENTAL"
    approval_threshold_amount: Decimal | None = Field(default=None, ge=0)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("supported_formats")
    @classmethod
    def normalize_formats(cls, value: list[str]) -> list[str]:
        normalized = sorted({item.strip().lower() for item in value if item.strip()})
        if not normalized or any(len(item) > 100 for item in normalized):
            raise ValueError("supported_formats are invalid")
        return normalized

    @field_validator("limits")
    @classmethod
    def validate_limits(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_object(value)


class ProviderUpdateRequest(AttributionModel):
    expected_version: int = Field(ge=1)
    price_per_unit: Decimal | None = Field(default=None, ge=0)
    quality_score: Decimal | None = Field(default=None, ge=0, le=100)
    latency_ms: int | None = Field(default=None, ge=0)
    success_rate: Decimal | None = Field(default=None, ge=0, le=1)
    limits: dict[str, Any] | None = None
    health: Literal["healthy", "degraded", "unavailable", "disabled"] | None = None
    maturity: Literal[
        "EXPERIMENTAL",
        "CANARY",
        "STABLE",
        "DEGRADED",
        "DISABLED",
    ] | None = None
    approval_threshold_amount: Decimal | None = Field(default=None, ge=0)

    @field_validator("limits")
    @classmethod
    def validate_limits(
        cls,
        value: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        return _safe_object(value) if value is not None else None


class ProviderBenchmarkRequest(AttributionModel):
    benchmark_key: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,99}$")
    sample_size: int = Field(gt=0)
    quality_score: Decimal = Field(ge=0, le=100)
    latency_p50_ms: int = Field(ge=0)
    latency_p95_ms: int = Field(ge=0)
    success_rate: Decimal = Field(ge=0, le=1)
    cost_per_success: Decimal | None = Field(default=None, ge=0)
    currency: Currency | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9]{3,12}$",
    )
    evidence_reference: str | None = Field(
        default=None,
        pattern=(
            r"^(vault|s3|supabase-storage|archive)"
            r"://[A-Za-z0-9._:/-]+$"
        ),
    )
    measured_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        return _currency(value)

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_object(value)

    @model_validator(mode="after")
    def validate_benchmark(self) -> ProviderBenchmarkRequest:
        if self.latency_p95_ms < self.latency_p50_ms:
            raise ValueError("latency_p95_ms must not be below latency_p50_ms")
        if (self.cost_per_success is None) != (self.currency is None):
            raise ValueError("benchmark cost and currency must be supplied together")
        return self


class ExchangeRateRequest(AttributionModel):
    base_currency: Currency = Field(pattern=r"^[A-Za-z0-9]{3,12}$")
    quote_currency: Currency = Field(pattern=r"^[A-Za-z0-9]{3,12}$")
    rate: Decimal = Field(gt=0)
    source_key: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,79}$")
    observed_at: datetime

    @field_validator("base_currency", "quote_currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def currencies_differ(self) -> ExchangeRateRequest:
        if self.base_currency == self.quote_currency:
            raise ValueError("base and quote currencies must differ")
        return self


class CostEventRequest(AttributionModel):
    campaign_id: UUID | None = None
    action_proposal_id: UUID | None = None
    job_id: UUID | None = None
    master_creative_id: UUID | None = None
    revision_id: UUID | None = None
    provider_id: UUID | None = None
    operation: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,79}$")
    units: Decimal = Field(gt=0)
    unit: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,39}$")
    amount: Decimal = Field(ge=0)
    currency: Currency = Field(pattern=r"^[A-Za-z0-9]{3,12}$")
    exchange_rate_snapshot: dict[str, Any] = Field(default_factory=dict)
    base_amount: Decimal | None = Field(default=None, ge=0)
    base_currency: Currency | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9]{3,12}$",
    )
    status: Literal["estimated", "committed", "incurred", "credited", "voided"]
    event_kind: Literal["source", "allocation", "adjustment"] = "source"
    source_event_id: UUID | None = None
    allocation_method: Literal[
        "equal",
        "usage",
        "impressions",
        "conversions",
        "manual",
    ] | None = None
    occurred_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("currency", "base_currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        return _currency(value)

    @field_validator("exchange_rate_snapshot", "metadata")
    @classmethod
    def validate_objects(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_object(value)

    @model_validator(mode="after")
    def validate_lineage(self) -> CostEventRequest:
        if (self.base_amount is None) != (self.base_currency is None):
            raise ValueError("base amount and currency must be supplied together")
        if self.event_kind == "source":
            if self.source_event_id is not None or self.allocation_method is not None:
                raise ValueError("source costs cannot reference a source cost")
        elif self.source_event_id is None:
            raise ValueError("allocation and adjustment require source_event_id")
        if self.event_kind == "allocation" and self.allocation_method is None:
            raise ValueError("allocation requires allocation_method")
        if self.event_kind != "allocation" and self.allocation_method is not None:
            raise ValueError("allocation_method is only valid for allocations")
        return self


class EconomicsPeriodRequest(AttributionModel):
    period_start: datetime
    period_end: datetime
    base_currency: Currency = Field(pattern=r"^[A-Za-z0-9]{3,12}$")

    @field_validator("base_currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def validate_period(self) -> EconomicsPeriodRequest:
        if self.period_end <= self.period_start:
            raise ValueError("period_end must be after period_start")
        return self


class ProviderRoutePreviewRequest(AttributionModel):
    category: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,39}$")
    output_format: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,99}$")
    units: Decimal = Field(gt=0)
    currency: Currency = Field(pattern=r"^[A-Za-z0-9]{3,12}$")
    minimum_quality: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    minimum_success_rate: Decimal = Field(default=Decimal("0"), ge=0, le=1)
    maximum_latency_ms: int | None = Field(default=None, ge=0)
    budget: Decimal | None = Field(default=None, ge=0)
    allow_canary: bool = False

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.strip().upper()


class AttributionResourceResponse(AttributionModel):
    resource_type: str
    resource_id: UUID
    workspace_id: UUID
    project_id: UUID | None = None
    data: dict[str, Any]
