"""Targeted tests for the project-scoped Profit Center read model."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest

from ubt_os.api.errors import ApiProblem
from ubt_os.api.profit_center_contracts import ProjectProfitCenterResponse
from ubt_os.api.routers.profit_center import _scope
from ubt_os.services.supabase_auth import AuthenticatedUser
from ubt_os.services.profit_center import ProfitCenterStore

WORKSPACE = UUID("11111111-1111-4111-8111-111111111111")
PROJECT = UUID("22222222-2222-4222-8222-222222222222")
OTHER_PROJECT = UUID("33333333-3333-4333-8333-333333333333")
NOW = datetime.now(UTC).replace(microsecond=0)
START = NOW - timedelta(hours=1)
END = NOW + timedelta(hours=1)


def row(table: str, **values: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": f"{table}-1",
        "workspace_id": str(WORKSPACE),
        "project_id": str(PROJECT),
        "occurred_at": NOW.isoformat(),
        "created_at": NOW.isoformat(),
    }
    base.update(values)
    return base


class FakeData:
    def __init__(self, tables: dict[str, list[dict[str, object]]], failing: set[str] | None = None) -> None:
        self.tables = tables
        self.failing = failing or set()
        self.calls: list[tuple[str, list[tuple[str, object]]]] = []

    async def rows(self, table: str, params: list[tuple[str, object]], *, trace_id: str) -> list[dict[str, object]]:
        del trace_id
        self.calls.append((table, params))
        if table in self.failing:
            raise ApiProblem(503, f"{table}_unavailable", "source unavailable")
        return self.tables.get(table, [])


def tables(**overrides: list[dict[str, object]]) -> dict[str, list[dict[str, object]]]:
    return overrides


@pytest.mark.asyncio
async def test_empty_project_is_honest_empty() -> None:
    result = await ProfitCenterStore(FakeData(tables())).project_profit_center(
        workspace_id=WORKSPACE, project_id=PROJECT, period_start=START, period_end=END, trace_id="t-empty"
    )
    assert result["status"] == "empty"
    assert result["revenue"]["amounts"] == ()
    assert result["profit"]["amounts"] == ()
    assert result["roi"]["status"] == "unavailable"
    ProjectProfitCenterResponse.model_validate(result)


@pytest.mark.asyncio
async def test_project_scope_fails_closed_for_cross_project_and_cross_workspace() -> None:
    class Domain:
        async def require_workspace_role(self, **kwargs: object) -> str:
            if kwargs["workspace_id"] != WORKSPACE:
                raise ApiProblem(404, "workspace_not_found", "Workspace is not available")
            return "owner"

        async def require_project_scope(self, **kwargs: object) -> None:
            if kwargs["project_id"] != PROJECT:
                raise ApiProblem(404, "project_scope_not_found", "Project is not in workspace")

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(domain_store=Domain())),
        state=SimpleNamespace(trace_id="t-auth"),
    )
    user = AuthenticatedUser(id="owner-1", email="owner@example.com")
    with pytest.raises(ApiProblem):
        await _scope(request, user, WORKSPACE, OTHER_PROJECT)
    with pytest.raises(ApiProblem):
        await _scope(request, user, UUID("44444444-4444-4444-8444-444444444444"), PROJECT)


@pytest.mark.asyncio
async def test_sources_are_project_scoped_and_revenue_is_separate_from_payout() -> None:
    data = FakeData(
        tables(
            conversion_events=[row("conversion_events", status="approved", value_amount="10.000000", currency="USD")],
            attribution_results=[row("attribution_results", attribution_status="attributed", computed_at=NOW.isoformat())],
            payout_events=[row("payout_events", status="confirmed", event_kind="payment", direction="credit", amount="7.000000", currency="USD")],
            cost_events=[row("cost_events", status="incurred", event_kind="source", amount="2.000000", currency="USD", units="1", unit="call")],
            content_cost_events=[row("content_cost_events", event_kind="incurred", amount_minor=3, currency="USD")],
        )
    )
    result = await ProfitCenterStore(data).project_profit_center(
        workspace_id=WORKSPACE, project_id=PROJECT, period_start=START, period_end=END, trace_id="t-scope"
    )
    assert result["revenue"]["amounts"][0]["amount"] == 10_000_000
    assert "conversion_value_not_settled_payout" in result["revenue"]["uncertainty"]
    assert result["payouts"]["amounts"][0]["amount"] == 7_000_000
    assert result["costs"]["amounts"][0]["amount"] == 2_000_000
    assert result["content_costs"]["amounts"][0]["amount"] == 3
    assert result["profit"]["amounts"][0]["amount"] == 2_000_000
    ProjectProfitCenterResponse.model_validate(result)
    for table, params in data.calls:
        if table != "exchange_rates":
            assert ("workspace_id", f"eq.{WORKSPACE}") in params
            assert ("project_id", f"eq.{PROJECT}") in params


@pytest.mark.asyncio
async def test_usdt_usd_rub_are_kept_separate_and_mixed_currency_is_uncertain() -> None:
    data = FakeData(
        tables(
            payout_events=[
                row("payout_events", id="usd", status="confirmed", amount="5", currency="USD"),
                row("payout_events", id="usdt", status="confirmed", amount="5", currency="USDT"),
                row("payout_events", id="rub", status="confirmed", amount="500", currency="RUB"),
            ],
            cost_events=[],
            content_cost_events=[],
        )
    )
    result = await ProfitCenterStore(data).project_profit_center(
        workspace_id=WORKSPACE, project_id=PROJECT, period_start=START, period_end=END, trace_id="t-currency"
    )
    assert {item["currency"] for item in result["payouts"]["amounts"]} == {"USD", "USDT", "RUB"}
    assert "mixed_currency_requires_exchange_rate" in result["uncertainty"]
    assert result["profit"]["status"] == "partial"
    assert result["roi"]["status"] == "unavailable"
    ProjectProfitCenterResponse.model_validate(result)


@pytest.mark.asyncio
async def test_missing_and_stale_fx_never_fabricate_comparison() -> None:
    stale = NOW - timedelta(days=4)
    data = FakeData(
        tables(
            payout_events=[
                row("payout_events", id="usd", status="confirmed", amount="5", currency="USD"),
                row("payout_events", id="rub", status="confirmed", amount="500", currency="RUB"),
            ],
            cost_events=[],
            content_cost_events=[],
            exchange_rates=[row("exchange_rates", base_currency="USD", quote_currency="RUB", rate="90", source_key="manual", observed_at=stale.isoformat())],
        )
    )
    result = await ProfitCenterStore(data).project_profit_center(
        workspace_id=WORKSPACE, project_id=PROJECT, period_start=START, period_end=END, trace_id="t-fx"
    )
    assert "mixed_currency_requires_exchange_rate" in result["uncertainty"]
    assert "exchange_rate_confirmation_unavailable" in result["uncertainty"]
    assert result["roi"]["status"] == "unavailable"
    ProjectProfitCenterResponse.model_validate(result)


@pytest.mark.asyncio
async def test_confirmed_fx_is_provenance_but_no_target_currency_is_invented() -> None:
    data = FakeData(
        tables(
            payout_events=[
                row("payout_events", id="usd", status="confirmed", amount="5", currency="USD"),
                row("payout_events", id="rub", status="confirmed", amount="500", currency="RUB"),
            ],
            cost_events=[],
            content_cost_events=[],
            exchange_rates=[
                row(
                    "exchange_rates",
                    base_currency="USD",
                    quote_currency="RUB",
                    rate="90",
                    source_key="owner-confirmed",
                    confirmed=True,
                    snapshot_id="fx-1",
                    observed_at=NOW.isoformat(),
                )
            ],
        )
    )
    result = await ProfitCenterStore(data).project_profit_center(
        workspace_id=WORKSPACE, project_id=PROJECT, period_start=START, period_end=END, trace_id="t-fx-confirmed"
    )
    assert "mixed_currency_requires_exchange_rate" not in result["uncertainty"]
    assert "mixed_currency_target_not_declared" in result["uncertainty"]
    assert result["roi"]["status"] == "unavailable"
    assert any(source["source_table"] == "exchange_rates" for source in result["provenance"])
    ProjectProfitCenterResponse.model_validate(result)


@pytest.mark.asyncio
async def test_partial_source_failure_is_not_success() -> None:
    data = FakeData(
        tables(payout_events=[row("payout_events", status="confirmed", amount="1", currency="USD")]),
        failing={"cost_events"},
    )
    result = await ProfitCenterStore(data).project_profit_center(
        workspace_id=WORKSPACE, project_id=PROJECT, period_start=START, period_end=END, trace_id="t-partial"
    )
    assert result["status"] == "partial"
    assert result["costs"]["status"] == "unavailable"
    assert result["availability"]["cost_events"] == "unavailable"


@pytest.mark.asyncio
async def test_provenance_marks_stale_source_without_refreshing_it() -> None:
    stale = NOW - timedelta(days=3)
    data = FakeData(
        tables(
            payout_events=[
                row(
                    "payout_events",
                    status="confirmed",
                    amount="1",
                    currency="USD",
                    occurred_at=stale.isoformat(),
                    created_at=stale.isoformat(),
                )
            ],
            cost_events=[],
            content_cost_events=[],
        )
    )
    result = await ProfitCenterStore(data).project_profit_center(
        workspace_id=WORKSPACE, project_id=PROJECT, period_start=START, period_end=END, trace_id="t-stale"
    )
    payout_source = result["payouts"]["provenance"][0]
    assert payout_source["freshness"] == "stale"
    assert payout_source["captured_at"] == stale


@pytest.mark.asyncio
async def test_adjustment_without_signed_semantics_is_not_aggregated() -> None:
    data = FakeData(
        tables(
            payout_events=[],
            cost_events=[row("cost_events", event_kind="adjustment", amount="999", currency="USD")],
            content_cost_events=[],
        )
    )
    result = await ProfitCenterStore(data).project_profit_center(
        workspace_id=WORKSPACE, project_id=PROJECT, period_start=START, period_end=END, trace_id="t-adjust"
    )
    assert result["costs"]["amounts"] == ()
    assert "adjustment_sign_unavailable" in result["costs"]["uncertainty"]


@pytest.mark.asyncio
async def test_workspace_only_fx_query_does_not_remove_project_scope_from_other_sources() -> None:
    data = FakeData(tables())
    await ProfitCenterStore(data).project_profit_center(
        workspace_id=WORKSPACE, project_id=PROJECT, period_start=START, period_end=END, trace_id="t-boundary"
    )
    assert any(table == "exchange_rates" and ("project_id", f"eq.{PROJECT}") not in params for table, params in data.calls)
    assert all(
        ("project_id", f"eq.{PROJECT}") in params
        for table, params in data.calls
        if table != "exchange_rates"
    )
