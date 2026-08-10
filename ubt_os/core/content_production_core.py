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
    business_objective: str = ""
    audience: str = ""
    angle: str = ""
    hook_hypothesis: str = ""
    offer: str = ""
    cta: str = ""
    languages: tuple[str, ...] = ()
    geos: tuple[str, ...] = ()
    formats: tuple[str, ...] = ()
    expected_cost: Money | None = None
    experiment_id: str | None = None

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
    revision_number: int = 1
    script_ref: str | None = None
    copy_ref: str | None = None
    media_refs: tuple[str, ...] = ()
    voice: str | None = None
    persona: str | None = None
    claim_refs: tuple[str, ...] = ()
    compliance_status: str = "not_checked"
    generation_provider: str | None = None
    cost: Money | None = None
    similarity_score: int | None = None

    def __post_init__(self) -> None:
        if not self.artifact_id.strip() or not self.payload or len(self.payload.encode()) > 5_000_000:
            raise ValueError("artifact identity and payload are required")
        if self.content_hash != hashlib.sha256(self.payload.encode()).hexdigest():
            raise ValueError("artifact content hash does not match payload")
        if self.revision_number < 1 or self.similarity_score is not None and not 0 <= self.similarity_score <= 100:
            raise ValueError("artifact revision or similarity score is invalid")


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
    control_variant_id: str | None = None
    kpi: str = ""
    allocation_bps: tuple[int, ...] = ()
    stop_rules: tuple[str, ...] = ()
    max_cost: Money | None = None

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (self.experiment_id, self.workspace_id, self.project_id, self.hypothesis, self.variable)):
            raise ValueError("experiment identifiers, hypothesis and variable are required")
        if len(self.variant_ids) < 2 or len(set(self.variant_ids)) != len(self.variant_ids):
            raise ValueError("an experiment requires at least two unique variants")
        if self.control_variant_id is not None and self.control_variant_id not in self.variant_ids:
            raise ValueError("control variant must be one of the variants")
        if self.allocation_bps and (len(self.allocation_bps) != len(self.variant_ids) or any(value < 0 for value in self.allocation_bps) or sum(self.allocation_bps) != 10_000):
            raise ValueError("variant allocation must total 10000 basis points")


@dataclass(frozen=True, slots=True)
class ExperimentResult:
    experiment_id: str
    variant_id: str
    metric: str
    value: float
    observed_at: datetime
    workspace_id: str = ""
    project_id: str = ""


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
    operation: str = "text-to-video"
    negative_prompt: str | None = None
    input_artifact_refs: tuple[str, ...] = ()
    output_codec: str = "h264"
    frame_rate: int = 30
    parameters: tuple[tuple[str, str], ...] = ()
    policy_version: str = "policy-1"
    callback_ref: str | None = None

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (self.job_id, self.workspace_id, self.project_id, self.blueprint_id, self.prompt)):
            raise ValueError("video request identifiers and prompt are required")
        if not 16 <= self.width <= 8_192 or not 16 <= self.height <= 8_192:
            raise ValueError("video dimensions are outside the Core bounds")
        if not 100 <= self.duration_ms <= 3_600_000:
            raise ValueError("video duration is outside the Core bounds")
        if self.output_format not in {"mp4", "webm", "mov"}:
            raise ValueError("video format is unsupported")
        if self.operation not in {"text-to-video", "image-to-video", "video-to-video", "extend", "restyle", "template-render"}:
            raise ValueError("video operation is unsupported")
        if not 1 <= self.frame_rate <= 120 or len(self.parameters) > 64:
            raise ValueError("video request parameters are outside bounds")


@dataclass(frozen=True, slots=True)
class VideoProviderCapabilities:
    provider_key: str
    operations: tuple[str, ...]
    models: tuple[str, ...]
    formats: tuple[str, ...]
    supports_polling: bool
    supports_webhook: bool
    supports_cancel: bool
    supported_currencies: tuple[str, ...]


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
        if not 0 < self.requested_duration_ms <= 3_600_000 or not 0 < self.delivered_duration_ms <= 3_600_000:
            raise ValueError("delivered duration cannot exceed requested duration")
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

    def get_capabilities(self) -> VideoProviderCapabilities: ...

    def validate_request(self, request: VideoGenerationRequest) -> None: ...

    def estimate_cost(self, request: VideoGenerationRequest) -> Money | None: ...

    def create_job(self, request: VideoGenerationRequest, idempotency_key: str) -> VideoGenerationResult: ...

    def get_status(self, provider_job_id: str) -> str: ...

    def poll(self, provider_job_id: str) -> VideoProviderObservation: ...

    def normalize_webhook(self, headers: dict[str, str], body: bytes) -> VideoProviderObservation: ...

    def fetch_result(self, provider_job_id: str) -> VideoGenerationResult: ...

    def cancel_job(self, provider_job_id: str) -> bool: ...

    def health(self) -> str: ...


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

    def delete(self, storage_ref: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class ContentPolicy:
    prohibited_terms: tuple[str, ...] = ()
    require_claim_evidence: bool = True
    known_evidence_refs: frozenset[str] | None = None

    def validate(self, blueprint: ContentBlueprint) -> None:
        lowered = (blueprint.brief + " " + " ".join(claim.text for claim in blueprint.claims)).casefold()
        for term in self.prohibited_terms:
            if term.casefold() in lowered:
                raise ContentProductionError(ContentErrorCode.POLICY_PROHIBITED, "blueprint contains a prohibited claim")
        if self.require_claim_evidence:
            for claim in blueprint.claims:
                if not claim.evidence_refs:
                    raise ContentProductionError(ContentErrorCode.UNSUPPORTED_CLAIM, "claim lacks evidence")
                if self.known_evidence_refs is not None and not set(claim.evidence_refs) <= self.known_evidence_refs:
                    raise ContentProductionError(ContentErrorCode.UNSUPPORTED_CLAIM, "claim evidence is not registered")


@dataclass(frozen=True, slots=True)
class ContentCostEvent:
    event_id: str
    job_key: str
    phase: str
    amount: Money

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (self.event_id, self.job_key, self.phase)):
            raise ValueError("cost event identifiers are required")


@dataclass(frozen=True, slots=True)
class ContentJob:
    job_id: str
    idempotency_key: str
    state: ContentJobState
    attempts: int = 0
    error_code: ContentErrorCode | None = None
    error_message: str | None = None
    artifact_ids: tuple[str, ...] = ()
    cost_events: tuple[ContentCostEvent, ...] = ()
    scope_key: str = ""
    request_fingerprint: str = ""


class FakeProviderRegistry:
    """Explicit test-only registry; free text never selects an implementation."""

    def __init__(self, *, text: ContentTextProvider, video: VideoGenerationProvider, image: ContentImageProvider | None = None, tts: ContentTTSProvider | None = None, caption: ContentCaptionProvider | None = None, storage: ContentStoragePort | None = None) -> None:
        self._text = {text.provider_key: text}
        self._video = {video.provider_key: video}
        self._image = {image.provider_key: image} if image is not None else {}
        self._tts = {tts.provider_key: tts} if tts is not None else {}
        self._caption = {caption.provider_key: caption} if caption is not None else {}
        self._storage = storage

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

    def image(self, key: str) -> ContentImageProvider:
        try:
            return self._image[key]
        except KeyError:
            raise ContentProductionError(ContentErrorCode.UNKNOWN_PROVIDER, "image provider is not allowlisted") from None

    def tts(self, key: str) -> ContentTTSProvider:
        try:
            return self._tts[key]
        except KeyError:
            raise ContentProductionError(ContentErrorCode.UNKNOWN_PROVIDER, "tts provider is not allowlisted") from None

    def caption(self, key: str) -> ContentCaptionProvider:
        try:
            return self._caption[key]
        except KeyError:
            raise ContentProductionError(ContentErrorCode.UNKNOWN_PROVIDER, "caption provider is not allowlisted") from None

    def storage(self) -> ContentStoragePort:
        if self._storage is None:
            raise ContentProductionError(ContentErrorCode.UNKNOWN_PROVIDER, "storage provider is not allowlisted")
        return self._storage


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

    def delete(self, storage_ref: str) -> bool:
        match = re.fullmatch(r"memory://content/([A-Za-z0-9._:-]{1,200})/[a-f0-9]{64}", storage_ref)
        if match is None:
            raise ContentProductionError(ContentErrorCode.ARTIFACT_INVALID, "storage reference is invalid")
        artifact_id = match.group(1)
        return self.objects.pop(artifact_id, None) is not None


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


class DeterministicStringProvider:
    def __init__(self, kind: str) -> None:
        self.provider_key = f"test.{kind}"
        self.kind = kind

    def generate(self, text: str, *, idempotency_key: str) -> str:
        return f"{self.kind.upper()}:{idempotency_key}:{text.strip()}"


class DeterministicVideoProvider:
    provider_key = "test.video"

    def __init__(self, *, fail_attempts: int = 0) -> None:
        self.fail_attempts = fail_attempts
        self.calls = 0

    def get_capabilities(self) -> VideoProviderCapabilities:
        return VideoProviderCapabilities(self.provider_key, ("text-to-video",), ("default",), ("mp4", "webm", "mov"), True, True, True, ("USDT", "USD", "RUB"))

    def validate_request(self, request: VideoGenerationRequest) -> None:
        if request.output_format not in self.get_capabilities().formats:
            raise ContentProductionError(ContentErrorCode.ARTIFACT_INVALID, "video format is not supported")

    def estimate_cost(self, request: VideoGenerationRequest) -> Money | None:
        return request.max_cost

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

    def cancel_job(self, provider_job_id: str) -> bool:
        return bool(provider_job_id.strip())

    def health(self) -> str:
        return "healthy"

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
        self.video_fingerprints: dict[str, str] = {}
        self.experiment_fingerprints: dict[str, str] = {}
        self.experiment_results: dict[str, ExperimentResult] = {}
        self.max_attempts = 3

    @staticmethod
    def _scope_key(blueprint: ContentBlueprint, idempotency_key: str) -> str:
        canonical = json.dumps([blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, blueprint.blueprint_id, idempotency_key], ensure_ascii=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    @staticmethod
    def _fingerprint(blueprint: ContentBlueprint) -> str:
        payload = {
            "scope": [blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, blueprint.blueprint_id],
            "title": blueprint.title, "brief": blueprint.brief,
            "claims": [(claim.text, claim.evidence_refs) for claim in blueprint.claims],
            "platform": blueprint.platform, "accounts": blueprint.account_ids,
            "policy": blueprint.policy_version, "objective": blueprint.business_objective,
            "audience": blueprint.audience, "angle": blueprint.angle,
            "hook": blueprint.hook_hypothesis, "offer": blueprint.offer, "cta": blueprint.cta,
            "languages": blueprint.languages, "geos": blueprint.geos, "formats": blueprint.formats,
            "expected_cost": blueprint.expected_cost.model_dump() if blueprint.expected_cost else None,
            "experiment_id": blueprint.experiment_id,
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()

    @staticmethod
    def _video_fingerprint(blueprint: ContentBlueprint, request: VideoGenerationRequest, provider: str) -> str:
        payload = [ContentProductionPipeline._fingerprint(blueprint), request.job_id, request.prompt, request.width, request.height, request.duration_ms, request.output_format, request.model_profile, request.max_cost.model_dump() if request.max_cost else None, provider]
        return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()

    def _ensure_blueprint_artifact(self, blueprint: ContentBlueprint) -> str:
        scope = hashlib.sha256(json.dumps([blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, blueprint.blueprint_id], separators=(",", ":")).encode()).hexdigest()
        artifact_id = self._artifact_id(LineageStage.BLUEPRINT, scope)
        if artifact_id not in self.artifacts:
            self.artifacts[artifact_id] = ContentArtifact(artifact_id, LineageStage.BLUEPRINT, None, blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, self._hash_payload(blueprint.brief), blueprint.brief, blueprint.claims, (blueprint.blueprint_id,))
        return artifact_id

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
            if existing.request_fingerprint != fingerprint:
                raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "idempotency key is bound to a different request")
            return existing
        job = ContentJob(idempotency_key, idempotency_key, ContentJobState.RUNNING, attempts=1, scope_key=scope_key, request_fingerprint=fingerprint)
        self.jobs[scope_key] = job
        try:
            self.policy.validate(blueprint)
            provider = self.registry.text(text_provider)
            master_payload = provider.generate(blueprint.brief, idempotency_key=idempotency_key)
            blueprint_id = self._ensure_blueprint_artifact(blueprint)
            master_id = self._artifact_id(LineageStage.MASTER, blueprint_id)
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
                self.artifacts[edition_id] = ContentArtifact(edition_id, LineageStage.ACCOUNT_EDITION, variant_id, blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, self._hash_payload(edition_payload), edition_payload, blueprint.claims, (variant_id,), platform=blueprint.platform, account_id=account_id, changed_variables=("account_id",), similarity_score=20)
                edition_ids.append(edition_id)
            ids = (blueprint_id, master_id, revision_id, variant_id, *edition_ids)
            cost_events = tuple(ContentCostEvent(hashlib.sha256(f"{scope_key}:text".encode()).hexdigest(), scope_key, "text", blueprint.expected_cost) for _ in (blueprint.expected_cost,) if blueprint.expected_cost is not None)
            job = ContentJob(job.job_id, job.idempotency_key, ContentJobState.SUCCEEDED, attempts=1, artifact_ids=ids, cost_events=cost_events, scope_key=scope_key, request_fingerprint=fingerprint)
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
        video_fingerprint = self._video_fingerprint(blueprint, request, video_provider)
        if key in self.jobs:
            if self.jobs[key].request_fingerprint != video_fingerprint:
                raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "video idempotency key is bound to a different request")
            if self.jobs[key].state is ContentJobState.SUCCEEDED:
                return self.video_results[key]
        provider = self.registry.video(video_provider)
        self.jobs[key] = ContentJob(key, idempotency_key, ContentJobState.RUNNING, attempts=1, scope_key=key, request_fingerprint=video_fingerprint)
        try:
            provider.validate_request(request)
            result = provider.create_job(request, idempotency_key)
            if result.observation.moderation is not ModerationStatus.PASSED:
                raise ContentProductionError(ContentErrorCode.MODERATION_REJECTED, "video moderation did not pass")
            blueprint_artifact_id = self._ensure_blueprint_artifact(blueprint)
            artifact_id = self._artifact_id(LineageStage.REVISION, blueprint_artifact_id, "video:" + idempotency_key)
            artifact = ContentArtifact(artifact_id, LineageStage.REVISION, blueprint_artifact_id, blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, self._hash_payload(result.artifact_payload), result.artifact_payload, blueprint.claims, (blueprint.blueprint_id, provider.provider_key), platform=blueprint.platform, generation_provider=provider.provider_key, cost=result.observation.final_cost)
            self.artifacts[artifact_id] = artifact
            cost_events = tuple(ContentCostEvent(hashlib.sha256(f"{key}:video".encode()).hexdigest(), key, "video", item) for item in (result.observation.final_cost,) if item is not None)
            self.jobs[key] = ContentJob(key, idempotency_key, ContentJobState.SUCCEEDED, attempts=1, artifact_ids=(artifact_id,), cost_events=cost_events, scope_key=key, request_fingerprint=video_fingerprint)
            self.video_results[key] = result
            self.video_fingerprints[key] = video_fingerprint
            return result
        except ContentProductionError as exc:
            self.jobs[key] = ContentJob(key, idempotency_key, ContentJobState.FAILED_RETRYABLE if exc.retryable else ContentJobState.FAILED_TERMINAL, attempts=1, error_code=exc.code, error_message=str(exc), scope_key=key, request_fingerprint=video_fingerprint)
            raise
        except Exception:
            self.jobs[key] = ContentJob(key, idempotency_key, ContentJobState.FAILED_RETRYABLE, attempts=1, error_code=ContentErrorCode.PROVIDER_UNAVAILABLE, error_message="provider execution failed", scope_key=key, request_fingerprint=video_fingerprint)
            raise ContentProductionError(ContentErrorCode.PROVIDER_UNAVAILABLE, "provider execution failed", retryable=True) from None

    def create_experiment(self, experiment: ContentExperiment) -> ContentExperiment:
        key = hashlib.sha256(json.dumps([experiment.workspace_id, experiment.project_id, experiment.experiment_id], separators=(",", ":")).encode()).hexdigest()
        fingerprint = hashlib.sha256(json.dumps([experiment.hypothesis, experiment.variable, experiment.variant_ids, experiment.control_variant_id, experiment.kpi, experiment.allocation_bps, experiment.stop_rules, experiment.max_cost.model_dump() if experiment.max_cost else None], sort_keys=True, default=str).encode()).hexdigest()
        if key in self.experiments:
            if self.experiment_fingerprints[key] != fingerprint:
                raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "experiment ID is bound to a different definition")
            return self.experiments[key]
        self.experiments[key] = experiment
        self.experiment_fingerprints[key] = fingerprint
        return experiment

    def start_experiment(self, experiment_id: str, *, workspace_id: str, project_id: str) -> ContentExperiment:
        key = hashlib.sha256(json.dumps([workspace_id, project_id, experiment_id], separators=(",", ":")).encode()).hexdigest()
        try:
            current = self.experiments[key]
        except KeyError:
            raise ContentProductionError(ContentErrorCode.INVALID_BLUEPRINT, "experiment is not registered") from None
        if current.state is not ExperimentState.DRAFT:
            raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "experiment cannot be started from its current state")
        updated = ContentExperiment(current.experiment_id, current.workspace_id, current.project_id, current.hypothesis, current.variable, current.variant_ids, ExperimentState.RUNNING, current.control_variant_id, current.kpi, current.allocation_bps, current.stop_rules, current.max_cost)
        self.experiments[key] = updated
        return updated

    def record_experiment_result(self, result: ExperimentResult) -> ExperimentResult:
        if result.value != result.value or result.value in {float("inf"), float("-inf")} or not result.metric.strip() or result.variant_id.strip() == "":
            raise ValueError("experiment result is invalid")
        matching = [item for item in self.experiments.values() if item.experiment_id == result.experiment_id and item.workspace_id == result.workspace_id and item.project_id == result.project_id]
        if not matching or result.variant_id not in matching[0].variant_ids:
            raise ContentProductionError(ContentErrorCode.INVALID_BLUEPRINT, "experiment result is not bound to a registered variant")
        key = hashlib.sha256(json.dumps([result.workspace_id, result.project_id, result.experiment_id, result.variant_id, result.metric, result.observed_at.isoformat()], separators=(",", ":")).encode()).hexdigest()
        if key in self.experiment_results and self.experiment_results[key] != result:
            raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "experiment result is immutable")
        self.experiment_results[key] = result
        return result

    def stop_experiment(self, experiment_id: str, *, workspace_id: str, project_id: str) -> ContentExperiment:
        key = hashlib.sha256(json.dumps([workspace_id, project_id, experiment_id], separators=(",", ":")).encode()).hexdigest()
        try:
            current = self.experiments[key]
        except KeyError:
            raise ContentProductionError(ContentErrorCode.INVALID_BLUEPRINT, "experiment is not registered") from None
        if current.state is not ExperimentState.RUNNING:
            raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "experiment is not running")
        updated = ContentExperiment(current.experiment_id, current.workspace_id, current.project_id, current.hypothesis, current.variable, current.variant_ids, ExperimentState.COMPLETED, current.control_variant_id, current.kpi, current.allocation_bps, current.stop_rules, current.max_cost)
        self.experiments[key] = updated
        return updated

    def validate(self, artifact: ContentArtifact) -> bool:
        if artifact.content_hash != self._hash_payload(artifact.payload):
            raise ContentProductionError(ContentErrorCode.ARTIFACT_INVALID, "artifact checksum is invalid")
        if artifact.moderation is not ModerationStatus.PASSED:
            raise ContentProductionError(ContentErrorCode.MODERATION_REJECTED, "artifact moderation is not approved")
        return True

    def _generate_string_artifact(self, blueprint: ContentBlueprint, text: str, *, idempotency_key: str, kind: str, provider_key: str) -> str:
        self.policy.validate(blueprint)
        scope_key = f"{kind}:{self._scope_key(blueprint, idempotency_key)}"
        fingerprint = hashlib.sha256(json.dumps([self._fingerprint(blueprint), text, provider_key], sort_keys=True).encode()).hexdigest()
        existing = self.jobs.get(scope_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "media idempotency key is bound to a different request")
            if existing.state is ContentJobState.SUCCEEDED:
                return self.artifacts[existing.artifact_ids[0]].payload
        provider = getattr(self.registry, kind)(provider_key)
        self.jobs[scope_key] = ContentJob(scope_key, idempotency_key, ContentJobState.RUNNING, attempts=1, scope_key=scope_key, request_fingerprint=fingerprint)
        try:
            payload = provider.generate(text, idempotency_key=idempotency_key)
            artifact_id = self._artifact_id(LineageStage.REVISION, self._ensure_blueprint_artifact(blueprint), kind + ":" + idempotency_key)
            artifact = ContentArtifact(artifact_id, LineageStage.REVISION, self._ensure_blueprint_artifact(blueprint), blueprint.workspace_id, blueprint.project_id, blueprint.subproject_id, self._hash_payload(payload), payload, blueprint.claims, (blueprint.blueprint_id, provider_key), generation_provider=provider_key, cost=blueprint.expected_cost)
            self.artifacts[artifact_id] = artifact
            costs = tuple(ContentCostEvent(hashlib.sha256(f"{scope_key}:{kind}".encode()).hexdigest(), scope_key, kind, blueprint.expected_cost) for _ in (blueprint.expected_cost,) if blueprint.expected_cost is not None)
            self.jobs[scope_key] = ContentJob(scope_key, idempotency_key, ContentJobState.SUCCEEDED, attempts=1, artifact_ids=(artifact_id,), cost_events=costs, scope_key=scope_key, request_fingerprint=fingerprint)
            return payload
        except ContentProductionError:
            self.jobs[scope_key] = ContentJob(scope_key, idempotency_key, ContentJobState.FAILED_RETRYABLE, attempts=1, error_code=ContentErrorCode.PROVIDER_UNAVAILABLE, error_message="provider execution failed", scope_key=scope_key, request_fingerprint=fingerprint)
            raise
        except Exception:
            self.jobs[scope_key] = ContentJob(scope_key, idempotency_key, ContentJobState.FAILED_RETRYABLE, attempts=1, error_code=ContentErrorCode.PROVIDER_UNAVAILABLE, error_message="provider execution failed", scope_key=scope_key, request_fingerprint=fingerprint)
            raise ContentProductionError(ContentErrorCode.PROVIDER_UNAVAILABLE, "provider execution failed", retryable=True) from None

    def generate_image(self, blueprint: ContentBlueprint, *, prompt: str, idempotency_key: str, image_provider: str = "test.image") -> str:
        return self._generate_string_artifact(blueprint, prompt, idempotency_key=idempotency_key, kind="image", provider_key=image_provider)

    def generate_tts(self, blueprint: ContentBlueprint, text: str, *, idempotency_key: str, tts_provider: str = "test.tts") -> str:
        return self._generate_string_artifact(blueprint, text, idempotency_key=idempotency_key, kind="tts", provider_key=tts_provider)

    def generate_caption(self, blueprint: ContentBlueprint, text: str, *, idempotency_key: str, caption_provider: str = "test.caption") -> str:
        return self._generate_string_artifact(blueprint, text, idempotency_key=idempotency_key, kind="caption", provider_key=caption_provider)

    def retry_video(self, blueprint: ContentBlueprint, request: VideoGenerationRequest, *, idempotency_key: str, video_provider: str = "test.video") -> VideoGenerationResult:
        key = f"video:{self._scope_key(blueprint, idempotency_key)}"
        prior = self.jobs.get(key)
        if prior is None or prior.state is not ContentJobState.FAILED_RETRYABLE:
            raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "video job is not retryable")
        fingerprint = self._video_fingerprint(blueprint, request, video_provider)
        if prior.request_fingerprint != fingerprint:
            raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "video retry request does not match original")
        if prior.attempts >= self.max_attempts:
            raise ContentProductionError(ContentErrorCode.DUPLICATE_JOB, "video retry limit reached")
        self.jobs.pop(key)
        try:
            result = self.generate_video(blueprint, request, idempotency_key=idempotency_key, video_provider=video_provider)
        except ContentProductionError as exc:
            failed = self.jobs.get(key)
            self.jobs[key] = ContentJob(key, idempotency_key, failed.state if failed else ContentJobState.FAILED_RETRYABLE, attempts=prior.attempts + 1, error_code=exc.code, error_message=str(exc), scope_key=key, request_fingerprint=fingerprint)
            raise
        updated = self.jobs[key]
        self.jobs[key] = ContentJob(updated.job_id, updated.idempotency_key, updated.state, attempts=prior.attempts + 1, error_code=updated.error_code, error_message=updated.error_message, artifact_ids=updated.artifact_ids, cost_events=updated.cost_events, scope_key=key, request_fingerprint=fingerprint)
        return result

    def lineage(self, job: ContentJob) -> tuple[ContentArtifact, ...]:
        return tuple(self.artifacts[item] for item in job.artifact_ids)


def serialize_observation(observation: VideoProviderObservation) -> str:
    """Stable, provider-neutral form for audit/event storage."""
    return json.dumps({"provider_key": observation.provider_key, "model_profile": observation.model_profile, "queue_ms": observation.queue_ms, "generation_ms": observation.generation_ms, "download_ms": observation.download_ms, "total_ms": observation.total_ms, "requested_duration_ms": observation.requested_duration_ms, "delivered_duration_ms": observation.delivered_duration_ms, "requested_format": observation.requested_format, "delivered_format": observation.delivered_format, "estimated_cost": observation.estimated_cost.model_dump() if observation.estimated_cost else None, "final_cost": observation.final_cost.model_dump() if observation.final_cost else None, "moderation": observation.moderation, "quality_score": observation.quality_score}, sort_keys=True)
