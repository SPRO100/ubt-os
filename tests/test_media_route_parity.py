"""Canonical Core landing for the legacy media routes.

Mirrors `tests/test_legacy_risk_parity.py`'s own discipline: a route with no
provider registered must raise the same typed, honest error every other
unregistered port call in this codebase raises -- never a fabricated
success -- and a registered deterministic fake must never be reported as a
production-ready capability.
"""
from __future__ import annotations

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
    MEDIA_ROUTE_CAPABILITY,
    MEDIA_ROUTE_PORT,
    MediaProviders,
    MediaRoute,
    derive_account_editions,
    dispatch_caption,
    dispatch_tts,
    dispatch_video_cleanup_expired,
    dispatch_video_delete,
    dispatch_video_stock,
    media_capability_snapshot,
)
from ubt_os.core.parity_matrix import PARITY_MATRIX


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
    request = VideoGenerationRequest("job-1", "workspace-a", "project-a", "blueprint-1", "a stock clip", 1080, 1920, 5_000)
    with pytest.raises(ContentProductionError) as excinfo:
        dispatch_video_stock(providers, request, idempotency_key="k1")
    assert excinfo.value.code is ContentErrorCode.UNKNOWN_PROVIDER


def test_video_delete_and_cleanup_raise_unknown_provider_when_unregistered() -> None:
    providers = MediaProviders()
    with pytest.raises(ContentProductionError) as excinfo:
        dispatch_video_delete(providers, "memory://content/x/y")
    assert excinfo.value.code is ContentErrorCode.UNKNOWN_PROVIDER

    with pytest.raises(ContentProductionError) as excinfo:
        dispatch_video_cleanup_expired(providers, ("memory://content/x/y",))
    assert excinfo.value.code is ContentErrorCode.UNKNOWN_PROVIDER


# --- a registered provider is actually called, correctly -------------------


def test_caption_and_tts_delegate_to_the_registered_provider() -> None:
    providers = MediaProviders(caption=DeterministicStringProvider("caption"), tts=DeterministicStringProvider("tts"))
    assert dispatch_caption(providers, "hello world", idempotency_key="k1") == "CAPTION:k1:hello world"
    assert dispatch_tts(providers, "hello world", idempotency_key="k1") == "TTS:k1:hello world"


def test_video_stock_delegates_to_the_registered_provider() -> None:
    providers = MediaProviders(video=DeterministicVideoProvider())
    request = VideoGenerationRequest("job-1", "workspace-a", "project-a", "blueprint-1", "a stock clip", 1080, 1920, 5_000)
    result = dispatch_video_stock(providers, request, idempotency_key="k1")
    assert result.provider_job_id == "remote-test-job-k1"


def test_video_delete_calls_the_registered_storage_provider() -> None:
    storage = InMemoryContentStorage()
    ref = storage.put("artifact-1", "payload", content_hash=__import__("hashlib").sha256(b"payload").hexdigest())
    providers = MediaProviders(storage=storage)
    dispatch_video_delete(providers, ref)
    assert "artifact-1" not in storage.objects


class _FlakyStorage:
    """delete() succeeds for every ref except one -- exercises the
    best-effort, one-failure-does-not-block-the-rest cleanup path."""

    def __init__(self, failing_ref: str) -> None:
        self.failing_ref = failing_ref
        self.deleted: list[str] = []

    def put(self, artifact_id: str, payload: str, *, content_hash: str) -> str:  # pragma: no cover - unused
        raise NotImplementedError

    def delete(self, storage_ref: str) -> None:
        if storage_ref == self.failing_ref:
            raise ContentProductionError(ContentErrorCode.ARTIFACT_INVALID, "storage refused this ref")
        self.deleted.append(storage_ref)


def test_cleanup_expired_is_best_effort_and_reports_only_what_was_actually_deleted() -> None:
    storage = _FlakyStorage(failing_ref="memory://content/bad/x")
    providers = MediaProviders(storage=storage)
    refs = ("memory://content/good-1/x", "memory://content/bad/x", "memory://content/good-2/x")
    deleted = dispatch_video_cleanup_expired(providers, refs)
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
    editions = derive_account_editions(source, ("acc-1", "acc-2"))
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
    first = derive_account_editions(source, ("acc-1",))
    second = derive_account_editions(source, ("acc-1",))
    assert first[0].artifact_id == second[0].artifact_id


def test_derive_account_editions_rejects_a_source_that_is_already_an_edition() -> None:
    source = _variant_artifact(stage=LineageStage.ACCOUNT_EDITION, account_id="acc-1", parent_id="variant-1")
    with pytest.raises(ContentProductionError) as excinfo:
        derive_account_editions(source, ("acc-2",))
    assert excinfo.value.code is ContentErrorCode.ARTIFACT_INVALID


def test_derive_account_editions_rejects_empty_or_duplicate_targets() -> None:
    source = _variant_artifact()
    with pytest.raises(ContentProductionError):
        derive_account_editions(source, ())
    with pytest.raises(ContentProductionError):
        derive_account_editions(source, ("acc-1", "acc-1"))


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
    for name in ("tiktok", "instagram", "facebook", "youtube", "pinterest", "telegram", "publer", "higgsfield", "coremind", "supabase"):
        assert name not in source
