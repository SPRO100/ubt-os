"""Canonical Core landing for the legacy media routes (R3 media parity).

`parity_matrix.py` keeps `/caption`, `/tts`, `/video/stock`,
`/video/uniqualize`, `/video/delete` and `/video/cleanup-expired` PARTIAL,
not `LEGACY_ONLY`: R3 already defined `ContentCaptionProvider`,
`ContentTTSProvider`, `VideoGenerationProvider`, `ContentStoragePort` and the
`ACCOUNT_EDITION` lineage stage (`content_production_core.py`) for exactly
this work. What was still missing is the landing -- a dispatcher that routes
each legacy call onto its named port, rather than leaving the mapping as
documentation only.

The canonical HTTP router calls this module, but it calls no vendor, holds no
credential and selects no concrete adapter. The provider behind each port is
whatever the composition root registers -- a deterministic fake in tests,
nothing real. A route whose port has no provider registered raises a normalized
`ContentProductionError` and the HTTP boundary returns structured
`provider_unavailable`, never a fabricated success.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol, TypeVar

from ubt_os.core.content_production_core import (
    ContentArtifact,
    ContentCaptionProvider,
    ContentErrorCode,
    ContentProductionError,
    ContentStoragePort,
    ContentTTSProvider,
    LineageStage,
    VideoGenerationProvider,
    VideoGenerationRequest,
    VideoGenerationResult,
)
from ubt_os.core.failure_model import Capability, CapabilitySnapshot, IntegrationMaturityRegistry, Maturity


class MediaRoute(StrEnum):
    """Mirrors `parity_matrix.py`'s legacy route strings exactly."""

    CAPTION = "/caption"
    TTS = "/tts"
    VIDEO_STOCK = "/video/stock"
    VIDEO_UNIQUALIZE = "/video/uniqualize"
    VIDEO_DELETE = "/video/delete"
    VIDEO_CLEANUP_EXPIRED = "/video/cleanup-expired"


#: The Core port or lineage stage each route lands on -- kept in sync with
#: `parity_matrix.py`'s `successor` field for the same route by
#: `tests/test_media_route_parity.py`.
MEDIA_ROUTE_PORT: dict[MediaRoute, str] = {
    MediaRoute.CAPTION: "ContentCaptionProvider",
    MediaRoute.TTS: "ContentTTSProvider",
    MediaRoute.VIDEO_STOCK: "VideoGenerationProvider",
    MediaRoute.VIDEO_UNIQUALIZE: "LineageStage.ACCOUNT_EDITION",
    MediaRoute.VIDEO_DELETE: "ContentStoragePort",
    MediaRoute.VIDEO_CLEANUP_EXPIRED: "ContentStoragePort",
}

#: Which closed `Capability` (`failure_model.py`) each route's port serves.
MEDIA_ROUTE_CAPABILITY: dict[MediaRoute, Capability] = {
    MediaRoute.CAPTION: Capability.MEDIA,
    MediaRoute.TTS: Capability.MEDIA,
    MediaRoute.VIDEO_STOCK: Capability.MEDIA,
    MediaRoute.VIDEO_UNIQUALIZE: Capability.MEDIA,
    MediaRoute.VIDEO_DELETE: Capability.STORAGE,
    MediaRoute.VIDEO_CLEANUP_EXPIRED: Capability.STORAGE,
}


@dataclass(frozen=True, slots=True)
class MediaScope:
    """The tenant/project boundary required by every media mutation."""

    workspace_id: str
    project_id: str
    subproject_id: str

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (self.workspace_id, self.project_id, self.subproject_id)):
            raise ValueError("media scope identifiers are required")


@dataclass(frozen=True, slots=True)
class AccountEditionTarget:
    account_id: str
    scope: MediaScope

    def __post_init__(self) -> None:
        if not self.account_id.strip():
            raise ValueError("account id is required")


@dataclass(frozen=True, slots=True)
class ScopedStorageRef:
    storage_ref: str
    scope: MediaScope

    def __post_init__(self) -> None:
        if not self.storage_ref.strip():
            raise ValueError("storage reference is required")


class MediaScopeResolver(Protocol):
    """Provider-neutral ownership lookup supplied by the composition root."""

    def account_scope(self, account_id: str) -> MediaScope | None: ...

    def storage_scope(self, storage_ref: str) -> MediaScope | None: ...


@dataclass(frozen=True, slots=True)
class MediaProviders:
    """What is actually wired for this dispatch -- every field honestly
    `Optional`. No default ever fabricates a provider that was not given."""

    caption: ContentCaptionProvider | None = None
    tts: ContentTTSProvider | None = None
    video: VideoGenerationProvider | None = None
    storage: ContentStoragePort | None = None
    scope_resolver: MediaScopeResolver | None = None


def media_capability_snapshot(providers: MediaProviders) -> dict[Capability, CapabilitySnapshot]:
    """Honest MEDIA/STORAGE capability state for exactly the ports these six
    routes depend on.

    A provider being present only means an adapter is registered, not that
    it is production-ready -- nothing here has recorded runtime evidence, so
    every declared port stays at the least-trusted `Maturity.EXPERIMENTAL`,
    exactly like every other undeclared integration in this codebase.
    Registering a deterministic test fake must never read as "available".
    """
    registry = IntegrationMaturityRegistry()
    if providers.caption is not None:
        registry.declare(
            providers.caption.provider_key, Maturity.EXPERIMENTAL, capabilities=frozenset({Capability.MEDIA})
        )
    if providers.tts is not None:
        registry.declare(providers.tts.provider_key, Maturity.EXPERIMENTAL, capabilities=frozenset({Capability.MEDIA}))
    if providers.video is not None:
        registry.declare(
            providers.video.provider_key, Maturity.EXPERIMENTAL, capabilities=frozenset({Capability.MEDIA})
        )
    if providers.storage is not None:
        registry.declare("content_storage", Maturity.EXPERIMENTAL, capabilities=frozenset({Capability.STORAGE}))
    return registry.capability_snapshot()


_ProviderT = TypeVar("_ProviderT")


def _require(provider: _ProviderT | None, route: MediaRoute) -> _ProviderT:
    if provider is None:
        raise ContentProductionError(
            ContentErrorCode.UNKNOWN_PROVIDER,
            f"{route.value} has no {MEDIA_ROUTE_PORT[route]} adapter registered",
        )
    return provider


def dispatch_caption(providers: MediaProviders, text: str, *, idempotency_key: str) -> str:
    provider = _require(providers.caption, MediaRoute.CAPTION)
    return provider.generate(text, idempotency_key=idempotency_key)


def dispatch_tts(providers: MediaProviders, text: str, *, idempotency_key: str) -> str:
    provider = _require(providers.tts, MediaRoute.TTS)
    return provider.generate(text, idempotency_key=idempotency_key)


def dispatch_video_stock(
    providers: MediaProviders, request: VideoGenerationRequest, *, idempotency_key: str
) -> VideoGenerationResult:
    """`/video/stock` is one adapter behind `VideoGenerationProvider`, not a
    separate concern (parity_matrix.py's own note) -- the same dispatch any
    other video adapter would go through."""
    provider = _require(providers.video, MediaRoute.VIDEO_STOCK)
    provider.validate_request(request)
    return provider.create_job(request, idempotency_key)


_UNIQUALIZABLE_STAGES = frozenset({LineageStage.MASTER, LineageStage.REVISION, LineageStage.PLATFORM_VARIANT})


def derive_account_editions(
    source: ContentArtifact,
    targets: tuple[AccountEditionTarget, ...],
    *,
    scope_resolver: MediaScopeResolver | None = None,
) -> tuple[ContentArtifact, ...]:
    """Pure Core operation: produce one `ACCOUNT_EDITION` artifact per target
    account from an existing artifact -- the "account_edition lineage stage"
    `parity_matrix.py` names as `/video/uniqualize`'s real successor.

    No ffmpeg jitter, no provider call, no randomness: a bit-identical
    payload with a distinct `artifact_id`/`account_id`/`provenance` per
    account, matching how `ContentProductionPipeline.produce()` already
    derives editions for a fresh blueprint. `artifact_id` is a deterministic
    hash of `(source, account_id)`, so calling this twice for the same pair
    is idempotent rather than piling up duplicates -- the same dedup
    property the legacy uniqualizer enforces ("don't repeat an account that
    already has a live copy"), here for free instead of tracked separately.
    """
    if source.stage not in _UNIQUALIZABLE_STAGES:
        raise ContentProductionError(
            ContentErrorCode.ARTIFACT_INVALID, "only a master, revision or platform variant can be uniqualized"
        )
    if not targets:
        raise ContentProductionError(ContentErrorCode.INVALID_BLUEPRINT, "at least one target account is required")
    if len({target.account_id for target in targets}) != len(targets):
        raise ContentProductionError(ContentErrorCode.INVALID_BLUEPRINT, "target accounts must be unique")
    source_scope = MediaScope(source.workspace_id, source.project_id, source.subproject_id)
    if any(target.scope != source_scope for target in targets):
        raise ContentProductionError(
            ContentErrorCode.ARTIFACT_INVALID,
            "target account is outside the source project scope",
        )
    resolver = _require_resolver(scope_resolver)
    for target in targets:
        _require_resolved_scope(
            _resolve_scope(resolver, target.account_id, account=True),
            source_scope,
            "target account is not owned by the source project",
        )

    editions = []
    for target in targets:
        account_id = target.account_id
        artifact_id = hashlib.sha256(
            f"{LineageStage.ACCOUNT_EDITION}:{source.artifact_id}:{account_id}".encode()
        ).hexdigest()[:24]
        editions.append(
            replace(
                source,
                artifact_id=artifact_id,
                stage=LineageStage.ACCOUNT_EDITION,
                parent_id=source.artifact_id,
                account_id=account_id,
                changed_variables=("account_id",),
                provenance=(*source.provenance, "uniqualize"),
                similarity_score=20,
            )
        )
    return tuple(editions)


def _delete_one(provider: ContentStoragePort, storage_ref: str) -> None:
    try:
        confirmed = provider.delete(storage_ref)
    except ContentProductionError:
        raise
    except Exception as exc:
        raise ContentProductionError(
            ContentErrorCode.PROVIDER_UNAVAILABLE,
            "storage deletion failed",
            retryable=True,
        ) from exc
    if confirmed is not True:
        raise ContentProductionError(ContentErrorCode.ARTIFACT_INVALID, "storage deletion was not confirmed")


def _require_scope(actual: MediaScope, expected: MediaScope) -> None:
    if actual != expected:
        raise ContentProductionError(
            ContentErrorCode.ARTIFACT_INVALID, "storage reference is outside the project scope"
        )


def _require_resolver(resolver: MediaScopeResolver | None) -> MediaScopeResolver:
    if resolver is None:
        raise ContentProductionError(ContentErrorCode.UNKNOWN_PROVIDER, "media scope resolver is not registered")
    return resolver


def _require_resolved_scope(actual: MediaScope | None, expected: MediaScope, message: str) -> None:
    if actual != expected:
        raise ContentProductionError(ContentErrorCode.ARTIFACT_INVALID, message)


def _resolve_scope(resolver: MediaScopeResolver, identifier: str, *, account: bool) -> MediaScope | None:
    try:
        return resolver.account_scope(identifier) if account else resolver.storage_scope(identifier)
    except ContentProductionError:
        raise
    except Exception as exc:
        raise ContentProductionError(
            ContentErrorCode.PROVIDER_UNAVAILABLE,
            "media scope resolution failed",
            retryable=True,
        ) from exc


def dispatch_video_delete(providers: MediaProviders, storage_ref: ScopedStorageRef, *, scope: MediaScope) -> None:
    provider = _require(providers.storage, MediaRoute.VIDEO_DELETE)
    _require_scope(storage_ref.scope, scope)
    resolver = _require_resolver(providers.scope_resolver)
    _require_resolved_scope(
        _resolve_scope(resolver, storage_ref.storage_ref, account=False),
        scope,
        "storage reference is not owned by the project scope",
    )
    _delete_one(provider, storage_ref.storage_ref)


def dispatch_video_cleanup_expired(
    providers: MediaProviders,
    storage_refs: tuple[ScopedStorageRef, ...],
    *,
    scope: MediaScope,
) -> tuple[str, ...]:
    """Best-effort bulk delete, matching the legacy cron's own semantics: one
    failure does not block the rest. Returns exactly the refs that were
    actually deleted -- never the full input list, so a caller cannot read a
    partial cleanup as a complete one."""
    provider = _require(providers.storage, MediaRoute.VIDEO_CLEANUP_EXPIRED)
    resolver = _require_resolver(providers.scope_resolver)
    deleted: list[str] = []
    for ref in storage_refs:
        try:
            _require_scope(ref.scope, scope)
            _require_resolved_scope(
                _resolve_scope(resolver, ref.storage_ref, account=False),
                scope,
                "storage reference is not owned by the project scope",
            )
            _delete_one(provider, ref.storage_ref)
        except ContentProductionError:
            continue
        deleted.append(ref.storage_ref)
    return tuple(deleted)
