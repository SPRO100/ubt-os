"""R2 repository-only Project Brain Core acceptance tests."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ubt_os.core.project_brain_core import (
    BrainErrorCode,
    BrainRunState,
    CandidateState,
    DeterministicResearchProvider,
    DocumentSource,
    ProjectBrainCore,
    ResearchRequest,
)

WORKSPACE = "workspace-a"
PROJECT = "project-a"
OTHER_PROJECT = "project-b"


def document(content: str, *, project: str = PROJECT, captured_at: datetime | None = None) -> DocumentSource:
    return DocumentSource(
        source_id=f"source-{content[:5]}",
        workspace_id=WORKSPACE,
        project_id=project,
        source_type="document",
        reference=f"ref:{content[:5]}",
        title="Research document",
        content=content,
        captured_at=captured_at or datetime.now(UTC),
    )


def test_ports_and_deterministic_ingestion_cover_changed_duplicate_stale_and_malicious() -> None:
    core = ProjectBrainCore()
    accepted = core.ingest(document("tourism offer conversion insight"))
    duplicate = core.ingest(document("tourism offer conversion insight"))
    stale = core.ingest(document("old automotive insight", captured_at=datetime.now(UTC) - timedelta(days=800)))
    malicious = core.ingest(document("<script>alert('x')</script>"))
    assert accepted.state is CandidateState.CHANGED
    assert duplicate.state is CandidateState.DUPLICATE
    assert stale.state is CandidateState.STALE
    assert malicious.state is CandidateState.MALICIOUS
    assert malicious.error and malicious.error.code is BrainErrorCode.MALICIOUS_CONTENT


@pytest.mark.parametrize(
    ("state", "error_code", "retryable"),
    [
        (CandidateState.UNAVAILABLE, BrainErrorCode.UNAVAILABLE, False),
        (CandidateState.RATE_LIMITED, BrainErrorCode.RATE_LIMITED, True),
    ],
)
def test_provider_failures_are_normalized(state: CandidateState, error_code: BrainErrorCode, retryable: bool) -> None:
    result = ProjectBrainCore().mark_result(
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        state=state,
        message="provider unavailable in repository test",
    )
    assert result.state is state
    assert result.error and result.error.code is error_code and result.error.retryable is retryable


def test_conflict_is_explicit_and_not_silently_activated() -> None:
    result = ProjectBrainCore().mark_result(
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        state=CandidateState.CONFLICTING,
        message="two sources disagree",
    )
    assert result.state is CandidateState.CONFLICTING
    assert "two sources disagree" in result.data_gaps
    with pytest.raises(ValueError):
        ProjectBrainCore().approve_policy_critical(result, approved=True)


def test_policy_activation_requires_explicit_approval() -> None:
    core = ProjectBrainCore()
    item = core.ingest(document("policy publishing rule"))
    with pytest.raises(PermissionError):
        core.activate_policy(item)
    approved = core.approve_policy_critical(item, approved=True)
    assert core.activate_policy(approved) == item.candidate_id


def test_answer_exposes_ids_provenance_confidence_and_honest_data_gaps() -> None:
    core = ProjectBrainCore()
    item = core.ingest(document("tourism offer conversion insight"))
    answer = core.answer(ResearchRequest(WORKSPACE, PROJECT, "conversion"))
    assert answer.knowledge_ids == (item.candidate_id,)
    assert answer.provenance[0].source_id == item.provenance.source_id  # type: ignore[union-attr]
    assert answer.confidence > 0
    empty = core.answer(ResearchRequest(WORKSPACE, OTHER_PROJECT, "conversion"))
    assert empty.knowledge_ids == ()
    assert "no_verified_knowledge_for_query" in empty.data_gaps


def test_project_isolation_and_optional_provider_are_deterministic() -> None:
    docs = (document("tourism insight", project=PROJECT), document("tourism other", project=OTHER_PROJECT))
    provider = DeterministicResearchProvider(docs)
    found = provider.search(ResearchRequest(WORKSPACE, PROJECT, "tourism"))
    assert len(found) == 1 and found[0].project_id == PROJECT
    core = ProjectBrainCore()
    core.ingest(docs[0])
    assert core.answer(ResearchRequest(WORKSPACE, OTHER_PROJECT, "tourism")).knowledge_ids == ()


def test_nightly_restart_and_repeat_are_idempotent() -> None:
    core = ProjectBrainCore()
    first = core.run_nightly(workspace_id=WORKSPACE, project_id=PROJECT, run_key="2026-08-04", digest="digest")
    second = core.run_nightly(workspace_id=WORKSPACE, project_id=PROJECT, run_key="2026-08-04", digest="changed")
    other = core.run_nightly(workspace_id=WORKSPACE, project_id=PROJECT, run_key="2026-08-05", digest="digest")
    assert first.state is BrainRunState.SUCCEEDED
    assert second == first
    assert other.run_id != first.run_id


def test_migration_28_has_pg16_idempotency_rls_and_guarded_rollback() -> None:
    root = Path(__file__).resolve().parents[1]
    migration = (root / "deploy" / "28_project_brain_core.sql").read_text(encoding="utf-8")
    rollback = (root / "deploy" / "28_project_brain_core.rollback.sql").read_text(encoding="utf-8")
    for table in ("brain_documents", "brain_candidates", "brain_data_gaps", "brain_runs"):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
        assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in migration
        assert f"{table}_workspace_member" in migration
    assert "ON CONFLICT DO NOTHING" in migration
    assert "R2 rollback refused" in rollback
    assert "IF EXISTS (SELECT 1 FROM brain_documents)" in rollback
