from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from ubt_os.api.money_contracts import Money
from ubt_os.core.content_production_core import (
    Claim,
    ContentBlueprint,
    ContentErrorCode,
    ContentJobState,
    ContentPolicy,
    ContentProductionError,
    ContentProductionPipeline,
    ContentExperiment,
    ExperimentResult,
    DeterministicTextProvider,
    DeterministicVideoProvider,
    DeterministicStringProvider,
    InMemoryContentStorage,
    LineageStage,
    ModerationStatus,
    FakeProviderRegistry,
    VideoGenerationRequest,
    ExperimentState,
    serialize_observation,
)


def blueprint(*, accounts: tuple[str, ...] = ("account-a", "account-b")) -> ContentBlueprint:
    return ContentBlueprint(
        blueprint_id="bp-1",
        workspace_id="ws-1",
        project_id="project-1",
        subproject_id="sub-ru",
        title="A safe campaign",
        brief="Explain the verified product benefit in a concise, useful way.",
        claims=(Claim("The product reduces setup time", ("evidence-1",)),),
        platform="short-video",
        account_ids=accounts,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def pipeline(text: DeterministicTextProvider | None = None) -> ContentProductionPipeline:
    text_provider = text or DeterministicTextProvider()
    return ContentProductionPipeline(FakeProviderRegistry(text=text_provider, video=DeterministicVideoProvider(), image=DeterministicStringProvider("image"), tts=DeterministicStringProvider("tts"), caption=DeterministicStringProvider("caption"), storage=InMemoryContentStorage()))


def test_deterministic_pipeline_creates_complete_lineage_and_unique_editions() -> None:
    run = pipeline()
    result = run.produce(blueprint(), idempotency_key="job-1")
    assert result.state is ContentJobState.SUCCEEDED
    lineage = run.lineage(result)
    assert [item.stage for item in lineage] == [
        LineageStage.BLUEPRINT,
        LineageStage.MASTER,
        LineageStage.REVISION,
        LineageStage.PLATFORM_VARIANT,
        LineageStage.ACCOUNT_EDITION,
        LineageStage.ACCOUNT_EDITION,
    ]
    assert len({item.content_hash for item in lineage[-2:]}) == 2
    assert lineage[-1].project_id == "project-1"
    assert lineage[-1].workspace_id == "ws-1"


def test_duplicate_idempotency_returns_same_job_without_duplicate_artifacts() -> None:
    run = pipeline()
    first = run.produce(blueprint(), idempotency_key="same")
    second = run.produce(blueprint(), idempotency_key="same")
    assert second == first
    assert len(run.artifacts) == len(first.artifact_ids)


def test_same_blueprint_id_in_different_projects_cannot_share_lineage() -> None:
    run = pipeline()
    first = run.produce(blueprint(), idempotency_key="project-a")
    second = run.produce(
        replace(blueprint(), project_id="project-b"), idempotency_key="project-b"
    )
    assert set(first.artifact_ids).isdisjoint(second.artifact_ids)
    assert all(item.project_id == "project-1" for item in run.lineage(first))
    assert all(item.project_id == "project-b" for item in run.lineage(second))


def test_claim_without_evidence_fails_closed() -> None:
    run = pipeline()
    unsafe = replace(blueprint(), claims=(Claim("unsupported claim"),))
    result = run.produce(unsafe, idempotency_key="unsafe")
    assert result.state is ContentJobState.FAILED_TERMINAL
    assert result.error_code is ContentErrorCode.UNSUPPORTED_CLAIM


def test_prohibited_policy_fails_closed_before_provider_call() -> None:
    text = DeterministicTextProvider()
    run = ContentProductionPipeline(
        FakeProviderRegistry(text=text, video=DeterministicVideoProvider()),
        policy=ContentPolicy(prohibited_terms=("guaranteed cure",)),
    )
    unsafe = replace(blueprint(), brief="This is a guaranteed cure for every condition.")
    result = run.produce(unsafe, idempotency_key="prohibited")
    assert result.state is ContentJobState.FAILED_TERMINAL
    assert result.error_code is ContentErrorCode.POLICY_PROHIBITED
    assert text.calls == 0


def test_partial_provider_failure_is_retryable_and_visible() -> None:
    text = DeterministicTextProvider(fail_attempts=1)
    run = pipeline(text)
    failed = run.produce(blueprint(), idempotency_key="retry")
    assert failed.state is ContentJobState.FAILED_RETRYABLE
    assert failed.error_code is ContentErrorCode.PROVIDER_UNAVAILABLE
    succeeded = run.retry(blueprint(), idempotency_key="retry")
    assert succeeded.state is ContentJobState.SUCCEEDED
    assert succeeded.attempts == 2


def test_unknown_free_text_provider_is_rejected() -> None:
    result = pipeline().produce(blueprint(), idempotency_key="unknown", text_provider="vendor-from-user-input")
    assert result.state is ContentJobState.FAILED_TERMINAL
    assert result.error_code is ContentErrorCode.UNKNOWN_PROVIDER


def test_video_contract_normalizes_quality_speed_cost_and_moderation() -> None:
    provider = DeterministicVideoProvider()
    request = VideoGenerationRequest(
        job_id="video-1",
        workspace_id="ws-1",
        project_id="project-1",
        blueprint_id="bp-1",
        prompt="safe product demonstration",
        width=1920,
        height=1080,
        duration_ms=5_000,
        max_cost=Money(amount=500, scale=0, currency="USDT"),
    )
    result = provider.create_job(request, "video-idempotency")
    assert result.observation.provider_key == "test.video"
    assert result.observation.model_profile == "default"
    assert result.observation.requested_duration_ms == 5_000
    assert result.observation.delivered_duration_ms == 5_000
    assert result.observation.requested_format == "mp4"
    assert result.observation.delivered_format == "mp4"
    assert result.observation.total_ms == 8
    assert result.observation.final_cost == request.max_cost
    assert result.observation.moderation is ModerationStatus.PASSED
    assert '"quality_score": 80' in serialize_observation(result.observation)


def test_video_provider_failure_is_normalized_and_retryable() -> None:
    provider = DeterministicVideoProvider(fail_attempts=1)
    request = VideoGenerationRequest("video-1", "ws-1", "project-1", "bp-1", "prompt", 16, 16, 100)
    with pytest.raises(ContentProductionError) as exc:
        provider.create_job(request, "video-idempotency")
    assert exc.value.code is ContentErrorCode.PROVIDER_UNAVAILABLE
    assert exc.value.retryable


def test_video_pipeline_retry_preserves_scope_and_attempt_history() -> None:
    video = DeterministicVideoProvider(fail_attempts=1)
    run = ContentProductionPipeline(FakeProviderRegistry(text=DeterministicTextProvider(), video=video))
    request = VideoGenerationRequest("video-retry", "ws-1", "project-1", "bp-1", "prompt", 16, 16, 100)
    with pytest.raises(ContentProductionError):
        run.generate_video(blueprint(), request, idempotency_key="video-retry")
    result = run.retry_video(blueprint(), request, idempotency_key="video-retry")
    assert result.observation.moderation is ModerationStatus.PASSED
    assert next(job for key, job in run.jobs.items() if key.startswith("video:")).attempts == 2


def test_video_pipeline_is_idempotent_and_records_cost_once() -> None:
    run = pipeline()
    request = VideoGenerationRequest(
        "video-1", "ws-1", "project-1", "bp-1", "prompt", 16, 16, 100,
        max_cost=Money(amount=12, scale=0, currency="USD"),
    )
    first = run.generate_video(blueprint(), request, idempotency_key="video-1")
    second = run.generate_video(blueprint(), request, idempotency_key="video-1")
    job = next(job for key, job in run.jobs.items() if key.startswith("video:"))
    assert first.provider_job_id == second.provider_job_id
    assert len(job.cost_events) == 1


def test_idempotency_namespace_isolated_and_video_scope_mismatch_fails() -> None:
    run = pipeline()
    first = run.produce(blueprint(), idempotency_key="same")
    other = run.produce(replace(blueprint(), project_id="project-2"), idempotency_key="same")
    assert first.artifact_ids != other.artifact_ids
    request = VideoGenerationRequest("video-2", "ws-1", "project-2", "bp-1", "prompt", 16, 16, 100)
    with pytest.raises(ContentProductionError) as exc:
        run.generate_video(blueprint(), request, idempotency_key="video-2")
    assert exc.value.code is ContentErrorCode.INVALID_BLUEPRINT

    request_a = VideoGenerationRequest("same-video", "ws-1", "project-1", "bp-1", "prompt", 16, 16, 100)
    request_b = replace(request_a, project_id="project-2")
    run.generate_video(blueprint(), request_a, idempotency_key="same-video")
    run.generate_video(replace(blueprint(), project_id="project-2"), request_b, idempotency_key="same-video")
    video_artifacts = [job.artifact_ids[0] for key, job in run.jobs.items() if key.startswith("video:") and job.state is ContentJobState.SUCCEEDED]
    assert len(video_artifacts) == 2 and video_artifacts[0] != video_artifacts[1]


def test_retry_rejects_changed_scope_fingerprint() -> None:
    run = pipeline(DeterministicTextProvider(fail_attempts=1))
    run.produce(blueprint(), idempotency_key="retry-scope")
    with pytest.raises(ContentProductionError) as exc:
        run.retry(replace(blueprint(), project_id="other"), idempotency_key="retry-scope")
    assert exc.value.code is ContentErrorCode.DUPLICATE_JOB


def test_experiment_has_immutable_hypothesis_and_variants() -> None:
    run = pipeline()
    experiment = run.create_experiment(ContentExperiment("exp-1", "ws-1", "project-1", "Hook A wins", "hook", ("a", "b")))
    assert experiment.state is ExperimentState.DRAFT
    assert run.create_experiment(experiment) == experiment
    started = run.start_experiment("exp-1", workspace_id="ws-1", project_id="project-1")
    assert started.state is ExperimentState.RUNNING
    assert run.record_experiment_result(ExperimentResult("exp-1", "a", "ctr", 0.2, datetime(2026, 1, 1, tzinfo=UTC), "ws-1", "project-1")).value == 0.2
    assert run.stop_experiment("exp-1", workspace_id="ws-1", project_id="project-1").state is ExperimentState.COMPLETED
    with pytest.raises(ContentProductionError):
        run.create_experiment(replace(experiment, hypothesis="changed"))


def test_closed_media_ports_and_validation_are_provider_neutral() -> None:
    run = pipeline()
    assert run.generate_image(blueprint(), prompt="scene", idempotency_key="img").startswith("IMAGE:")
    assert run.generate_tts(blueprint(), "voice text", idempotency_key="tts").startswith("TTS:")
    assert run.generate_caption(blueprint(), "caption text", idempotency_key="caption").startswith("CAPTION:")
    with pytest.raises(ContentProductionError) as exc:
        run.generate_image(blueprint(), prompt="scene", idempotency_key="img-unknown", image_provider="unregistered")
    assert exc.value.code is ContentErrorCode.UNKNOWN_PROVIDER
    assert run.generate_image(blueprint(), prompt="scene", idempotency_key="img") == run.generate_image(blueprint(), prompt="scene", idempotency_key="img")


def test_unmoderated_artifact_cannot_pass_validation() -> None:
    run = pipeline()
    result = run.produce(blueprint(), idempotency_key="moderation")
    with pytest.raises(ContentProductionError) as exc:
        run.validate(run.artifacts[result.artifact_ids[0]])
    assert exc.value.code is ContentErrorCode.MODERATION_REJECTED


def test_storage_fake_is_checksum_keyed_and_cleanup_is_explicit() -> None:
    storage = InMemoryContentStorage()
    checksum = hashlib.sha256(b"payload").hexdigest()
    ref = storage.put("artifact-1", "payload", content_hash=checksum)
    assert ref.endswith(f"artifact-1/{checksum}")
    with pytest.raises(ContentProductionError):
        storage.put("artifact-1", "different", content_hash="hash-2")
    storage.delete(ref)
    assert storage.objects == {}
