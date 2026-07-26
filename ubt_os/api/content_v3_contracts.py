"""Типизированные контракты канонического Content 3.0 Phase 5."""
from __future__ import annotations

import math
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ContentModel(BaseModel):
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
            if len(item) > 300:
                raise ValueError("Payload list is too large")
            for child in item:
                walk(child, depth + 1)
        elif not isinstance(item, (str, int, float, bool, type(None))):
            raise ValueError("Payload value is invalid")
        elif isinstance(item, float) and not math.isfinite(item):
            raise ValueError("Payload number is invalid")
        elif isinstance(item, str) and len(item) > 50_000:
            raise ValueError("Payload string is too large")

    walk(value, 0)
    return value


class ReusePolicy(StrEnum):
    EXACT_REUSE_ALLOWED = "EXACT_REUSE_ALLOWED"
    PLATFORM_ADAPTATION_REQUIRED = "PLATFORM_ADAPTATION_REQUIRED"
    ACCOUNT_EDITION_REQUIRED = "ACCOUNT_EDITION_REQUIRED"
    FULL_UNIQUE_REQUIRED = "FULL_UNIQUE_REQUIRED"


class ClaimType(StrEnum):
    PRICE = "PRICE"
    TERM = "TERM"
    DISTANCE = "DISTANCE"
    FEATURE = "FEATURE"
    RESULT = "RESULT"
    INCOME = "INCOME"
    TESTIMONIAL = "TESTIMONIAL"
    CUSTOMER_COUNT = "CUSTOMER_COUNT"
    GUARANTEE = "GUARANTEE"
    MEDICAL = "MEDICAL"
    FINANCIAL = "FINANCIAL"
    OTHER = "OTHER"


class BrandProfileRequest(ContentModel):
    profile_key: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,79}$")
    name: str = Field(min_length=1, max_length=200)
    brand_rules: dict[str, Any]
    tone_of_voice: dict[str, Any]
    status: Literal["active", "retired"] = "active"
    supersedes_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("brand_rules", "tone_of_voice")
    @classmethod
    def validate_json(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)


class PersonaProfileRequest(ContentModel):
    profile_key: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,79}$")
    name: str = Field(min_length=1, max_length=200)
    persona_rules: dict[str, Any]
    tone_of_voice: dict[str, Any]
    is_virtual: bool = False
    fictional_experience_allowed: bool = False
    required_disclosures: list[str] = Field(default_factory=list, max_length=20)
    status: Literal["active", "retired"] = "active"
    supersedes_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("persona_rules", "tone_of_voice")
    @classmethod
    def validate_json(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)

    @field_validator("required_disclosures")
    @classmethod
    def normalize_disclosures(cls, value: list[str]) -> list[str]:
        result = [item.strip() for item in value]
        if any(not item or len(item) > 2000 for item in result):
            raise ValueError("Persona disclosure is invalid")
        return result

    @model_validator(mode="after")
    def validate_virtual_persona(self) -> PersonaProfileRequest:
        if self.fictional_experience_allowed and not self.is_virtual:
            raise ValueError("Fictional experience requires a virtual persona")
        return self


class ClaimRequest(ContentModel):
    claim_type: ClaimType
    claim_text: str = Field(min_length=1, max_length=10_000)
    risk_level: Literal["low", "medium", "high", "critical"]
    required_disclosure: str | None = Field(default=None, max_length=2000)
    replacement_wording: str | None = Field(default=None, max_length=5000)
    allowed_scopes: list[
        Literal[
            "PROJECT",
            "MARKET",
            "CAMPAIGN",
            "PLATFORM",
            "GEO",
            "SOURCE",
            "ACCOUNT",
        ]
    ] = Field(min_length=1, max_length=20)
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    status: Literal["active", "retired", "rejected"] = "active"

    @field_validator("claim_text", "required_disclosure", "replacement_wording")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @model_validator(mode="after")
    def validate_period(self) -> ClaimRequest:
        if self.valid_from and self.valid_until and self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")
        return self


class ClaimEvidenceRequest(ContentModel):
    source_type: Literal[
        "official_api",
        "official_page",
        "contract",
        "user_document",
        "experiment",
        "internal_metric",
        "other",
    ]
    source_reference: str = Field(min_length=1, max_length=2000)
    title: str = Field(min_length=1, max_length=300)
    evidence_summary: str = Field(min_length=1, max_length=20_000)
    content_hash: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{32}([0-9a-f]{32})?$",
    )
    metadata: dict[str, Any] = Field(default_factory=dict)
    valid_from: datetime | None = None
    expires_at: datetime | None = None
    status: Literal["accepted", "rejected", "expired"] = "accepted"

    @field_validator("source_reference", "title", "evidence_summary")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)

    @model_validator(mode="after")
    def validate_period(self) -> ClaimEvidenceRequest:
        if self.valid_from and self.expires_at and self.expires_at <= self.valid_from:
            raise ValueError("expires_at must be after valid_from")
        return self


class ContentBlueprintRequest(ContentModel):
    campaign_id: UUID | None = None
    offer_id: UUID | None = None
    brand_profile_id: UUID | None = None
    persona_profile_id: UUID | None = None
    business_objective: str = Field(min_length=1, max_length=2000)
    audience: dict[str, Any]
    angle: str = Field(min_length=1, max_length=1000)
    hook_hypothesis: str = Field(min_length=1, max_length=2000)
    claim_ids: list[UUID] = Field(default_factory=list, max_length=100)
    cta: str = Field(min_length=1, max_length=2000)
    target_platforms: list[
        str
    ] = Field(min_length=1, max_length=20)
    language: str = Field(pattern=r"^[A-Za-z]{2,3}([_-][A-Za-z0-9]{2,8})?$|^und$")
    geo: str = Field(pattern=r"^[A-Za-z0-9_-]{2,20}$")
    format: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,99}$")
    experiment_definition: dict[str, Any] = Field(default_factory=dict)
    expected_cost_minor: int = Field(default=0, ge=0)
    cost_currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")

    @field_validator(
        "business_objective",
        "angle",
        "hook_hypothesis",
        "cta",
    )
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("target_platforms")
    @classmethod
    def validate_platforms(cls, value: list[str]) -> list[str]:
        normalized = [item.strip().lower() for item in value]
        if any(
            not item
            or len(item) > 40
            or not item[0].isalpha()
            for item in normalized
        ):
            raise ValueError("Target platform is invalid")
        return normalized

    @field_validator("audience", "experiment_definition")
    @classmethod
    def validate_json(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)


class MasterCreativeRequest(ContentModel):
    blueprint_id: UUID
    title: str = Field(min_length=1, max_length=300)
    content_kind: Literal["text", "image", "video", "carousel", "audio", "mixed"]
    reuse_policy: ReusePolicy
    status: Literal["active", "archived"] = "active"

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return value.strip()


class CreativeRevisionRequest(ContentModel):
    script: str | None = Field(default=None, max_length=100_000)
    copy_text: str | None = Field(default=None, max_length=100_000)
    media_references: list[str] = Field(default_factory=list, max_length=200)
    destination_link: str | None = Field(
        default=None,
        max_length=2000,
        pattern=r"^https://",
    )
    brand_profile_id: UUID | None = None
    persona_profile_id: UUID | None = None
    claim_ids: list[UUID] = Field(default_factory=list, max_length=100)
    generation_lineage: dict[str, Any]
    generation_cost_minor: int = Field(default=0, ge=0)
    cost_currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")

    @field_validator("script", "copy_text")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("media_references")
    @classmethod
    def validate_media(cls, value: list[str]) -> list[str]:
        normalized = [item.strip() for item in value]
        if any(not item or len(item) > 2000 for item in normalized):
            raise ValueError("Media reference is invalid")
        return normalized

    @field_validator("generation_lineage")
    @classmethod
    def validate_lineage(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)

    @model_validator(mode="after")
    def validate_content(self) -> CreativeRevisionRequest:
        if not self.script and not self.copy_text and not self.media_references:
            raise ValueError("Revision content cannot be empty")
        return self


class PlatformVariantRequest(ContentModel):
    platform: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,39}$")
    duration_seconds: int | None = Field(default=None, ge=1, le=7200)
    aspect_ratio: str | None = Field(
        default=None,
        pattern=r"^[1-9][0-9]{0,3}:[1-9][0-9]{0,3}$",
    )
    safe_zones: dict[str, Any] = Field(default_factory=dict)
    caption: str | None = Field(default=None, max_length=20_000)
    thumbnail_reference: str | None = Field(default=None, max_length=2000)
    cta: str | None = Field(default=None, max_length=2000)
    disclosure: str | None = Field(default=None, max_length=10_000)
    platform_constraints: dict[str, Any] = Field(default_factory=dict)

    @field_validator("safe_zones", "platform_constraints")
    @classmethod
    def validate_json(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)


EditionElement = Literal[
    "hook",
    "opening_frames",
    "scene_order",
    "b_roll",
    "voiceover",
    "persona",
    "caption",
    "cta",
    "thumbnail",
    "pacing",
    "audio",
    "target_segment",
]


class AccountEditionRequest(ContentModel):
    account_reference: str = Field(min_length=1, max_length=300)
    changed_elements: list[EditionElement] = Field(default_factory=list, max_length=12)
    edition_payload: dict[str, Any]
    similarity_score: float = Field(ge=0, le=1)
    technical_only: bool = False
    target_segment: str | None = Field(default=None, max_length=500)

    @field_validator("account_reference")
    @classmethod
    def normalize_account(cls, value: str) -> str:
        return value.strip()

    @field_validator("edition_payload")
    @classmethod
    def validate_payload(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)

    @model_validator(mode="after")
    def reject_technical_bypass(self) -> AccountEditionRequest:
        if self.technical_only:
            raise ValueError("Technical-only uniqueness is prohibited")
        declared = {str(element) for element in self.changed_elements}
        if len(declared) != len(self.changed_elements):
            raise ValueError("Edition changes must be unique")
        missing = declared - set(self.edition_payload)
        if missing:
            raise ValueError("Declared edition changes are missing from payload")
        return self


class ExperimentRequest(ContentModel):
    blueprint_id: UUID | None = None
    master_creative_id: UUID
    name: str = Field(min_length=1, max_length=300)
    hypothesis: str = Field(min_length=1, max_length=10_000)
    control_payload: dict[str, Any]
    primary_variable: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,99}$")
    kpi: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,99}$")
    minimum_sample: int = Field(gt=0)
    decision_window_hours: int = Field(ge=1, le=8760)
    stop_conditions: dict[str, Any]
    budget_minor: int = Field(ge=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    status: Literal["draft", "active", "stopped", "completed"] = "draft"

    @field_validator("name", "hypothesis")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("control_payload", "stop_conditions")
    @classmethod
    def validate_json(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)

    @model_validator(mode="after")
    def validate_control(self) -> ExperimentRequest:
        if self.primary_variable not in self.control_payload:
            raise ValueError("Control payload lacks primary variable")
        return self


class ExperimentVariantRequest(ContentModel):
    label: str = Field(min_length=1, max_length=100)
    variant_payload: dict[str, Any]
    changed_variable: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,99}$")

    @field_validator("label")
    @classmethod
    def normalize_label(cls, value: str) -> str:
        return value.strip()

    @field_validator("variant_payload")
    @classmethod
    def validate_payload(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)


class ExperimentResultRequest(ContentModel):
    sample_size: int = Field(ge=0)
    social_metrics: dict[str, Any]
    conversion_metrics: dict[str, Any]
    cost_minor: int = Field(ge=0)
    critical_anomaly: bool = False
    explicit_human_decision: bool = False
    conclusion: str = Field(min_length=1, max_length=20_000)
    decision: str = Field(min_length=1, max_length=2000)
    result: dict[str, Any]

    @field_validator("social_metrics", "conversion_metrics", "result")
    @classmethod
    def validate_json(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)

    @field_validator("conclusion", "decision")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return value.strip()


class ContentCostRequest(ContentModel):
    entity_type: Literal[
        "blueprint",
        "master",
        "revision",
        "platform_variant",
        "account_edition",
        "experiment",
    ]
    entity_id: UUID
    event_kind: Literal["incurred", "allocated", "adjustment"]
    component: Literal[
        "research",
        "copy_generation",
        "image_generation",
        "video_generation",
        "tts",
        "rendering",
        "adaptation",
        "human_review",
        "other",
    ]
    provider: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=100)
    quantity: float = Field(default=1, gt=0)
    unit: str = Field(default="operation", pattern=r"^[a-z][a-z0-9_.-]{1,39}$")
    amount_minor: int = Field(ge=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    source_event_id: UUID | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _safe_json(value)

    @model_validator(mode="after")
    def validate_allocation(self) -> ContentCostRequest:
        if (self.event_kind == "allocated") != (self.source_event_id is not None):
            raise ValueError("Allocated cost requires one source event")
        return self


class ContentResourceResponse(ContentModel):
    resource_type: str
    resource_id: UUID
    workspace_id: UUID
    project_id: UUID
    data: dict[str, Any]


class ContentLineageResponse(ContentModel):
    master: dict[str, Any]
    blueprint: dict[str, Any]
    revisions: list[dict[str, Any]]
    platform_variants: list[dict[str, Any]]
    account_editions: list[dict[str, Any]]
    cost_events: list[dict[str, Any]]
