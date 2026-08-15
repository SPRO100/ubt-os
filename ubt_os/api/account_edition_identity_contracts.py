from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class IdentityModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AccountEditionBindingRequest(IdentityModel):
    account_edition_id: UUID
    expected_version: int | None = Field(default=None, ge=1)


class AccountEditionBindingItem(IdentityModel):
    binding_id: UUID
    workspace_id: UUID
    project_id: UUID
    account_id: UUID
    account_edition_id: UUID
    state: Literal["active", "unbound"]
    version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime
    provenance: Literal["account_edition_bindings"] = "account_edition_bindings"


class AccountEditionBindingResponse(IdentityModel):
    status: Literal["available", "unavailable", "empty", "partial"]
    workspace_id: UUID
    project_id: UUID
    account_id: UUID
    item: AccountEditionBindingItem | None = None
    reason: str | None = None
