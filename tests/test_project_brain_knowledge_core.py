from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from ubt_os.api.errors import ApiProblem
from ubt_os.services.project_brain import ProjectBrainStore

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = UUID("11111111-1111-4111-8111-111111111111")
PROJECT = UUID("22222222-2222-4222-8222-222222222222")


def _knowledge_row(*, language: str = "ru", geo: str = "RU") -> dict[str, object]:
    return {
        "id": "33333333-3333-4333-8333-333333333333",
        "scope": "PROJECT",
        "project_id": str(PROJECT),
        "knowledge_type": "HYPOTHESIS",
        "title": "Tourism conversion hypothesis",
        "normalized_content": "Test conversion from a tourism offer",
        "confidence": 0.8,
        "status": "verified",
        "language": language,
        "geo": geo,
        "captured_at": "2026-08-01T00:00:00+00:00",
        "review_at": "2026-12-01T00:00:00+00:00",
        "source_reference": "internal://decision/1",
        "approved_by_auth_user_id": "owner",
        "is_stale": False,
    }


@pytest.mark.asyncio
async def test_typed_context_maps_hypothesis_and_keeps_project_scope() -> None:
    client = AsyncMock()
    client.call_rpc.return_value = [_knowledge_row()]
    client.rows.return_value = []

    result = await ProjectBrainStore(client).retrieve_context(
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        auth_user_id="owner",
        query="tourism conversion",
        language="ru",
        geo="RU",
        limit=10,
        trace_id="trace",
    )

    assert result["status"] == "ready"
    assert result["items"][0]["role"] == "hypothesis"
    assert result["items"][0]["project_id"] == str(PROJECT)


@pytest.mark.asyncio
async def test_language_and_geo_filters_do_not_fallback_to_other_market() -> None:
    client = AsyncMock()
    client.call_rpc.return_value = [_knowledge_row(language="en", geo="US")]
    client.rows.return_value = []
    result = await ProjectBrainStore(client).retrieve_context(
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        auth_user_id="owner",
        query="tourism conversion",
        language="ru",
        geo="RU",
        limit=10,
        trace_id="trace",
    )
    assert result["status"] == "empty"
    assert result["items"] == []


@pytest.mark.asyncio
async def test_reusable_lesson_is_owner_approved_and_redacts_source_project() -> None:
    client = AsyncMock()
    client.call_rpc.return_value = []
    client.rows.return_value = [
        {
            "id": "44444444-4444-4444-8444-444444444444",
            "target_scope": "NICHE",
            "source_project_id": str(PROJECT),
            "language": "ru",
            "geo": "RU",
            "title": "Sanitized lesson",
            "generalized_content": "Use a short offer",
            "confidence": 0.9,
            "status": "approved",
            "approved_at": "2026-08-02T00:00:00+00:00",
            "expires_at": None,
            "invalidated_at": None,
        }
    ]
    result = await ProjectBrainStore(client).retrieve_context(
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        auth_user_id="owner",
        query="short offer",
        language="ru",
        geo="RU",
        limit=10,
        trace_id="trace",
    )
    item = result["items"][0]
    assert item["role"] == "lesson"
    assert item["owner_approved"] is True
    assert item["project_id"] is None


@pytest.mark.asyncio
async def test_reusable_lesson_failure_is_partial_not_false_success() -> None:
    client = AsyncMock()
    client.call_rpc.return_value = [_knowledge_row()]
    client.rows.side_effect = ApiProblem(503, "reusable_lessons_unavailable", "not configured")
    result = await ProjectBrainStore(client).retrieve_context(
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        auth_user_id="owner",
        query="tourism conversion",
        language="ru",
        geo="RU",
        limit=10,
        trace_id="trace",
    )
    assert result["status"] == "partial"
    assert "reusable_lessons_unavailable" in result["uncertainty"]


@pytest.mark.asyncio
async def test_context_is_unavailable_when_canonical_knowledge_source_fails() -> None:
    client = AsyncMock()
    client.call_rpc.side_effect = ApiProblem(503, "knowledge_source_unavailable", "unavailable")
    result = await ProjectBrainStore(client).retrieve_context(
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        auth_user_id="owner",
        query="tourism conversion",
        language=None,
        geo=None,
        limit=10,
        trace_id="trace",
    )
    assert result["status"] == "unavailable"
    assert result["items"] == []


@pytest.mark.asyncio
async def test_promotion_uses_typed_rpc_and_idempotency_key() -> None:
    client = AsyncMock()
    client.call_rpc.return_value = [
        {
            "id": "44444444-4444-4444-8444-444444444444",
            "workspace_id": str(WORKSPACE),
            "source_project_id": str(PROJECT),
            "source_item_id": "33333333-3333-4333-8333-333333333333",
            "target_scope": "NICHE",
            "language": "ru",
            "geo": "RU",
            "title": "Lesson",
            "generalized_content": "Sanitized",
            "confidence": 0.8,
            "status": "approved",
            "approved_by_auth_user_id": "owner",
            "approved_at": "2026-08-02T00:00:00+00:00",
            "expires_at": None,
            "invalidated_at": None,
            "invalidation_reason": None,
            "idempotency_key": "lesson-key-1",
            "reason": "Owner approved",
            "created_at": "2026-08-02T00:00:00+00:00",
        }
    ]
    payload = {
        "source_project_id": str(PROJECT),
        "source_item_id": "33333333-3333-4333-8333-333333333333",
        "target_scope": "NICHE",
        "language": "ru",
        "geo": "RU",
        "title": "Lesson",
        "generalized_content": "Sanitized",
        "confidence": 0.8,
        "reason": "Owner approved",
    }
    result = await ProjectBrainStore(client).promote_lesson(
        promotion_id=UUID("44444444-4444-4444-8444-444444444444"),
        workspace_id=WORKSPACE,
        auth_user_id="owner",
        payload=payload,
        idempotency_key="lesson-key-1",
        trace_id="trace",
    )
    assert result["status"] == "approved"
    args = client.call_rpc.await_args.args
    assert args[0] == "promote_project_brain_lesson_v1"
    assert args[1]["p_idempotency_key"] == "lesson-key-1"


def test_migration_has_guarded_promotion_ledger_and_rollback() -> None:
    migration = (ROOT / "deploy/35_project_brain_knowledge_core.sql").read_text(encoding="utf-8")
    rollback = (ROOT / "deploy/35_project_brain_knowledge_core.rollback.sql").read_text(encoding="utf-8")
    assert "project_brain_lesson_promotions" in migration
    assert "FORCE ROW LEVEL SECURITY" in migration
    assert "role_key = 'owner'" in migration
    assert "promote_project_brain_lesson_v1" in migration
    assert "project brain lesson promotions contain data" in rollback.lower()
    assert "DROP TABLE IF EXISTS project_brain_lesson_promotions" in rollback


def test_learning_policy_remains_state_only() -> None:
    design = (ROOT / "docs/design/project-brain-knowledge-core-design.md").read_text(encoding="utf-8")
    assert "03:00" in design
    assert "03:00" in design and "worker" in design.lower()


def test_router_exposes_typed_context_and_owner_only_promotion() -> None:
    router = (ROOT / "ubt_os/api/routers/project_brain.py").read_text(encoding="utf-8")
    assert "/knowledge/context" in router
    assert "/knowledge/lessons/promote" in router
    assert 'if role != "owner"' in router
    assert "KnowledgeContextResponse" in router
    assert "KnowledgeLessonPromotionResponse" in router
