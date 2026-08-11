"""Typed, provider-neutral HTTP contracts for canonical media operations."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class MediaModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MediaTextRequest(MediaModel):
    subproject_id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=20_000)


class VideoStockRequest(MediaModel):
    subproject_id: str = Field(min_length=1, max_length=200)
    blueprint_id: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=1, max_length=20_000)
    width: int = Field(default=1920, ge=16, le=8192)
    height: int = Field(default=1080, ge=16, le=8192)
    duration_ms: int = Field(default=10_000, ge=100, le=3_600_000)
    output_format: Literal["mp4", "webm", "mov"] = "mp4"
    model_profile: str = Field(default="default", min_length=1, max_length=100)
    operation: Literal[
        "text-to-video", "image-to-video", "video-to-video", "extend", "restyle", "template-render"
    ] = "text-to-video"
    frame_rate: int = Field(default=30, ge=1, le=120)
    input_artifact_refs: tuple[str, ...] = Field(default=(), max_length=64)
    parameters: tuple[tuple[str, str], ...] = Field(default=(), max_length=64)


class SourceArtifactRequest(MediaModel):
    artifact_id: str = Field(min_length=1, max_length=200)
    stage: Literal["master", "revision", "platform_variant"]
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    payload: str = Field(min_length=1, max_length=5_000_000)
    provenance: tuple[str, ...] = Field(default=(), max_length=100)


class UniqualizeRequest(MediaModel):
    subproject_id: str = Field(min_length=1, max_length=200)
    source: SourceArtifactRequest
    account_ids: tuple[str, ...] = Field(min_length=1, max_length=1_000)


class StorageRefRequest(MediaModel):
    subproject_id: str = Field(min_length=1, max_length=200)
    storage_ref: str = Field(min_length=1, max_length=2_000)


class CleanupRequest(MediaModel):
    subproject_id: str = Field(min_length=1, max_length=200)
    storage_refs: tuple[str, ...] = Field(min_length=1, max_length=1_000)


class MediaDispatchResponse(MediaModel):
    operation_id: str
    route: str
    status: Literal["accepted", "completed", "unavailable"] = "accepted"
    workspace_id: str
    project_id: str
    subproject_id: str
    idempotency_key: str
    result: dict[str, Any] = Field(default_factory=dict)


class MediaOperationAttempt(MediaModel):
    attempt_id: str
    attempt_no: int
    status: Literal["running", "succeeded", "failed", "retry_wait", "cancelled", "unavailable"]
    started_at: str
    ended_at: str | None = None
    error_code: str | None = None
    error_summary: str | None = None


class MediaOperationItem(MediaModel):
    operation_id: str
    operation_type: str
    status: Literal["queued", "running", "retry_wait", "succeeded", "failed", "cancelled", "unavailable"]
    workspace_id: str
    project_id: str
    subproject_id: str
    idempotency_key: str
    provider: dict[str, str] | None = None
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    lineage: dict[str, Any] | None = None
    audit: dict[str, Any]
    attempts_count: int
    attempts: list[MediaOperationAttempt] = Field(default_factory=list)
    created_at: str
    updated_at: str
    completed_at: str | None = None


class MediaOperationsResponse(MediaModel):
    status: Literal["ready", "empty", "partial", "unavailable"]
    workspace_id: str
    project_id: str
    items: list[MediaOperationItem] = Field(default_factory=list)
    unavailable_reason: str | None = None
    freshness: dict[str, Any]
