"""Provider-neutral Content Production Core (R3).

The module models the repository-only content factory.  It deliberately has
no network, database, scheduler, or vendor SDK dependency.  Runtime adapters
can implement the ports without changing lineage, policy, idempotency, or
evidence semantics.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol

from ubt_os.api.money_contracts import Money


class ContentErrorCode(StrEnum):
    INVALID_BLUEPRINT = "invalid_blueprint"
    POLICY_PROHIBITED = "policy_prohibited"
    UNSUPPORTED_CLAIM = "unsupported_claim"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    MODERATION_REJECTED = "moderation_rejected"
    ARTIFACT_INVALID = "artifact_invalid"
    DUPLICATE_JOB = "duplicate_job"
    UNKNOWN_PROVIDER = "unknown_provider"


class ContentProductionError(ValueError):
    """Safe, normalized failure with no provider body or credential leakage."""

    def __init__(self, code: ContentErrorCode, message: str, *, retryable: bool = False) -> None:
        if not message.strip() or len(message) > 500:
            raise ValueError("content error message is invalid")
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class LineageStage(StrEnum):
    BLUEPRINT = "blueprint"
    MASTER = "master"
    REVISION = "revision"
    PLATFORM_VARIANT = "platform_variant"
    ACCOUNT_EDITION = "account_edition"


class ModerationStatus(StrEnum):
    NOT_REQUESTED = "not_requested"
    PENDING = "pending"
    PASSED = "passed"
    REJECTED = "rejected"
    NEEDS_REVIEW = "needs_review"
    UNKNOWN = "unknown"


class ContentJobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED_RETRYABLE = "failed_retryable"
    FAILED_TERMINAL = "failed_terminal"


@dataclass(frozen=True, slots=True)
class Claim:
    text: str
    evidence_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.text.strip() or len(self.text) > 500:
            raise ValueError("claim text is invalid")
        if any(not ref.strip() for ref in self.evidence_refs):
            raise ValueError("claim evidence reference is invalid")


@dataclass(frozen=True, slots=True)
class ContentBlueprint:
    blueprint_id: str
    workspace_id: str
    project_id: str
    subproject_id: str
    title: str
    brief: str
    claims: tuple[Claim, ...] = ()
    platform: str = "generic"
    account_ids: tuple[str, ...] = ()
    policy_version: str = "policy-1"
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (self.blueprint_id, self.workspace_id, self.project_id, self.subproject_id)):
            raise ValueError("workspace, project, subproject and blueprint IDs are required")
        if not self.title.strip() or not self.brief.strip():
            raise ValueError("blueprint title and brief are required")
        if len(self.brief) > 20_000 or len(self.account_ids) > 1_000:
            raise ValueError("blueprint bounds exceeded")
        if len(set(self.account_ids)) != len(self.account_ids) or any(not item.strip() for item in self.account_ids):
            raise ValueError("account IDs must be unique and non-empty")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")


@dataclass(frozen=True, slots=True)
class ContentArtifact:
    artifact_id: str
    stage: LineageStage
    parent_id: str | None
    workspace_id: str
    project_id: str
    subproject_id: str
    content_hash: str
    payload: str
    claims: tuple[Claim, ...]
    provenance: tuple[str, ...]
    moderation: ModerationStatus = ModerationStatus.NOT_REQUESTED
    platform: str | None = None
    account_id: str | None = None
    changed_variables: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.artifact_id.strip() or not self.payload:
            raise ValueError("artifact identity and payload are required")
        if self.content_hash != hashlib.sha256(self.payload.encode()).hexdigest():
            raise ValueError("artifact content hash does not match payload")


class ExperimentState(StrEnum):
    DRAFT = "draft"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class ContentExperiment:
    experiment_id: str
    workspace_id: str
    project_id: str
    hypothesis: str
    variable: str
    variant_ids: tuple[str, ...]
    state: ExperimentState = ExperimentState.DRAFT

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (self.experiment_id, self.workspace_id, self.project_id, self.hypothesis, self.variable)):
            raise ValueError("experiment identifiers, hypothesis and variable are required")
        if len(self.variant_ids) < 2 or len(set(self.variant_ids)) != len(self.variant_ids):
            raise ValueError("an experiment requires at least two unique variants")


@dataclass(frozen=True, slots=True)
class VideoGenerationRequest:
    job_id: str
    workspace_id: str
    project_id: str
    blueprint_id: str
    prompt: str
    width: int
    height: int
    duration_ms: int
    output_format: str = "mp4"
    model_profile: str = "default"
    max_cost: Money | None = None

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (self.job_id, self.workspace_id, self.project_id, self.blueprint_id, self.prompt)):
            raise ValueError("video request identifiers and prompt are required")
        if not 16 <= self.width <= 8_192 or not 16 <= self.height <= 8_192:
            raise ValueError("video dimensions are outside the Core bounds")
        if not 100 <= self.duration_ms <= 3_600_000:
            raise ValueError("video duration is outside the Core bounds")
        if self.output_format not in {"mp4", "webm", "mov"}:
            raise ValueError("video format is unsupported")


@dataclass(frozen=True, slots=True)
class VideoProviderObservation:
    provider_key: str
    model_profile: str
    queue_ms: int
    generation_ms: int
    download_ms: int
    total_ms: int
    requested_duration_ms: int
    delivered_duration_ms: int
    requested_format: str
    delivered_format: str
    estimated_cost: Money | None
    final_cost: Money | None
    moderation: ModerationStatus
    quality_score: int | None = None

    def __post_init__(self) -> None:
        if min(self.queue_ms, self.generation_ms, self.download_ms, self.total_ms) < 0:
            raise ValueError("latencies cannot be negative")
        if not 0 <= (self.quality_score if self.quality_score is not None else 0) <= 100:
            raise ValueError("quality score must be 0..100")
        if self.delivered_duration_ms > self.requested_duration_ms:
            raise ValueError("delivered duration cannot exceed requested duration")
        if self.requested_format not in {"mp4", "webm", "mov"} or self.delivered_format not in {"mp4", "webm", "mov"}:
            raise ValueError("video observation format is unsupported")


@dataclass(frozen=True, slots=True)
class VideoGenerationResult:
    provider_job_id: str
    artifact_payload: str
    observation: VideoProviderObservation


class VideoGenerationProvider(Protocol):
    """Neutral port implemented by each separately registered adapter."""

    provider_key: str

    def create_job(self, request: VideoGenerationRequest, idempotency_key: str) -> VideoGenerationResult: ...

    def get_status(self, provider_job_id: str) -> str: ...

    def poll(self, provider_job_id: str) -> VideoProviderObservation: ...

    def normalize_webhook(self, headers: dict[str, str], body: bytes) -> VideoProviderObservation: ...

    def fetch_result(self, provider_job_id: str) -> VideoGenerationResult: ...


class ContentTextProvider(Protocol):
    provider_key: str

    def generate(self, brief: str, *, idempotency_key: str) -> str: ...


class ContentImageProvider(Protocol):
    provider_key: str

    def generate(self, prompt: str, *, idempotency_key: str) -> str: ...


class ContentTTSProvider(Protocol):
    provider_key: str

    def generate(self, text: str, *, idempotency_key: str) -> str: ...


class ContentCaptionProvider(Protocol):
    provider_key: str

    def generate(self, text: str, *, idempotency_key: str) -> str: ...


class ContentStoragePort(Protocol):
    def put(self, artifact_id: str, payload: str, *, content_hash: str) -> str: ...

    def delete(self, storage_ref: str) -> None: ...


@dataclass(frozen=True, slots=True)
class ContentPolicy:
    prohibited_terms: tuple[str, ...] = ()
    require_claim_evidence: bool = True

    def validate(self, blueprint: ContentBlueprint) -> None:
        lowered = (blueprint.brief + " " + " ".join(claim.text for claim in blueprint.claims)).casefold()
        for term in self.prohibited_terms:
            if term.casefold() in lowered:
                raise ContentProductionError(ContentErrorCode.POLICY_PROHIBITED, "blueprint contains a prohibited claim")
        if self.require_claim_evidence:
            for claim in blueprint.claims:
                if not claim.evidence_refs:
                    raise ContentProductionError(ContentErrorCode.UNSUPPORTED_CLAIM, "claim lacks evidence")


@dataclass(frozen=True, slots=True)
class ContentJob:
    job_id: str
    idempotency_key: str
    state: ContentJobState
    attempts: int = 0
    error_code: ContentErrorCode | None = None
    error_message: str | None = None
    artifact_ids: tuple[str, ...] = ()
    cost_events: tuple[Money, ...] = ()
    scope_key: str = ""
    request_fingerprint: str = ""


class FakeProviderRegistry:
    """Explicit test-only registry; free text never selects an implementation."""

    def __init__(self, *, text: ContentTextProvider, video: VideoGenerationProvider) -> None:
        self._text = {text.provider_key: text}
        self._video = {video.provider_key: video}

    def text(self, key: str) -> ContentTextProvider:
        try:
            return self._text[key]
        except KeyError:
            raise ContentProductionError(ContentErrorCode.UNKNOWN_PROVIDER, "text provider is not allowlisted") from None

    def video(self, key: str) -> VideoGenerationProvider:
        try:
            return self._video[key]
        except KeyError:
            raise ContentProductionError(ContentErrorCode.UNKNOWN_PROVIDER, "video provider is not allowlisted") from None


class InMemoryContentStorage:
    """Test-only storage adapter; it is never used as runtime evidence."""

    def __init__(self) -> None:
        self.objects: dict[str, str] = {}

    def put(self, artifact_id: str, payload: str, *, content_hash: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,200}", artifact_id):
            raise ContentProductionError(ContentErrorCode.ARTIFACT_INVALID, "artifact key is invalid")
        if hashlib.sha256(payload.encode()).hexdigest() != content_hash:
            raise ContentProductionError(ContentErrorCode.ARTIFACT_INVALID, "artifact checksum is invalid")
        if self.objects.get(artifact_id) not in (None, payload):
            raise ContentProductionError(ContentErrorCode.ARTIFACT_INVALID, "artifact key already contains different content")
        self.objects[artifact_id] = payload
        return f"memory://content/{artifact_id}/{content_hash}"

    def delete(self, storage_ref: str) -> None:
        artifact_id = storage_ref.rsplit("/", 2)[-2]
        self.objects.pop(artifact_id, None)


class DeterministicTextProvider:
    provider_key = "test.text"

    def __init__(self, *, fail_attempts: int = 0) -> None:
        self.fail_attempts = fail_attempts
        self.calls = 0

    def generate(self, brief: str, *, idempotency_key: str) -> str:
        self.calls += 1
        if self.calls <= self.fail_attempts:
            raise ContentProductionError(ContentErrorCode.PROVIDER_UNAVAILABLE, "text provider unavailable", retryable=True)
        return f"MASTER:{idempotency_key}:{brief.strip()}"


class DeterministicVideoProvider:
    provider_key = "test.video"

    def __init__(self, *, fail_attempts: int = 0) -> None:
        self.fail_attempts = fail_attempts
        self.calls = 0

    def create_job(self, request: VideoGenerationRequest, idempotency_key: str) -> VideoGenerationResult:
        self.calls += 1
        if self.calls <= self.fail_attempts:
            raise ContentProductionError(ContentErrorCode.PROVIDER_UNAVAILABLE, "video provider unavailable", retryable=True)
        payload = f"VIDEO:{idempotency_key}:{request.prompt}:{request.output_format}"
        observation = VideoProviderObservation(
            provider_key=self.provider_key,
            model_profile=request.model_profile,
            queue_ms=2,
            generation_ms=5,
            download_ms=1,
            total_ms=8,
            requested_duration_ms=request.duration_ms,
            delivered_duration_ms=request.duration_ms,
            requested_format=request.output_format,
            delivered_format=request.output_format,
            estimated_cost=request.max_cost,
            final_cost=request.max_cost,
            moderation=ModerationStatus.PASSED,
            quality_score=80,
        )
        return VideoGenerationResult("remote-test-job-" + idempotency_key, payload, observation)

    def get_status(self, provider_job_id: str) -> str:
        return "succeeded"

    def poll(self, provider_job_id: str) -> VideoProviderObservation:
        return self.create_job(
            VideoGenerationRequest("poll", "workspace", "project", "blueprint", provider_job_id, 16, 16, 100),
            provider_job_id,
        ).observation

    def normalize_webhook(self, headers: dict[str, str], body: bytes) -> VideoProviderObservation:
        if not headers or not body:
            raise ContentProductionError(ContentErrorCode.ARTIFACT_INVALID, "webhook observation is empty")
        return self.poll(body.decode(errors="ignore")[:100])

    def fetch_result(self, provider_job_id: str) -> VideoGenerationResult:
        return self.create_job(
            VideoGenerationRequest("fetch", "workspace", "project", "blueprint", provider_job_id, 16, 16, 100),
            provider_job_id,
        )


class ContentProductionPipeline:
    """Durable-in-process job ledger for deterministic Core tests and adapters."""

    def __init__(self, registry: FakeProviderRegistry, *, policy: ContentPolicy | None = None) -> None:
        self.registry = registry
        self.policy = policy or ContentPolicy()
        self.jobs: dict[str, ContentJob] = {}
        self.artifacts: dict[str, ContentArtifact] = {}
        self.experiments: dict[str, ContentExperiment] = {}
        self.video_results: dict[str, VideoGenerationResult] = {}
        self.max_attempts = 3

    @staticmethod
    def _scope_key(blueprint: ContentBlueprint, idempotency_key: str) -> str:
        return f"{blueprint.workspace_id}:{blueprint.project_id}:{blueprint.subproject_id}:{blueprint.blueprint_id}:{idempotency_key}"

    @staticmethod
    def _fingerprint(blueprint: ContentBlueprint) -> str:
        claims = [(claim.text, claim.evidence_refs) for claim in blueprint.claims]
        return hashlib.sha256(json.dumps([blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, blueprint.blueprint_id, blueprint.brief, claims], sort_keys=True, default=str).encode()).hexdigest()

    @staticmethod
    def _artifact_id(stage: LineageStage, parent: str, suffix: str = "") -> str:
        return hashlib.sha256(f"{stage}:{parent}:{suffix}".encode()).hexdigest()[:24]

    @staticmethod
    def _hash_payload(payload: str) -> str:
        return hashlib.sha256(payload.encode()).hexdigest()

    def produce(self, blueprint: ContentBlueprint, *, idempotency_key: str, text_provider: str = "test.text") -> ContentJob:
        if not idempotency_key.strip():
            raise ContentProductionError(ContentErrorCode.INVALID_BLUEPRINT, "idempotency key is required")
        scope_key = self._scope_key(blueprint, idempotency_key)
        fingerprint = self._fingerprint(blueprint)
        existing = self.jobs.get(scope_key)
        if existing is not None:
            return existing
        job = ContentJob(idempotency_key, idempotency_key, ContentJobState.RUNNING, attempts=1, scope_key=scope_key, request_fingerprint=fingerprint)
        self.jobs[scope_key] = job
        try:
            self.policy.validate(blueprint)
            provider = self.registry.text(text_provider)
            master_payload = provider.generate(blueprint.brief, idempotency_key=idempotency_key)
            scope = f"{blueprint.workspace_id}:{blueprint.project_id}:{blueprint.subproject_id}:{blueprint.blueprint_id}"
            blueprint_id = self._artifact_id(LineageStage.BLUEPRINT, scope)
            master_id = self._artifact_id(LineageStage.MASTER, blueprint_id)
            self.artifacts[blueprint_id] = ContentArtifact(blueprint_id, LineageStage.BLUEPRINT, None, blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, self._hash_payload(blueprint.brief), blueprint.brief, blueprint.claims, (blueprint.blueprint_id,))
            self.artifacts[master_id] = ContentArtifact(master_id, LineageStage.MASTER, blueprint_id, blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, self._hash_payload(master_payload), master_payload, blueprint.claims, (blueprint.blueprint_id, provider.provider_key))
            revision_id = self._artifact_id(LineageStage.REVISION, master_id)
            revision_payload = master_payload + "\nREVISION:policy-checked"
            self.artifacts[revision_id] = ContentArtifact(revision_id, LineageStage.REVISION, master_id, blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, self._hash_payload(revision_payload), revision_payload, blueprint.claims, (master_id,))
            variant_id = self._artifact_id(LineageStage.PLATFORM_VARIANT, revision_id, blueprint.platform)
            variant_payload = revision_payload + f"\nPLATFORM:{blueprint.platform}"
            self.artifacts[variant_id] = ContentArtifact(variant_id, LineageStage.PLATFORM_VARIANT, revision_id, blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, self._hash_payload(variant_payload), variant_payload, blueprint.claims, (revision_id,), platform=blueprint.platform)
            edition_ids: list[str] = []
            for account_id in blueprint.account_ids:
                edition_id = self._artifact_id(LineageStage.ACCOUNT_EDITION, variant_id, account_id)
                edition_payload = variant_payload + f"\nACCOUNT:{account_id}"
                self.artifacts[edition_id] = ContentArtifact(edition_id, LineageStage.ACCOUNT_EDITION, variant_id, blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, self._hash_payload(edition_payload), edition_payload, blueprint.claims, (variant_id,), platform=blueprint.platform, account_id=account_id)
                edition_ids.append(edition_id)
            ids = (blueprint_id, master_id, revision_id, variant_id, *edition_ids)
            job = ContentJob(job.job_id, job.idempotency_key, ContentJobState.SUCCEEDED, attempts=1, artifact_ids=ids, scope_key=scope_key, request_fingerprint=fingerprint)
            self.jobs[scope_key] = job
            return job
        except ContentProductionError as exc:
            state = ContentJobState.FAILED_RETRYABLE if exc.retryable else ContentJobState.FAILED_TERMINAL
            job = ContentJob(job.job_id, job.idempotency_key, state, attempts=1, error_code=exc.code, error_message=str(exc), scope_key=scope_key, request_fingerprint=fingerprint)
            self.jobs[scope_key] = job
            return job
        except Exception:
            job = ContentJob(job.job_id, job.idempotency_key, ContentJobState.FAILED_RETRYABLE, attempts=1, error_code=ContentErrorCode.PROVIDER_UNAVAILABLE, error_message="provider execution failed", scope_key=scope_key, request_fingerprint=fingerprint)
            self.jobs[scope_key] = job
            return job

    def retry(self, blueprint: ContentBlueprint, *, idempotency_key: str, text_provider: str = "test.text") -> ContentJob:
        scope_key = self._scope_key(blueprint, idempotency_key)
        prior = self.jobs.get(scope_key)
        if prior is None or prior.state is not ContentJobState.FAILED_RETRYABLE:
            raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "job is not retryable")
        if prior.request_fingerprint != self._fingerprint(blueprint):
            raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "retry request does not match original scope")
        if prior.attempts >= self.max_attempts:
            raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "retry limit reached")
        self.jobs.pop(scope_key)
        result = self.produce(blueprint, idempotency_key=idempotency_key, text_provider=text_provider)
        updated = ContentJob(result.job_id, result.idempotency_key, result.state, attempts=prior.attempts + 1, error_code=result.error_code, error_message=result.error_message, artifact_ids=result.artifact_ids, cost_events=result.cost_events, scope_key=scope_key, request_fingerprint=prior.request_fingerprint)
        self.jobs[scope_key] = updated
        return updated

    def generate_video(
        self,
        blueprint: ContentBlueprint,
        request: VideoGenerationRequest,
        *,
        idempotency_key: str,
        video_provider: str = "test.video",
    ) -> VideoGenerationResult:
        """Call a typed video port; no provider class can be selected by free text."""
        self.policy.validate(blueprint)
        if (request.workspace_id, request.project_id, request.blueprint_id) != (blueprint.workspace_id, blueprint.project_id, blueprint.blueprint_id):
            raise ContentProductionError(ContentErrorCode.INVALID_BLUEPRINT, "video request scope does not match blueprint")
        key = f"video:{self._scope_key(blueprint, idempotency_key)}"
        if key in self.jobs and self.jobs[key].state is ContentJobState.SUCCEEDED:
            return self.video_results[key]
        provider = self.registry.video(video_provider)
        self.jobs[key] = ContentJob(key, idempotency_key, ContentJobState.RUNNING, attempts=1, scope_key=key, request_fingerprint=self._fingerprint(blueprint))
        try:
            result = provider.create_job(request, idempotency_key)
            if result.observation.moderation is not ModerationStatus.PASSED:
                raise ContentProductionError(ContentErrorCode.MODERATION_REJECTED, "video moderation did not pass")
            artifact_id = self._artifact_id(LineageStage.REVISION, blueprint.blueprint_id, "video:" + idempotency_key)
            artifact = ContentArtifact(artifact_id, LineageStage.REVISION, None, blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, self._hash_payload(result.artifact_payload), result.artifact_payload, blueprint.claims, (blueprint.blueprint_id, provider.provider_key), platform=blueprint.platform)
            self.artifacts[artifact_id] = artifact
            self.jobs[key] = ContentJob(key, idempotency_key, ContentJobState.SUCCEEDED, attempts=1, artifact_ids=(artifact_id,), cost_events=tuple(item for item in (result.observation.final_cost,) if item is not None))
            self.video_results[key] = result
            return result
        except ContentProductionError as exc:
            self.jobs[key] = ContentJob(key, idempotency_key, ContentJobState.FAILED_RETRYABLE if exc.retryable else ContentJobState.FAILED_TERMINAL, attempts=1, error_code=exc.code, error_message=str(exc), scope_key=key, request_fingerprint=self._fingerprint(blueprint))
            raise
        except Exception:
            self.jobs[key] = ContentJob(key, idempotency_key, ContentJobState.FAILED_RETRYABLE, attempts=1, error_code=ContentErrorCode.PROVIDER_UNAVAILABLE, error_message="provider execution failed", scope_key=key, request_fingerprint=self._fingerprint(blueprint))
            raise ContentProductionError(ContentErrorCode.PROVIDER_UNAVAILABLE, "provider execution failed", retryable=True) from None

    def create_experiment(self, experiment: ContentExperiment) -> ContentExperiment:
        if experiment.experiment_id in self.experiments:
            return self.experiments[experiment.experiment_id]
        self.experiments[experiment.experiment_id] = experiment
        return experiment

    def lineage(self, job: ContentJob) -> tuple[ContentArtifact, ...]:
        return tuple(self.artifacts[item] for item in job.artifact_ids)


def serialize_observation(observation: VideoProviderObservation) -> str:
    """Stable, provider-neutral form for audit/event storage."""
    return json.dumps({"provider_key": observation.provider_key, "model_profile": observation.model_profile, "queue_ms": observation.queue_ms, "generation_ms": observation.generation_ms, "download_ms": observation.download_ms, "total_ms": observation.total_ms, "requested_duration_ms": observation.requested_duration_ms, "delivered_duration_ms": observation.delivered_duration_ms, "requested_format": observation.requested_format, "delivered_format": observation.delivered_format, "estimated_cost": observation.estimated_cost.model_dump() if observation.estimated_cost else None, "final_cost": observation.final_cost.model_dump() if observation.final_cost else None, "moderation": observation.moderation, "quality_score": observation.quality_score}, sort_keys=True)
