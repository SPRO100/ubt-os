from datetime import UTC, datetime, timedelta

import pytest

from ubt_os.services.project_brain import LearningBudget, is_stale, rank_knowledge


def test_retrieval_excludes_stale_and_unverified_items():
    now = datetime(2026, 7, 26, tzinfo=UTC)
    rows = [
        {
            "id": "project",
            "scope": "PROJECT",
            "status": "verified",
            "title": "TikTok rule",
            "normalized_content": "safe publishing cadence",
            "confidence": 0.9,
            "captured_at": now.isoformat(),
            "review_at": (now + timedelta(days=1)).isoformat(),
        },
        {
            "id": "stale",
            "scope": "PROJECT",
            "status": "verified",
            "title": "TikTok old",
            "normalized_content": "publishing",
            "confidence": 1,
            "captured_at": now.isoformat(),
            "review_at": now.isoformat(),
        },
        {
            "id": "draft",
            "scope": "GLOBAL",
            "status": "draft",
            "title": "TikTok",
            "normalized_content": "publishing",
            "confidence": 1,
        },
    ]
    assert [
        row["id"] for row in rank_knowledge("TikTok publishing", rows, now=now)
    ] == ["project"]
    assert is_stale(rows[1], now=now)


def test_project_scope_wins_when_relevance_and_confidence_match():
    base = {
        "status": "active",
        "title": "Offer terms",
        "normalized_content": "payout change",
        "confidence": 0.8,
        "captured_at": "2026-07-26T00:00:00+00:00",
    }
    ranked = rank_knowledge(
        "offer payout",
        [
            {**base, "id": "global", "scope": "GLOBAL"},
            {**base, "id": "project", "scope": "PROJECT"},
        ],
    )
    assert [row["id"] for row in ranked] == ["project", "global"]


def test_learning_budget_is_hard_bounded():
    budget = LearningBudget(max_seconds=3600, max_cost_minor=10_000)
    assert budget.permits(elapsed_seconds=3599, spent_minor=9999)
    assert not budget.permits(elapsed_seconds=3600, spent_minor=1)
    assert not budget.permits(elapsed_seconds=1, spent_minor=10_000)
    with pytest.raises(ValueError):
        LearningBudget(max_seconds=3601, max_cost_minor=1)
    with pytest.raises(ValueError):
        LearningBudget(max_seconds=60, max_cost_minor=0)


def test_policy_critical_item_requires_approval_and_invalid_date_is_stale():
    now = datetime(2026, 7, 26, tzinfo=UTC)
    base = {
        "scope": "PROJECT",
        "status": "verified",
        "title": "Publishing policy",
        "normalized_content": "approval is required",
        "confidence": 0.9,
        "captured_at": now.isoformat(),
    }
    rows = [
        {**base, "id": "critical", "policy_critical": True},
        {**base, "id": "invalid-date", "review_at": "not-a-date"},
        {
            **base,
            "id": "approved",
            "policy_critical": True,
            "approved_by_auth_user_id": "owner",
        },
    ]

    ranked = rank_knowledge("publishing approval", rows, now=now)

    assert [row["id"] for row in ranked] == ["approved"]
    assert is_stale(rows[1], now=now)


def test_search_terms_must_match_and_stale_can_be_requested_explicitly():
    now = datetime(2026, 7, 26, tzinfo=UTC)
    row = {
        "id": "stale",
        "scope": "NICHE",
        "status": "active",
        "title": "Tourism offer",
        "normalized_content": "seasonal payout",
        "confidence": 0.7,
        "review_at": now.isoformat(),
    }
    assert rank_knowledge("automotive", [row], now=now, include_stale=True) == []
    result = rank_knowledge("tourism", [row], now=now, include_stale=True)
    assert result[0]["is_stale"] is True
