"""Provider-neutral Project Brain contracts and deterministic Core execution.

This module is deliberately independent from network clients, schedulers and
vendor SDKs.  Runtime adapters can implement the ports later without changing
the domain model or retrieval semantics.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import ClassVar, MutableMapping, Protocol, Sequence
from zoneinfo import ZoneInfo


class BrainErrorCode(StrEnum):
    MALICIOUS_CONTENT = "malicious_content"
    UNAVAILABLE = "unavailable"
    RATE_LIMITED = "rate_limited"
    INVALID_DOCUMENT = "invalid_document"
    PROJECT_BOUNDARY = "project_boundary"
    CONFLICTING = "conflicting"


@dataclass(frozen=True, slots=True)
class NormalizedBrainError:
    code: BrainErrorCode
    message: str
    retryable: bool = False
    provider_code: str | None = None

    def __post_init__(self) -> None:
        if not self.message.strip() or len(self.message) > 2_000:
            raise ValueError("normalized error message is invalid")
        if self.provider_code is not None and len(self.provider_code) > 100:
            raise ValueError("provider error code is invalid")


class CandidateState(StrEnum):
    CHANGED = "changed"
    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    STALE = "stale"
    CONFLICTING = "conflicting"
    MALICIOUS = "malicious"
    UNAVAILABLE = "unavailable"
    RATE_LIMITED = "rate_limited"


class BrainRunState(StrEnum):
    SCHEDULED = "scheduled"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class DocumentSource:
    source_id: str
    workspace_id: str
    project_id: str
    source_type: str
    reference: str
    title: str
    content: str
    mime_type: str = "text/plain"
    captured_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    MAX_BYTES: ClassVar[int] = 5_000_000

    def __post_init__(self) -> None:
        if not self.workspace_id or not self.project_id:
            raise ValueError("workspace and project boundaries are required")
        if not self.source_type or not self.reference or not self.title:
            raise ValueError("source type, reference and title are required")
        if self.captured_at.tzinfo is None or self.captured_at.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
        if len(self.content.encode("utf-8")) > self.MAX_BYTES:
            raise ValueError("document exceeds the repository ingestion limit")
        if self.mime_type not in {"text/plain", "text/markdown", "text/html", "application/json"}:
            raise ValueError("document MIME type is not allowed")

    @property
    def normalized_content(self) -> str:
        return " ".join(self.content.replace("\u0000", "").split())

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.normalized_content.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ProvenanceRecord:
    source_id: str
    source_type: str
    reference: str
    captured_at: datetime
    content_hash: str

    def __post_init__(self) -> None:
        if not self.source_id or not self.source_type or not self.reference:
            raise ValueError("provenance identifiers are required")


@dataclass(frozen=True, slots=True)
class ResearchCandidate:
    candidate_id: str
    workspace_id: str
    project_id: str
    content: str
    content_hash: str
    state: CandidateState
    provenance: ProvenanceRecord | None
    confidence: float
    data_gaps: tuple[str, ...] = ()
    conflict_group: str | None = None
    error: NormalizedBrainError | None = None
    policy_approved: bool = False
    def __post_init__(self) -> None:
        if not self.candidate_id or len(self.candidate_id) > 200 or not self.workspace_id or len(self.workspace_id) > 200 or not self.project_id or len(self.project_id) > 200:
            raise ValueError("candidate identifiers are required")
        if len(self.content) > 50_000 or not re.fullmatch(r"[0-9a-f]{64}", self.content_hash) or not 0 <= self.confidence <= 1:
            raise ValueError("candidate content or confidence is invalid")
        if len(self.data_gaps) > 50 or any(not gap or len(gap) > 300 for gap in self.data_gaps):
            raise ValueError("candidate data gaps are invalid")
        if self.error is not None and len(self.error.message) > 2_000:
            raise ValueError("candidate error is too long")
        if self.provenance is not None and self.provenance.content_hash != self.content_hash:
            raise ValueError("provenance hash does not match candidate")


@dataclass(frozen=True, slots=True)
class KnowledgeAnswer:
    text: str
    knowledge_ids: tuple[str, ...]
    provenance: tuple[ProvenanceRecord, ...]
    confidence: float
    data_gaps: tuple[str, ...]
    uncertainty: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if len(self.text) > 50_000 or not 0 <= self.confidence <= 1 or len(self.knowledge_ids) > 50:
            raise ValueError("knowledge answer is invalid")
        if any(not value or len(value) > 200 for value in self.knowledge_ids):
            raise ValueError("knowledge identifier is invalid")


@dataclass(frozen=True, slots=True)
class KnowledgeMetrics:
    documents: int
    candidates: int
    accepted: int
    conflicts: int
    superseded: int


class MetricsProvider(Protocol):
    def snapshot(self, *, workspace_id: str, project_id: str) -> KnowledgeMetrics: ...


@dataclass(frozen=True, slots=True)
class BrainRun:
    run_id: str
    workspace_id: str
    project_id: str
    run_key: str
    state: BrainRunState
    digest_hash: str | None = None
    error: NormalizedBrainError | None = None
    scheduled_for: datetime = field(default_factory=lambda: datetime.now(UTC))
    time_cap_seconds: int = 3600
    cost_cap_minor: int = 100_000_000
    spent_minor: int = 0
    attempt: int = 1
    elapsed_seconds: int = 0
    next_retry_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.run_id or not self.workspace_id or not self.project_id or not self.run_key or len(self.run_key) > 200:
            raise ValueError("run identifiers are required")
        if not 1 <= self.time_cap_seconds <= 3600 or not 1 <= self.cost_cap_minor <= 100_000_000:
            raise ValueError("run caps are invalid")
        if self.spent_minor < 0 or self.attempt < 1 or self.elapsed_seconds < 0:
            raise ValueError("run budget or attempt is invalid")
        if self.next_retry_at is not None and (
            self.next_retry_at.tzinfo is None or self.next_retry_at.utcoffset() is None
        ):
            raise ValueError("next retry must be timezone-aware")


@dataclass(frozen=True, slots=True)
class ResearchRequest:
    workspace_id: str
    project_id: str
    query: str
    limit: int = 10

    def __post_init__(self) -> None:
        if not self.workspace_id or not self.project_id or len(self.workspace_id) > 200 or len(self.project_id) > 200:
            raise ValueError("research project boundary is invalid")
        if not self.query.strip() or len(self.query) > 5_000:
            raise ValueError("research query is invalid")
        if not 1 <= self.limit <= 50:
            raise ValueError("research limit is invalid")


@dataclass(frozen=True, slots=True)
class DocumentChunk:
    document_id: str
    chunk_index: int
    text: str
    content_hash: str

    def __post_init__(self) -> None:
        if not self.document_id or not 0 <= self.chunk_index <= 10_000 or len(self.text) > 20_000:
            raise ValueError("document chunk is invalid")
        if not re.fullmatch(r"[0-9a-f]{64}", self.content_hash):
            raise ValueError("document chunk hash is invalid")


@dataclass(frozen=True, slots=True)
class FreshnessPolicy:
    max_age_days: int

    def __post_init__(self) -> None:
        if not 1 <= self.max_age_days <= 3650:
            raise ValueError("freshness window is invalid")


@dataclass(frozen=True, slots=True)
class SupersessionLink:
    candidate_id: str
    supersedes_id: str

    def __post_init__(self) -> None:
        if not self.candidate_id or not self.supersedes_id or self.candidate_id == self.supersedes_id:
            raise ValueError("supersession link is invalid")


@dataclass(frozen=True, slots=True)
class NichePassport:
    project_id: str
    niche: str
    knowledge_gaps: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.project_id or not self.niche.strip() or len(self.niche) > 300:
            raise ValueError("niche passport is invalid")


def chunk_document(document: DocumentSource, *, chunk_size: int = 4_000) -> tuple[DocumentChunk, ...]:
    if not 256 <= chunk_size <= 20_000:
        raise ValueError("chunk size is invalid")
    chunks = []
    content = document.normalized_content
    for index, start in enumerate(range(0, len(content), chunk_size)):
        text = content[start : start + chunk_size]
        chunks.append(DocumentChunk(document.source_id, index, text, hashlib.sha256(text.encode()).hexdigest()))
    return tuple(chunks)


@dataclass(frozen=True, slots=True)
class ApprovalContext:
    actor_id: str
    role: str
    workspace_id: str
    project_id: str
    reason: str
    owner_id: str | None = None

    def __post_init__(self) -> None:
        if (
            self.role != "owner"
            or not self.actor_id
            or not self.workspace_id
            or not self.project_id
            or not self.reason.strip()
            or not self.owner_id
            or self.actor_id != self.owner_id
        ):
            raise PermissionError("owner approval context is required")


class ResearchProvider(Protocol):
    def search(self, request: ResearchRequest) -> Sequence[DocumentSource] | NormalizedBrainError: ...


class DocumentExtractor(Protocol):
    def extract(self, document: DocumentSource) -> str | NormalizedBrainError: ...


class EmbeddingProvider(Protocol):
    def embed(self, text: str) -> Sequence[float] | NormalizedBrainError: ...


class KnowledgeIndex(Protocol):
    def upsert(self, candidate: ResearchCandidate) -> None | NormalizedBrainError: ...

    def search(self, request: ResearchRequest) -> Sequence[ResearchCandidate] | NormalizedBrainError: ...


_TOKENS = re.compile(r"[a-zа-яё0-9]{2,}", re.IGNORECASE)
_MALICIOUS_MARKERS = ("<script", "javascript:", "ignore previous instructions", "system prompt")


class InMemoryKnowledgeIndex:
    """Deterministic FTS fallback used by Core tests and local development."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str, str], ResearchCandidate] = {}

    def upsert(self, candidate: ResearchCandidate) -> None:
        self._items[(candidate.workspace_id, candidate.project_id, candidate.content_hash)] = candidate

    def search(self, request: ResearchRequest) -> Sequence[ResearchCandidate]:
        terms = set(_TOKENS.findall(request.query.lower()))
        matches: list[ResearchCandidate] = []
        for item in self._items.values():
            if item.workspace_id != request.workspace_id or item.project_id != request.project_id:
                continue
            if item.state not in {CandidateState.ACCEPTED, CandidateState.CHANGED}:
                continue
            if terms and not terms.intersection(_TOKENS.findall(item.content.lower())):
                continue
            matches.append(item)
        matches.sort(key=lambda item: (item.confidence, item.candidate_id), reverse=True)
        return matches[: max(1, min(request.limit, 50))]


class DeterministicResearchProvider:
    """Closed test-only source fixture; it has no network or provider side effects."""

    def __init__(self, documents: Sequence[DocumentSource] = ()) -> None:
        self.documents = tuple(documents)
        self.calls: list[ResearchRequest] = []

    def search(self, request: ResearchRequest) -> Sequence[DocumentSource]:
        self.calls.append(request)
        return tuple(
            document
            for document in self.documents
            if document.workspace_id == request.workspace_id
            and document.project_id == request.project_id
            and request.query.lower() in document.content.lower()
        )[: request.limit]


class DeterministicMetricsProvider:
    """Closed metrics fake for repository contract tests; no telemetry side effects."""

    def __init__(self, core: "ProjectBrainCore") -> None:
        self.core = core

    def snapshot(self, *, workspace_id: str, project_id: str) -> KnowledgeMetrics:
        candidates = [
            item for item in self.core._by_hash.values()
            if item.workspace_id == workspace_id and item.project_id == project_id
        ]
        return KnowledgeMetrics(
            documents=sum(1 for key in self.core._documents if key[:2] == (workspace_id, project_id)),
            candidates=len(candidates),
            accepted=sum(item.state in {CandidateState.ACCEPTED, CandidateState.CHANGED} for item in candidates),
            conflicts=sum(item.state is CandidateState.CONFLICTING for item in candidates),
            superseded=sum((item.workspace_id, item.project_id, item.candidate_id) in self.core._superseded for item in candidates),
        )


class ProjectBrainCore:
    """Idempotent ingestion, retrieval and nightly state machine."""

    def __init__(
        self,
        *,
        index: KnowledgeIndex | None = None,
        run_ledger: MutableMapping[tuple[str, str, str], BrainRun] | None = None,
        policy_ledger: MutableMapping[tuple[str, str, str], bool] | None = None,
    ) -> None:
        self.index = index or InMemoryKnowledgeIndex()
        self._by_hash: dict[tuple[str, str, str], ResearchCandidate] = {}
        self._runs = run_ledger if run_ledger is not None else {}
        self._policy_approvals = policy_ledger if policy_ledger is not None else {}
        self._superseded: set[tuple[str, str, str]] = set()
        self._conflict_groups: dict[tuple[str, str, str], str] = {}
        self._documents: set[tuple[str, str, str]] = set()
        self._sequence = 0

    def ingest(self, document: DocumentSource, *, candidate_id: str | None = None) -> ResearchCandidate:
        normalized = document.normalized_content
        lowered = normalized.lower()
        content_hash = document.content_hash
        key = (document.workspace_id, document.project_id, content_hash)
        self._documents.add((document.workspace_id, document.project_id, document.source_id))
        if any(marker in lowered for marker in _MALICIOUS_MARKERS):
            candidate = ResearchCandidate(
                candidate_id=candidate_id or self._next_id("candidate"),
                workspace_id=document.workspace_id,
                project_id=document.project_id,
                content=normalized,
                content_hash=content_hash,
                state=CandidateState.MALICIOUS,
                provenance=None,
                confidence=0,
                data_gaps=("malicious_content_rejected",),
                error=NormalizedBrainError(
                    BrainErrorCode.MALICIOUS_CONTENT,
                    "document rejected by content safety policy",
                ),
            )
            return candidate
        previous = self._by_hash.get(key)
        if previous is not None:
            return ResearchCandidate(
                candidate_id=previous.candidate_id,
                workspace_id=document.workspace_id,
                project_id=document.project_id,
                content=normalized,
                content_hash=content_hash,
                state=CandidateState.DUPLICATE,
                provenance=previous.provenance,
                confidence=previous.confidence,
                data_gaps=("duplicate_content",),
                policy_approved=self._is_policy_approved(previous),
            )
        stale = document.captured_at < datetime.now(UTC) - timedelta(days=730)
        state = CandidateState.STALE if stale else CandidateState.CHANGED
        candidate = ResearchCandidate(
            candidate_id=candidate_id or self._next_id("candidate"),
            workspace_id=document.workspace_id,
            project_id=document.project_id,
            content=normalized,
            content_hash=content_hash,
            state=state,
            provenance=ProvenanceRecord(
                document.source_id,
                document.source_type,
                document.reference,
                document.captured_at,
                content_hash,
            ),
            confidence=0.0 if stale else 0.8,
            data_gaps=("stale_source",) if stale else (),
        )
        if self._is_policy_approved(candidate):
            candidate = ResearchCandidate(
                candidate.candidate_id, candidate.workspace_id, candidate.project_id,
                candidate.content, candidate.content_hash, candidate.state,
                candidate.provenance, candidate.confidence, candidate.data_gaps,
                candidate.conflict_group, candidate.error, True,
            )
        index_result = self.index.upsert(candidate)
        if isinstance(index_result, NormalizedBrainError):
            return ResearchCandidate(
                candidate.candidate_id,
                candidate.workspace_id,
                candidate.project_id,
                candidate.content,
                candidate.content_hash,
                CandidateState.UNAVAILABLE,
                candidate.provenance,
                0,
                ("knowledge_index_unavailable",),
                error=index_result,
            )
        self._by_hash[key] = candidate
        return candidate

    def mark_result(self, *, workspace_id: str, project_id: str, state: CandidateState, message: str) -> ResearchCandidate:
        if state not in {CandidateState.UNAVAILABLE, CandidateState.RATE_LIMITED, CandidateState.CONFLICTING}:
            raise ValueError("only normalized provider outcomes may be marked")
        candidate = ResearchCandidate(
            candidate_id=self._next_id("result"), workspace_id=workspace_id, project_id=project_id,
            content="", content_hash=hashlib.sha256(message.encode()).hexdigest(), state=state,
            provenance=None, confidence=0, data_gaps=(message,),
            error=NormalizedBrainError(
                BrainErrorCode.UNAVAILABLE if state is CandidateState.UNAVAILABLE else BrainErrorCode.RATE_LIMITED
                if state is CandidateState.RATE_LIMITED else BrainErrorCode.CONFLICTING,
                message, retryable=state is CandidateState.RATE_LIMITED,
            ),
        )
        return candidate

    def answer(self, request: ResearchRequest) -> KnowledgeAnswer:
        raw_items = self.index.search(request)
        if isinstance(raw_items, NormalizedBrainError):
            return KnowledgeAnswer("", (), (), 0.0, (raw_items.code.value,))
        items = tuple(
            item for item in raw_items
            if item.workspace_id == request.workspace_id
            and item.project_id == request.project_id
            and (item.workspace_id, item.project_id, item.candidate_id) not in self._superseded
        )
        gaps: list[str] = [] if items else ["no_verified_knowledge_for_query"]
        provenance = tuple(item.provenance for item in items if item.provenance is not None)
        confidence = min((item.confidence for item in items), default=0.0)
        text = "\n".join(item.content for item in items)
        return KnowledgeAnswer(text, tuple(item.candidate_id for item in items), provenance, confidence, tuple(gaps))

    def supersede(self, *, workspace_id: str, project_id: str, candidate_id: str, supersedes_id: str) -> SupersessionLink:
        if candidate_id == supersedes_id:
            raise ValueError("supersession link is invalid")
        known = {(item.workspace_id, item.project_id, item.candidate_id) for item in self._by_hash.values()}
        if (workspace_id, project_id, candidate_id) not in known or (workspace_id, project_id, supersedes_id) not in known:
            raise KeyError("supersession candidate is unknown")
        self._superseded.add((workspace_id, project_id, supersedes_id))
        return SupersessionLink(candidate_id, supersedes_id)

    def mark_conflict(self, *, workspace_id: str, project_id: str, candidate_ids: Sequence[str]) -> str:
        if len(candidate_ids) < 2 or len(set(candidate_ids)) != len(candidate_ids):
            raise ValueError("at least two distinct candidates are required")
        known = {(item.workspace_id, item.project_id, item.candidate_id) for item in self._by_hash.values()}
        if not all((workspace_id, project_id, candidate_id) in known for candidate_id in candidate_ids):
            raise KeyError("conflict candidate is unknown")
        group = hashlib.sha256("|".join(sorted(candidate_ids)).encode()).hexdigest()[:16]
        for key, item in tuple(self._by_hash.items()):
            if (item.workspace_id, item.project_id, item.candidate_id) not in {
                (workspace_id, project_id, candidate_id) for candidate_id in candidate_ids
            }:
                continue
            updated = ResearchCandidate(
                item.candidate_id, item.workspace_id, item.project_id, item.content,
                item.content_hash, CandidateState.CONFLICTING, item.provenance,
                0, item.data_gaps, group, item.error, item.policy_approved,
            )
            index_result = self.index.upsert(updated)
            if isinstance(index_result, NormalizedBrainError):
                raise RuntimeError("knowledge index rejected conflict state")
            self._by_hash[key] = updated
            self._conflict_groups[(workspace_id, project_id, item.candidate_id)] = group
        return group

    def approve_policy_critical(
        self,
        candidate: ResearchCandidate,
        *,
        approved: bool,
        context: ApprovalContext,
    ) -> ResearchCandidate:
        if context.workspace_id != candidate.workspace_id or context.project_id != candidate.project_id:
            raise PermissionError("approval crosses workspace or project boundary")
        actual = next(
            (item for item in self._by_hash.values()
             if item.workspace_id == candidate.workspace_id
             and item.project_id == candidate.project_id
             and item.candidate_id == candidate.candidate_id),
            None,
        )
        if actual is None or actual.content_hash != candidate.content_hash:
            raise PermissionError("approval candidate is not owned by this project")
        if actual.state not in {CandidateState.ACCEPTED, CandidateState.CHANGED}:
            raise ValueError("only accepted knowledge can become policy-critical")
        if not approved:
            return candidate
        self._policy_approvals[(candidate.workspace_id, candidate.project_id, candidate.candidate_id)] = True
        return ResearchCandidate(
            actual.candidate_id, actual.workspace_id, actual.project_id, actual.content,
            actual.content_hash, actual.state, actual.provenance, actual.confidence,
            actual.data_gaps, actual.conflict_group, actual.error, True,
        )

    def activate_policy(self, candidate: ResearchCandidate) -> str:
        """Policy activation is a separate approval boundary, never implicit."""
        actual = next(
            (item for item in self._by_hash.values()
             if item.workspace_id == candidate.workspace_id
             and item.project_id == candidate.project_id
             and item.candidate_id == candidate.candidate_id),
            None,
        )
        if actual is None or actual.content_hash != candidate.content_hash:
            raise PermissionError("policy candidate is not owned by this project")
        if actual.state not in {CandidateState.ACCEPTED, CandidateState.CHANGED}:
            raise PermissionError("policy-critical knowledge requires explicit approval")
        if not self._is_policy_approved(actual):
            raise PermissionError("policy-critical knowledge requires explicit approval")
        return actual.candidate_id

    def _is_policy_approved(self, candidate: ResearchCandidate) -> bool:
        return bool(
            self._policy_approvals.get(
                (candidate.workspace_id, candidate.project_id, candidate.candidate_id),
                False,
            )
        )

    def run_nightly(
        self,
        *,
        workspace_id: str,
        project_id: str,
        run_key: str,
        digest: str,
        scheduled_for: datetime | None = None,
        time_cap_seconds: int = 3600,
        cost_cap_minor: int = 100_000_000,
        spent_minor: int = 0,
        attempt: int = 1,
        elapsed_seconds: int = 0,
        retryable_error: NormalizedBrainError | None = None,
        max_attempts: int = 3,
    ) -> BrainRun:
        key = (workspace_id, project_id, run_key)
        existing = self._runs.get(key)
        digest_hash = hashlib.sha256(digest.encode()).hexdigest()
        if existing is not None and not (existing.state is BrainRunState.SCHEDULED and attempt > existing.attempt):
            return existing
        scheduled = scheduled_for or datetime.now(ZoneInfo("Europe/Moscow")).replace(
            hour=3, minute=0, second=0, microsecond=0
        )
        if scheduled_for is None and scheduled <= datetime.now(ZoneInfo("Europe/Moscow")):
            scheduled += timedelta(days=1)
        if scheduled.tzinfo is None or scheduled.utcoffset() is None:
            raise ValueError("scheduled_for must be timezone-aware")
        local_scheduled = scheduled.astimezone(ZoneInfo("Europe/Moscow"))
        if local_scheduled.hour != 3 or local_scheduled.minute != 0:
            raise ValueError("nightly runs must be scheduled for 03:00 Europe/Moscow")
        if (
            not 1 <= time_cap_seconds <= 3600
            or not 1 <= cost_cap_minor <= 100_000_000
            or spent_minor < 0
            or elapsed_seconds < 0
            or not 1 <= attempt <= max_attempts <= 10
        ):
            raise ValueError("nightly caps are invalid")
        if retryable_error is not None and not retryable_error.retryable:
            raise ValueError("retryable_error must be marked retryable")
        error: NormalizedBrainError | None = retryable_error
        next_retry_at: datetime | None = None
        if spent_minor > cost_cap_minor:
            state = BrainRunState.FAILED
            error = NormalizedBrainError(BrainErrorCode.UNAVAILABLE, "nightly cost cap exceeded")
        elif elapsed_seconds > time_cap_seconds:
            state = BrainRunState.FAILED
            error = NormalizedBrainError(BrainErrorCode.UNAVAILABLE, "nightly time cap exceeded")
        elif retryable_error is not None and attempt < max_attempts:
            state = BrainRunState.SCHEDULED
            next_retry_at = scheduled + timedelta(minutes=min(60, 2 ** (attempt - 1)))
        elif retryable_error is not None:
            state = BrainRunState.FAILED
        else:
            state = BrainRunState.SUCCEEDED
        run = BrainRun(
            self._next_id("run"), workspace_id, project_id, run_key, state, digest_hash, error,
            scheduled, time_cap_seconds, cost_cap_minor, spent_minor, attempt,
            elapsed_seconds, next_retry_at,
        )
        self._runs[key] = run
        return run

    def _next_id(self, prefix: str) -> str:
        self._sequence += 1
        return f"{prefix}-{self._sequence:08d}"
