"""Canonical Core landing for the legacy media routes.

Mirrors `tests/test_legacy_risk_parity.py`'s own discipline: a route with no
provider registered must raise the same typed, honest error every other
unregistered port call in this codebase raises -- never a fabricated
success -- and a registered deterministic fake must never be reported as a
production-ready capability.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from ubt_os.core.content_production_core import (
    Claim,
    ContentArtifact,
    ContentErrorCode,
    ContentProductionError,
    DeterministicStringProvider,
    DeterministicVideoProvider,
    InMemoryContentStorage,
    LineageStage,
    VideoGenerationRequest,
)
from ubt_os.core.failure_model import Capability
from ubt_os.core.media_route_parity import (
    AccountEditionTarget,
    MEDIA_ROUTE_CAPABILITY,
    MEDIA_ROUTE_PORT,
    MediaScope,
    MediaProviders,
    MediaRoute,
    ScopedStorageRef,
    derive_account_editions,
    dispatch_caption,
    dispatch_tts,
    dispatch_video_cleanup_expired,
    dispatch_video_delete,
    dispatch_video_stock,
    media_capability_snapshot,
)
from ubt_os.core.parity_matrix import PARITY_MATRIX


@dataclass
class _ScopeResolver:
    accounts: dict[str, MediaScope]
    storage: dict[str, MediaScope]

    def account_scope(self, account_id: str) -> MediaScope | None:
        return self.accounts.get(account_id)

    def storage_scope(self, storage_ref: str) -> MediaScope | None:
        return self.storage.get(storage_ref)


# --- route/port/capability tables are complete and consistent ---------------


def test_every_media_route_has_a_named_port_and_capability() -> None:
    for route in MediaRoute:
        assert route in MEDIA_ROUTE_PORT
        assert route in MEDIA_ROUTE_CAPABILITY


def test_parity_matrix_successor_names_match_this_module_for_every_route() -> None:
    """Drift protection: if parity_matrix.py's successor text changes without
    updating this module (or vice versa), this test catches it."""
    for route in MediaRoute:
        entry = PARITY_MATRIX[route.value]
        assert entry.successor is not None
        assert "content_production_core" in entry.successor
        assert MEDIA_ROUTE_PORT[route].split(".")[0] in entry.successor


# --- no-false-success: an unregistered port always raises, never succeeds ---


def test_caption_and_tts_raise_unknown_provider_when_unregistered() -> None:
    providers = MediaProviders()
    with pytest.raises(ContentProductionError) as excinfo:
        dispatch_caption(providers, "hello", idempotency_key="k1")
    assert excinfo.value.code is ContentErrorCode.UNKNOWN_PROVIDER

    with pytest.raises(ContentProductionError) as excinfo:
        dispatch_tts(providers, "hello", idempotency_key="k1")
    assert excinfo.value.code is ContentErrorCode.UNKNOWN_PROVIDER


def test_video_stock_raises_unknown_provider_when_unregistered() -> None:
    providers = MediaProviders()
    request = VideoGenerationRequest(
        "job-1", "workspace-a", "project-a", "blueprint-1", "a stock clip", 1080, 1920, 5_000
    )
    with pytest.raises(ContentProductionError) as excinfo:
        dispatch_video_stock(providers, request, idempotency_key="k1")
    assert excinfo.value.code is ContentErrorCode.UNKNOWN_PROVIDER


def test_video_delete_and_cleanup_raise_unknown_provider_when_unregistered() -> None:
    providers = MediaProviders()
    scope = MediaScope("workspace-a", "project-a", "subproject-a")
    storage_ref = ScopedStorageRef("memory://content/x/y", scope)
    with pytest.raises(ContentProductionError) as excinfo:
        dispatch_video_delete(providers, storage_ref, scope=scope)
    assert excinfo.value.code is ContentErrorCode.UNKNOWN_PROVIDER

    with pytest.raises(ContentProductionError) as excinfo:
        dispatch_video_cleanup_expired(providers, (storage_ref,), scope=scope)
    assert excinfo.value.code is ContentErrorCode.UNKNOWN_PROVIDER


# --- a registered provider is actually called, correctly -------------------


def test_caption_and_tts_delegate_to_the_registered_provider() -> None:
    providers = MediaProviders(caption=DeterministicStringProvider("caption"), tts=DeterministicStringProvider("tts"))
    assert dispatch_caption(providers, "hello world", idempotency_key="k1") == "CAPTION:k1:hello world"
    assert dispatch_tts(providers, "hello world", idempotency_key="k1") == "TTS:k1:hello world"


def test_video_stock_delegates_to_the_registered_provider() -> None:
    providers = MediaProviders(video=DeterministicVideoProvider())
    request = VideoGenerationRequest(
        "job-1", "workspace-a", "project-a", "blueprint-1", "a stock clip", 1080, 1920, 5_000
    )
    result = dispatch_video_stock(providers, request, idempotency_key="k1")
    assert result.provider_job_id == "remote-test-job-k1"


def test_video_delete_calls_the_registered_storage_provider() -> None:
    storage = InMemoryContentStorage()
    ref = storage.put("artifact-1", "payload", content_hash=__import__("hashlib").sha256(b"payload").hexdigest())
    scope = MediaScope("workspace-a", "project-a", "subproject-a")
    providers = MediaProviders(
        storage=storage,
        scope_resolver=_ScopeResolver(accounts={}, storage={ref: scope}),
    )
    dispatch_video_delete(providers, ScopedStorageRef(ref, scope), scope=scope)
    assert "artifact-1" not in storage.objects


class _FlakyStorage:
    """delete() succeeds for every ref except one -- exercises the
    best-effort, one-failure-does-not-block-the-rest cleanup path."""

    def __init__(self, failing_ref: str) -> None:
        self.failing_ref = failing_ref
        self.deleted: list[str] = []

    def put(self, artifact_id: str, payload: str, *, content_hash: str) -> str:  # pragma: no cover - unused
        raise NotImplementedError

    def delete(self, storage_ref: str) -> bool:
        if storage_ref == self.failing_ref:
            raise ContentProductionError(ContentErrorCode.ARTIFACT_INVALID, "storage refused this ref")
        self.deleted.append(storage_ref)
        return True


def test_cleanup_expired_is_best_effort_and_reports_only_what_was_actually_deleted() -> None:
    storage = _FlakyStorage(failing_ref="memory://content/bad/x")
    scope = MediaScope("workspace-a", "project-a", "subproject-a")
    refs = tuple(
        ScopedStorageRef(ref, scope)
        for ref in ("memory://content/good-1/x", "memory://content/bad/x", "memory://content/good-2/x")
    )
    providers = MediaProviders(
        storage=storage,
        scope_resolver=_ScopeResolver(accounts={}, storage={ref.storage_ref: scope for ref in refs}),
    )
    deleted = dispatch_video_cleanup_expired(providers, refs, scope=scope)
    assert deleted == ("memory://content/good-1/x", "memory://content/good-2/x")
    assert storage.deleted == ["memory://content/good-1/x", "memory://content/good-2/x"]


# --- account-edition derivation is pure and matches uniqualize semantics ----


def _variant_artifact(**overrides) -> ContentArtifact:
    payload = overrides.pop("payload", "variant payload")
    import hashlib

    base = dict(
        artifact_id="variant-1",
        stage=LineageStage.PLATFORM_VARIANT,
        parent_id="revision-1",
        workspace_id="workspace-a",
        project_id="project-a",
        subproject_id="subproject-a",
        content_hash=hashlib.sha256(payload.encode()).hexdigest(),
        payload=payload,
        claims=(Claim("clean skin"),),
        provenance=("blueprint-1", "test.text"),
    )
    base.update(overrides)
    return ContentArtifact(**base)


def test_derive_account_editions_produces_one_artifact_per_account() -> None:
    source = _variant_artifact()
    scope = MediaScope(source.workspace_id, source.project_id, source.subproject_id)
    resolver = _ScopeResolver(accounts={"acc-1": scope, "acc-2": scope}, storage={})
    editions = derive_account_editions(
        source,
        (AccountEditionTarget("acc-1", scope), AccountEditionTarget("acc-2", scope)),
        scope_resolver=resolver,
    )
    assert len(editions) == 2
    assert {edition.account_id for edition in editions} == {"acc-1", "acc-2"}
    for edition in editions:
        assert edition.stage is LineageStage.ACCOUNT_EDITION
        assert edition.parent_id == source.artifact_id
        assert edition.payload == source.payload
        assert edition.changed_variables == ("account_id",)
        assert "uniqualize" in edition.provenance


def test_derive_account_editions_is_idempotent_per_source_and_account() -> None:
    source = _variant_artifact()
    scope = MediaScope(source.workspace_id, source.project_id, source.subproject_id)
    target = (AccountEditionTarget("acc-1", scope),)
    resolver = _ScopeResolver(accounts={"acc-1": scope}, storage={})
    first = derive_account_editions(source, target, scope_resolver=resolver)
    second = derive_account_editions(source, target, scope_resolver=resolver)
    assert first[0].artifact_id == second[0].artifact_id


def test_derive_account_editions_rejects_a_source_that_is_already_an_edition() -> None:
    source = _variant_artifact(stage=LineageStage.ACCOUNT_EDITION, account_id="acc-1", parent_id="variant-1")
    scope = MediaScope(source.workspace_id, source.project_id, source.subproject_id)
    resolver = _ScopeResolver(accounts={"acc-2": scope}, storage={})
    with pytest.raises(ContentProductionError) as excinfo:
        derive_account_editions(source, (AccountEditionTarget("acc-2", scope),), scope_resolver=resolver)
    assert excinfo.value.code is ContentErrorCode.ARTIFACT_INVALID


def test_derive_account_editions_rejects_empty_or_duplicate_targets() -> None:
    source = _variant_artifact()
    scope = MediaScope(source.workspace_id, source.project_id, source.subproject_id)
    resolver = _ScopeResolver(accounts={"acc-1": scope}, storage={})
    with pytest.raises(ContentProductionError):
        derive_account_editions(source, ())
    with pytest.raises(ContentProductionError):
        derive_account_editions(
            source,
            (AccountEditionTarget("acc-1", scope), AccountEditionTarget("acc-1", scope)),
            scope_resolver=resolver,
        )


def test_derive_account_editions_rejects_cross_project_targets() -> None:
    source = _variant_artifact()
    source_scope = MediaScope(source.workspace_id, source.project_id, source.subproject_id)
    foreign_scope = MediaScope(source.workspace_id, "project-b", source.subproject_id)
    resolver = _ScopeResolver(accounts={"acc-foreign": foreign_scope}, storage={})
    with pytest.raises(ContentProductionError) as excinfo:
        derive_account_editions(
            source,
            (AccountEditionTarget("acc-foreign", source_scope),),
            scope_resolver=resolver,
        )
    assert excinfo.value.code is ContentErrorCode.ARTIFACT_INVALID
    assert source_scope != foreign_scope


def test_storage_mutations_reject_cross_project_references() -> None:
    storage = InMemoryContentStorage()
    ref = storage.put("artifact-1", "payload", content_hash=__import__("hashlib").sha256(b"payload").hexdigest())
    expected = MediaScope("workspace-a", "project-a", "subproject-a")
    foreign = MediaScope("workspace-a", "project-b", "subproject-a")
    providers = MediaProviders(
        storage=storage,
        scope_resolver=_ScopeResolver(accounts={}, storage={ref: foreign}),
    )
    with pytest.raises(ContentProductionError) as excinfo:
        dispatch_video_delete(providers, ScopedStorageRef(ref, expected), scope=expected)
    assert excinfo.value.code is ContentErrorCode.ARTIFACT_INVALID
    assert "artifact-1" in storage.objects


def test_storage_delete_requires_positive_confirmation() -> None:
    storage = InMemoryContentStorage()
    scope = MediaScope("workspace-a", "project-a", "subproject-a")
    ref = "memory://content/missing/" + "0" * 64
    providers = MediaProviders(
        storage=storage,
        scope_resolver=_ScopeResolver(accounts={}, storage={ref: scope}),
    )
    with pytest.raises(ContentProductionError) as excinfo:
        dispatch_video_delete(
            providers,
            ScopedStorageRef(ref, scope),
            scope=scope,
        )
    assert excinfo.value.code is ContentErrorCode.ARTIFACT_INVALID


def test_cleanup_normalizes_unexpected_storage_errors() -> None:
    class BrokenStorage(_FlakyStorage):
        def delete(self, storage_ref: str) -> bool:
            raise TimeoutError("provider detail must not escape")

    scope = MediaScope("workspace-a", "project-a", "subproject-a")
    refs = (ScopedStorageRef("memory://content/error/x", scope),)
    providers = MediaProviders(
        storage=BrokenStorage("never"),
        scope_resolver=_ScopeResolver(accounts={}, storage={refs[0].storage_ref: scope}),
    )
    assert dispatch_video_cleanup_expired(providers, refs, scope=scope) == ()


def test_cleanup_requires_a_scope_resolver_before_processing_refs() -> None:
    scope = MediaScope("workspace-a", "project-a", "subproject-a")
    refs = (ScopedStorageRef("memory://content/missing/x", scope),)
    with pytest.raises(ContentProductionError) as excinfo:
        dispatch_video_cleanup_expired(MediaProviders(storage=InMemoryContentStorage()), refs, scope=scope)
    assert excinfo.value.code is ContentErrorCode.UNKNOWN_PROVIDER


def test_scope_resolver_failures_are_normalized() -> None:
    class BrokenResolver(_ScopeResolver):
        def account_scope(self, account_id: str) -> MediaScope | None:
            raise TimeoutError("resolver detail must not escape")

        def storage_scope(self, storage_ref: str) -> MediaScope | None:
            raise TimeoutError("resolver detail must not escape")

    source = _variant_artifact()
    scope = MediaScope(source.workspace_id, source.project_id, source.subproject_id)
    resolver = BrokenResolver(accounts={}, storage={})
    with pytest.raises(ContentProductionError) as excinfo:
        derive_account_editions(
            source,
            (AccountEditionTarget("acc-1", scope),),
            scope_resolver=resolver,
        )
    assert excinfo.value.code is ContentErrorCode.PROVIDER_UNAVAILABLE

    storage = InMemoryContentStorage()
    ref = storage.put("artifact-1", "payload", content_hash=__import__("hashlib").sha256(b"payload").hexdigest())
    with pytest.raises(ContentProductionError) as excinfo:
        dispatch_video_delete(
            MediaProviders(storage=storage, scope_resolver=resolver),
            ScopedStorageRef(ref, scope),
            scope=scope,
        )
    assert excinfo.value.code is ContentErrorCode.PROVIDER_UNAVAILABLE

    refs = (ScopedStorageRef("memory://content/error/x", scope),)
    assert (
        dispatch_video_cleanup_expired(
            MediaProviders(storage=_FlakyStorage("never"), scope_resolver=resolver),
            refs,
            scope=scope,
        )
        == ()
    )


# --- honest planned/unavailable capability state, no invented taxonomy -----


def test_capability_snapshot_with_nothing_registered_is_honestly_unavailable() -> None:
    snapshot = media_capability_snapshot(MediaProviders())
    for capability in (Capability.MEDIA, Capability.STORAGE):
        assert snapshot[capability].available is False
        assert snapshot[capability].requires_external is True
        assert snapshot[capability].reason == "no_integration_registered"


def test_capability_snapshot_with_a_fake_registered_is_still_not_available() -> None:
    """Registering a deterministic test fake wires the port; it does not
    make the capability production-ready -- no recorded runtime evidence
    exists, so it stays EXPERIMENTAL and therefore unavailable, honestly."""
    providers = MediaProviders(
        caption=DeterministicStringProvider("caption"),
        video=DeterministicVideoProvider(),
        storage=InMemoryContentStorage(),
    )
    snapshot = media_capability_snapshot(providers)
    assert snapshot[Capability.MEDIA].available is False
    assert snapshot[Capability.MEDIA].reason == "capability_unavailable"
    assert "test.caption" in snapshot[Capability.MEDIA].blocking
    assert "test.video" in snapshot[Capability.MEDIA].blocking
    assert snapshot[Capability.STORAGE].available is False
    assert snapshot[Capability.STORAGE].reason == "capability_unavailable"


# --- provider neutrality -----------------------------------------------------


def test_the_module_names_no_platform_or_provider() -> None:
    from pathlib import Path

    source = Path("ubt_os/core/media_route_parity.py").read_text(encoding="utf-8").lower()
    for name in (
        "tiktok",
        "instagram",
        "facebook",
        "youtube",
        "pinterest",
        "telegram",
        "publer",
        "higgsfield",
        "coremind",
        "supabase",
    ):
        assert name not in source
