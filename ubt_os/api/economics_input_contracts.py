"""Typed owner-only inputs for the canonical project economics sources."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ubt_os.api.money_contracts import CurrencyCode


class EconomicsInputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EconomicsPeriod(EconomicsInputModel):
    period_start: datetime
    period_end: datetime

    @model_validator(mode="after")
    def valid_period(self) -> "EconomicsPeriod":
        if self.period_start.tzinfo is None or self.period_end.tzinfo is None:
            raise ValueError("period timestamps require timezone")
        if self.period_end <= self.period_start:
            raise ValueError("period_end must be after period_start")
        return self


class ManualConversionInput(EconomicsPeriod):
    definition_id: UUID
    event_key: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,99}$")
    external_event_id: str = Field(min_length=1, max_length=300)
    source_key: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,79}$")
    status: Literal["pending", "qualified", "approved", "paid", "rejected", "cancelled", "reversed"]
    value_amount: Decimal | None = Field(default=None, ge=0)
    currency: CurrencyCode | None = None
    amount_scale: int = Field(default=6, ge=0, le=6)
    occurred_at: datetime
    supersedes_id: UUID | None = None
    source_reference: str | None = Field(default=None, max_length=500)
    correction_reason: str | None = Field(default=None, max_length=500)
    event_data: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_correction(self) -> "ManualConversionInput":
        if self.supersedes_id is not None and not self.correction_reason:
            raise ValueError("correction_reason is required for an append-only correction")
        if (self.value_amount is None) != (self.currency is None):
            raise ValueError("value_amount and currency must be supplied together")
        return self


class ManualPayoutInput(EconomicsPeriod):
    conversion_event_id: UUID
    amount: Decimal = Field(ge=0)
    currency: CurrencyCode
    amount_scale: int = Field(ge=0, le=6)
    event_kind: Literal["payment", "reversal", "adjustment"] = "payment"
    direction: Literal["credit", "debit"] = "credit"
    status: Literal["pending", "confirmed", "reversed"] = "confirmed"
    occurred_at: datetime
    supersedes_id: UUID | None = None
    source_reference: str | None = Field(default=None, max_length=500)
    correction_reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_correction(self) -> "ManualPayoutInput":
        if self.supersedes_id is not None and not self.correction_reason:
            raise ValueError("correction_reason is required for an append-only correction")
        if self.event_kind == "reversal" and self.supersedes_id is None:
            raise ValueError("reversal requires a predecessor")
        return self


class ManualCostInput(EconomicsPeriod):
    operation: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,79}$")
    units: Decimal = Field(gt=0)
    unit: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,39}$")
    amount: Decimal = Field(ge=0)
    currency: CurrencyCode
    amount_scale: int = Field(default=6, ge=0, le=6)
    status: Literal["estimated", "committed", "incurred", "credited", "voided"]
    event_kind: Literal["source", "adjustment"] = "source"
    source_event_id: UUID | None = None
    occurred_at: datetime
    source_reference: str | None = Field(default=None, max_length=500)
    correction_reason: str | None = Field(default=None, max_length=500)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_lineage(self) -> "ManualCostInput":
        if self.event_kind == "source" and self.source_event_id is not None:
            raise ValueError("source cost cannot reference a predecessor")
        if self.event_kind == "adjustment" and (self.source_event_id is None or not self.correction_reason):
            raise ValueError("adjustment requires source_event_id and correction_reason")
        return self


class ManualContentCostInput(EconomicsPeriod):
    entity_type: Literal["blueprint", "master", "revision", "platform_variant", "account_edition", "experiment"]
    entity_id: UUID
    event_kind: Literal["incurred", "adjustment"] = "incurred"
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
    currency: CurrencyCode
    amount_scale: int = Field(default=0, ge=0, le=18)
    occurred_at: datetime
    source_event_id: UUID | None = None
    source_reference: str | None = Field(default=None, max_length=500)
    correction_reason: str | None = Field(default=None, max_length=500)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_lineage(self) -> "ManualContentCostInput":
        if self.event_kind == "adjustment" and (self.source_event_id is None or not self.correction_reason):
            raise ValueError("adjustment requires source_event_id and correction_reason")
        if self.event_kind == "incurred" and self.source_event_id is not None:
            raise ValueError("incurred cost cannot reference a predecessor")
        return self


class EconomicsInputResponse(EconomicsInputModel):
    operation: Literal["conversion", "payout", "cost", "content_cost"]
    record: dict[str, Any]
    profit_center: dict[str, Any]
