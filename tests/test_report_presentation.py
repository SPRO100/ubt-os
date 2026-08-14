"""Report presentation per canonical v3 §18.4.

Three periods, two levels of detail, concise by default. The tests below care
about one thing above all: a degraded report must read as degraded in the
short form, because that is the form people actually read.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from ubt_os.api.money_contracts import Money
from ubt_os.core.report_presentation import (
    MAX_CONCISE_LINES,
    Detail,
    Framing,
    compare_periods,
    render,
)
from ubt_os.core.reporting_core import ReportPeriod, ReportRecord, ReportingCore

MOMENT = datetime(2026, 3, 4, 12, 0, tzinfo=UTC)


def _snapshot(
    *,
    period: ReportPeriod = ReportPeriod.DAILY,
    project: str = "project-a",
    records=None,
    stale: bool = False,
    expected_sources=(),
):
    if records is None:
        records = (
            ReportRecord("one", project, MOMENT, revenue=Money(amount=500, scale=0, currency="USDT"), conversion_count=3, source="s1"),
        )
    return ReportingCore().build(
        report_id="report-1",
        project_id=project,
        period=period,
        records=records,
        stale=stale,
        expected_sources=expected_sources,
    )


# --- periods and framing ----------------------------------------------------


@pytest.mark.parametrize(
    ("period", "framing"),
    [
        (ReportPeriod.DAILY, Framing.OPERATIONAL),
        (ReportPeriod.WEEKLY, Framing.STRATEGIC),
        (ReportPeriod.ON_DEMAND, Framing.AD_HOC),
    ],
)
def test_each_period_carries_its_canonical_framing(period, framing) -> None:
    assert render(_snapshot(period=period)).framing is framing


def test_reports_are_concise_by_default() -> None:
    rendered = render(_snapshot())
    assert rendered.is_concise
    assert len(rendered.lines) <= MAX_CONCISE_LINES


def test_explanation_is_available_on_request_and_says_more() -> None:
    snapshot = _snapshot()
    concise = render(snapshot)
    explained = render(snapshot, detail=Detail.EXPLAINED)
    assert len(explained.lines) > len(concise.lines)
    body = " ".join(explained.lines)
    for expected in ("Достоверность", "Полнота данных", "Записей в выборке", "Без атрибуции"):
        assert expected in body


def test_the_explanation_shares_the_headline_rather_than_contradicting_it() -> None:
    snapshot = _snapshot()
    assert render(snapshot).headline == render(snapshot, detail=Detail.EXPLAINED).headline


# --- a degraded state must survive compression ------------------------------


def test_stale_data_is_stated_in_the_concise_form() -> None:
    rendered = render(_snapshot(stale=True))
    assert "устарели" in rendered.headline


def test_missing_data_is_stated_in_the_concise_form() -> None:
    rendered = render(_snapshot(expected_sources=("s1", "s2")))
    assert any("Неполнота" in line for line in rendered.lines)


def test_no_data_says_so_instead_of_rendering_zeroes_as_a_result() -> None:
    rendered = render(_snapshot(records=()))
    assert "Данных за период нет" in rendered.headline
    assert any("не найдено" in line for line in rendered.lines)


def test_mixed_currency_uncertainty_reaches_the_concise_form() -> None:
    records = (
        ReportRecord("one", "project-a", MOMENT, revenue=Money(amount=500, scale=0, currency="USDT"), conversion_count=1, source="s1"),
        ReportRecord("two", "project-a", MOMENT, revenue=Money(amount=10, scale=0, currency="USD"), conversion_count=1, source="s1"),
    )
    rendered = render(_snapshot(records=records))
    assert "mixed_currency_requires_exchange_rate" in rendered.uncertainty
    assert any("Неопределённость" in line for line in rendered.lines)


def test_currencies_are_listed_separately_and_never_summed() -> None:
    records = (
        ReportRecord("one", "project-a", MOMENT, revenue=Money(amount=500, scale=0, currency="USDT"), conversion_count=1, source="s1"),
        ReportRecord("two", "project-a", MOMENT, revenue=Money(amount=10, scale=0, currency="USD"), conversion_count=1, source="s1"),
    )
    line = next(line for line in render(_snapshot(records=records)).lines if "Выручка" in line)
    assert "по валютам" in line
    assert "500 USDT" in line and "10 USD" in line
    assert "510" not in line


# --- weekly strategic trend -------------------------------------------------


def _weekly(project: str, conversions: int, day: int):
    records = tuple(
        ReportRecord(
            f"r{index}",
            project,
            MOMENT + timedelta(days=day),
            revenue=Money(amount=100, scale=0, currency="USD"),
            conversion_count=1,
            source="s1",
        )
        for index in range(conversions)
    )
    return ReportingCore().build(
        report_id=f"report-{day}", project_id=project, period=ReportPeriod.WEEKLY, records=records
    )


def test_weekly_report_states_the_change_against_the_previous_period() -> None:
    previous = _weekly("project-a", 2, 0)
    current = _weekly("project-a", 5, 7)
    rendered = render(current, previous=previous)
    assert rendered.trend is not None and rendered.trend.comparable
    assert rendered.trend.conversion_delta == 3
    assert any("+3 конверсий" in line for line in rendered.lines)


def test_a_daily_report_does_not_invent_a_trend() -> None:
    assert render(_snapshot(period=ReportPeriod.DAILY)).trend is None


@pytest.mark.parametrize(
    ("previous", "reason"),
    [
        (None, "no_previous_period"),
        ("different_project", "different_project"),
        ("empty", "empty_period"),
    ],
)
def test_an_incomparable_previous_period_is_declared_not_silently_zeroed(previous, reason) -> None:
    current = _weekly("project-a", 5, 7)
    if previous == "different_project":
        prior = _weekly("project-b", 5, 0)
    elif previous == "empty":
        prior = _weekly("project-a", 0, 0)
    else:
        prior = None
    rendered = render(current, previous=prior)
    assert rendered.trend is not None
    assert rendered.trend.comparable is False
    assert rendered.trend.reason == reason
    assert rendered.trend.conversion_delta is None
    assert any("невозможно" in line for line in rendered.lines)


def test_periods_of_different_length_are_not_compared() -> None:
    current = _weekly("project-a", 5, 7)
    daily = _snapshot(period=ReportPeriod.DAILY)
    assert compare_periods(current, daily).reason == "different_period_length"


def test_coverage_change_appears_only_in_the_explanation() -> None:
    previous = _weekly("project-a", 2, 0)
    current = _weekly("project-a", 5, 7)
    concise = render(current, previous=previous)
    explained = render(current, detail=Detail.EXPLAINED, previous=previous)
    assert not any("Изменение полноты" in line for line in concise.lines)
    assert any("Изменение полноты" in line for line in explained.lines)
