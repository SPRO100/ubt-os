"""Pydantic request and response contracts for API v1."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorDetail(ApiModel):
    code: str
    message: str
    trace_id: str
    details: list[dict[str, Any]] | None = None


class ErrorResponse(ApiModel):
    error: ErrorDetail


class LiveResponse(ApiModel):
    status: Literal["ok"] = "ok"


class ReadinessResponse(ApiModel):
    status: Literal["ready", "degraded"]
    dependencies: dict[str, Literal["ok", "error"]]
    trace_id: str


class RolloutFlagsResponse(ApiModel):
    new_api: bool
    dashboard_bff: bool
    rls_enforced: bool
    encrypted_tokens_v2: bool
    tls_hsts: bool


class ApiInfoResponse(ApiModel):
    service: Literal["ubt-os-api"] = "ubt-os-api"
    api_version: Literal["v1"] = "v1"
    application_version: str
    legacy_compatibility: bool = True
    flags: RolloutFlagsResponse
    trace_id: str


class ChatHistoryItem(ApiModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20_000)


class OrchestratorChatRequest(ApiModel):
    vertical_id: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=10_000)
    history: list[ChatHistoryItem] = Field(default_factory=list, max_length=20)


class AgentSuggestion(ApiModel):
    agent: str
    description: str


class QuickLink(ApiModel):
    label: str
    url: str


class RunAction(ApiModel):
    vertical: str
    geo: str
    output: str
    count: int = Field(ge=1, le=10)
    path: str


class OrchestratorChatResponse(ApiModel):
    reply: str | None = None
    error: str | None = None
    vertical_id: str | None = None
    agent_suggestions: list[AgentSuggestion] = Field(default_factory=list)
    quick_links: list[QuickLink] = Field(default_factory=list)
    learnings_saved: list[str] = Field(default_factory=list)
    run_action: RunAction | None = None
