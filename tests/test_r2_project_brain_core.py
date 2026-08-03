"""R2 repository-only Project Brain Core acceptance tests."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
import os
from pathlib import Path

import pytest

from ubt_os.core.project_brain_core import (
    BrainErrorCode,
    BrainRunState,
    CandidateState,
    DeterministicResearchProvider,
    DocumentSource,
    ApprovalContext,
    FreshnessPolicy,
    NichePassport,
    SupersessionLink,
    chunk_document,
    ProjectBrainCore,
    ResearchRequest,
)
from tests.test_project_brain_migration import ORCHESTRATOR_MIGRATION
from tests.test_server_tasks_durable_jobs_migration import _create_domain, _prepare_database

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
        ProjectBrainCore().approve_policy_critical(
            result, approved=True, context=ApprovalContext("owner", "owner", PROJECT, "review")
        )


def test_policy_activation_requires_explicit_approval() -> None:
    core = ProjectBrainCore()
    item = core.ingest(document("policy publishing rule"))
    with pytest.raises(PermissionError):
        core.activate_policy(item)
    approved = core.approve_policy_critical(
        item, approved=True, context=ApprovalContext("owner", "owner", PROJECT, "review")
    )
    assert core.activate_policy(approved) == item.candidate_id


def test_workspace_boundary_survives_same_project_and_content_hash() -> None:
    first = ProjectBrainCore()
    first.ingest(document("shared content"))
    second_workspace = DocumentSource(
        source_id="other-source", workspace_id="workspace-b", project_id=PROJECT,
        source_type="document", reference="other-ref", title="Other", content="shared content",
    )
    first.ingest(second_workspace)
    assert first.answer(ResearchRequest(WORKSPACE, PROJECT, "shared")).knowledge_ids
    assert first.answer(ResearchRequest("workspace-b", PROJECT, "shared")).knowledge_ids


def test_chunk_freshness_supersession_and_niche_passport_contracts_are_typed() -> None:
    chunks = chunk_document(document("x" * 5000), chunk_size=1000)
    assert len(chunks) == 5 and chunks[0].chunk_index == 0
    assert FreshnessPolicy(30).max_age_days == 30
    assert SupersessionLink("new", "old").supersedes_id == "old"
    assert NichePassport(PROJECT, "tourism", ("pricing",)).knowledge_gaps == ("pricing",)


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
    ledger = {}
    core = ProjectBrainCore(run_ledger=ledger)
    first = core.run_nightly(workspace_id=WORKSPACE, project_id=PROJECT, run_key="2026-08-04", digest="digest")
    restarted = ProjectBrainCore(run_ledger=ledger)
    second = restarted.run_nightly(workspace_id=WORKSPACE, project_id=PROJECT, run_key="2026-08-04", digest="changed")
    other = core.run_nightly(workspace_id=WORKSPACE, project_id=PROJECT, run_key="2026-08-05", digest="digest")
    assert first.state is BrainRunState.SUCCEEDED
    assert second == first
    assert other.run_id != first.run_id


def test_nightly_cost_cap_fails_closed() -> None:
    result = ProjectBrainCore().run_nightly(
        workspace_id=WORKSPACE, project_id=PROJECT, run_key="over-budget", digest="digest", cost_cap_minor=1, spent_minor=2
    )
    assert result.state is BrainRunState.FAILED


def test_migration_28_has_pg16_idempotency_rls_and_guarded_rollback() -> None:
    root = Path(__file__).resolve().parents[1]
    migration = (root / "deploy" / "28_project_brain_core.sql").read_text(encoding="utf-8")
    rollback = (root / "deploy" / "28_project_brain_core.rollback.sql").read_text(encoding="utf-8")
    for table in ("brain_documents", "brain_candidates", "brain_data_gaps", "brain_runs"):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
        assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in migration
        assert "workspace_member" in migration
    assert "ON CONFLICT DO NOTHING" in migration
    assert "R2 rollback refused" in rollback
    assert "IF EXISTS (SELECT 1 FROM brain_documents)" in rollback


@pytest.mark.skipif(
    not os.getenv("RLS_TEST_DATABASE_URL"),
    reason="RLS_TEST_DATABASE_URL is required for PostgreSQL 16 integration",
)
def test_migration_28_executes_idempotently_with_rls_and_guarded_rollback() -> None:
    psycopg = pytest.importorskip("psycopg")
    root = Path(__file__).resolve().parents[1]
    migration = (root / "deploy" / "28_project_brain_core.sql").read_text(encoding="utf-8")
    rollback = (root / "deploy" / "28_project_brain_core.rollback.sql").read_text(encoding="utf-8")
    with psycopg.connect(os.environ["RLS_TEST_DATABASE_URL"], autocommit=True) as connection:
        _prepare_database(connection)
        _create_domain(connection)
        connection.execute(ORCHESTRATOR_MIGRATION.read_text(encoding="utf-8"))
        connection.execute(migration)
        connection.execute(migration)
        assert connection.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = 'brain_documents'::regclass"
        ).fetchone() == (True, True)
        connection.execute("SET ROLE service_role")
        try:
            connection.execute("DELETE FROM brain_candidates")
            connection.execute("DELETE FROM brain_documents")
            connection.execute("DELETE FROM brain_data_gaps")
            connection.execute("DELETE FROM brain_runs")
            connection.execute(rollback)
        finally:
            connection.execute("RESET ROLE")
