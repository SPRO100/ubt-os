"""Typed, read-only project Profit Center contracts."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ubt_os.api.money_contracts import CurrencyCode


class ProfitCenterModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ProfitMoney(ProfitCenterModel):
    amount: int
    scale: int = Field(ge=0, le=18)
    currency: CurrencyCode
    source_count: int = Field(ge=0)


class ProfitSource(ProfitCenterModel):
    source_table: str
    source_ids: tuple[str, ...] = ()
    source_count: int = Field(ge=0)
    captured_at: datetime | None = None
    occurred_at: datetime | None = None
    freshness: Literal["fresh", "stale", "unknown"]
    completeness: Literal["complete", "partial", "unavailable"]
    reason: str | None = None


class ProfitMoneyBlock(ProfitCenterModel):
    status: Literal["ready", "empty", "partial", "unavailable"]
    amounts: tuple[ProfitMoney, ...] = ()
    provenance: tuple[ProfitSource, ...] = ()
    uncertainty: tuple[str, ...] = ()


class ProfitConversionBlock(ProfitCenterModel):
    status: Literal["ready", "empty", "partial", "unavailable"]
    total: int = Field(ge=0)
    attributed: int = Field(ge=0)
    attribution_unknown: int = Field(ge=0)
    pending: int = Field(ge=0)
    reversed: int = Field(ge=0)
    coverage: float | None = Field(default=None, ge=0, le=1)
    provenance: tuple[ProfitSource, ...] = ()
    uncertainty: tuple[str, ...] = ()


class ProfitRatio(ProfitCenterModel):
    status: Literal["available", "unavailable"]
    numerator: ProfitMoney | None = None
    denominator: ProfitMoney | None = None
    value: float | None = None
    uncertainty: tuple[str, ...] = ()


class ProjectProfitCenterResponse(ProfitCenterModel):
    status: Literal["ready", "empty", "partial", "unavailable"]
    workspace_id: UUID
    project_id: UUID
    period_start: datetime
    period_end: datetime
    revenue: ProfitMoneyBlock
    payouts: ProfitMoneyBlock
    costs: ProfitMoneyBlock
    content_costs: ProfitMoneyBlock
    profit: ProfitMoneyBlock
    conversions: ProfitConversionBlock
    roi: ProfitRatio
    roas: ProfitRatio
    provenance: tuple[ProfitSource, ...] = ()
    uncertainty: tuple[str, ...] = ()
    availability: dict[str, Literal["available", "partial", "unavailable"]] = Field(default_factory=dict)
    generated_at: datetime
    audit: dict[str, Any] = Field(default_factory=dict)
