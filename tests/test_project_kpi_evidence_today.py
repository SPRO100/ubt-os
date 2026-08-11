"""Targeted contracts for the project-scoped Today KPI/Evidence blocks."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from ubt_os.core.today_read_model import TodayKpi, TodayUnavailable
from ubt_os.services.phase8 import Phase8Store

WORKSPACE = UUID("11111111-1111-4111-8111-111111111111")
PROJECT = UUID("22222222-2222-4222-8222-222222222222")
NOW = datetime(2026, 8, 10, 12, tzinfo=UTC)


def _snapshot(currency: str, *, captured_at: datetime = NOW, project_id: UUID = PROJECT) -> dict[str, object]:
    return {
        "id": {
            "USDT": "44444444-4444-4444-8444-444444444444",
            "USD": "55555555-5555-4555-8555-555555555555",
            "RUB": "66666666-6666-4666-8666-666666666666",
        }[currency],
        "workspace_id": str(WORKSPACE),
        "project_id": str(project_id),
        "period_start": (NOW - timedelta(days=1)).isoformat(),
        "period_end": NOW.isoformat(),
        "base_currency": currency,
        "revenue_amount": "10.000000",
        "cost_amount": "2.000000",
        "net_amount": "8.000000",
        "clicks": 4,
        "conversions": 2,
        "attributed_conversions": 1,
        "attribution_unknown": 1,
        "pending_conversions": 0,
        "reversed_conversions": 0,
        "coverage": "0.500000",
        "missing_events": {},
        "confidence": "high",
        "captured_at": captured_at.isoformat(),
        "created_by_type": "system",
        "created_by_id": "economics-worker",
    }


def test_kpi_keeps_usdt_usd_rub_in_separate_explicit_scale_lanes() -> None:
    result = Phase8Store._today_kpi(  # type: ignore[attr-defined]
        [_snapshot("USDT"), _snapshot("USD"), _snapshot("RUB")],
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        source_available=True,
    )

    assert isinstance(result, TodayKpi)
    assert [item.currency for item in result.money_by_currency] == ["RUB", "USD", "USDT"]
    assert all(item.revenue_minor == 10_000_000 and item.scale == 6 for item in result.money_by_currency)
    assert "mixed_currency_requires_exchange_rate" in result.unavailable_reasons
    assert result.status == "partial"


def test_kpi_reports_unavailable_for_empty_or_missing_source() -> None:
    empty = Phase8Store._today_kpi(  # type: ignore[attr-defined]
        [], workspace_id=WORKSPACE, project_id=PROJECT, source_available=True
    )
    unavailable_source = Phase8Store._today_kpi(  # type: ignore[attr-defined]
        [], workspace_id=WORKSPACE, project_id=PROJECT, source_available=False
    )

    assert isinstance(empty, TodayUnavailable)
    assert empty.reason_code == "no_economics_snapshot"
    assert isinstance(unavailable_source, TodayUnavailable)
    assert unavailable_source.reason_code == "economics_snapshot_source_unavailable"


def test_kpi_marks_stale_snapshot_without_fabricating_zeroes() -> None:
    result = Phase8Store._today_kpi(  # type: ignore[attr-defined]
        [_snapshot("USD", captured_at=NOW - timedelta(days=3))],
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        source_available=True,
    )

    assert isinstance(result, TodayKpi)
    assert result.freshness == "stale"
    assert result.metrics["clicks"] == 4


def test_evidence_preserves_provenance_and_scope() -> None:
    result = Phase8Store._today_evidence(  # type: ignore[attr-defined]
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        snapshot_rows=[_snapshot("USD")],
        claim_rows=[
            {
                "id": "33333333-3333-4333-8333-333333333333",
                "workspace_id": str(WORKSPACE),
                "project_id": str(PROJECT),
                "source_type": "analytics",
                "source_reference": "report://project/1",
                "content_hash": "a" * 64,
                "created_at": NOW.isoformat(),
                "status": "accepted",
            }
        ],
        brain_rows=[],
        source_available=True,
    )

    assert isinstance(result, tuple)
    assert result[0].workspace_id == str(WORKSPACE)
    assert all(item.project_id == str(PROJECT) for item in result)
    assert any(item.provenance.get("content_hash") == "a" * 64 for item in result)


def test_expired_claim_evidence_is_not_reported_as_verified() -> None:
    result = Phase8Store._today_evidence(  # type: ignore[attr-defined]
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        snapshot_rows=[],
        claim_rows=[
            {
                "id": "33333333-3333-4333-8333-333333333333",
                "workspace_id": str(WORKSPACE),
                "project_id": str(PROJECT),
                "source_type": "analytics",
                "source_reference": "report://project/expired",
                "content_hash": "b" * 64,
                "created_at": NOW.isoformat(),
                "status": "expired",
            }
        ],
        brain_rows=[],
        source_available=True,
    )

    assert isinstance(result, tuple)
    assert result[0].status == "conflicted"
    assert result[0].reason == "source_not_active"


def test_brain_document_without_claim_status_can_be_verified_by_hash() -> None:
    result = Phase8Store._today_evidence(  # type: ignore[attr-defined]
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        snapshot_rows=[],
        claim_rows=[],
        brain_rows=[
            {
                "id": "77777777-7777-4777-8777-777777777777",
                "workspace_id": str(WORKSPACE),
                "project_id": str(PROJECT),
                "source_type": "research",
                "source_reference": "brain://document/1",
                "content_hash": "c" * 64,
                "captured_at": NOW.isoformat(),
                "created_at": NOW.isoformat(),
            }
        ],
        source_available=True,
    )

    assert isinstance(result, tuple)
    assert result[0].status == "verified"
    assert result[0].completeness == "complete"


def test_evidence_does_not_leak_rows_from_another_project() -> None:
    result = Phase8Store._today_evidence(  # type: ignore[attr-defined]
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        snapshot_rows=[_snapshot("USD", project_id=UUID("33333333-3333-4333-8333-333333333333"))],
        claim_rows=[],
        brain_rows=[],
        source_available=True,
    )

    assert isinstance(result, TodayUnavailable)
    assert result.reason_code == "evidence_scope_violation"


def test_kpi_fails_closed_on_scope_violation() -> None:
    result = Phase8Store._today_kpi(  # type: ignore[attr-defined]
        [_snapshot("USD", project_id=UUID("33333333-3333-4333-8333-333333333333"))],
        workspace_id=WORKSPACE,
        project_id=PROJECT,
        source_available=True,
    )

    assert isinstance(result, TodayUnavailable)
    assert result.reason_code == "economics_snapshot_scope_violation"
