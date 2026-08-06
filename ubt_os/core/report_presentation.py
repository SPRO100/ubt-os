"""Report presentation — concise by default, explanation on request.

Canonical v3 §18.4 asks for three report periods and two levels of detail:
a daily operational report, a weekly strategic one, an on-demand report, all
concise by default with an explanation available on request.

The split is not cosmetic. A concise report is what someone reads every day,
so it must lead with the thing that needs a decision and stay short enough to
be read at all. The explanation is what someone reads when they distrust the
summary, so it must expose everything the summary compressed — coverage,
missing data, per-currency detail and the uncertainty behind a number — rather
than restating the headline at greater length.

Two honesty rules carry over from the reporting core: currencies are never
summed without a confirmed rate, and a degraded state is stated in the concise
form too, never only in the detail nobody opens.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ubt_os.core.reporting_core import ReportConfidence, ReportPeriod, ReportSnapshot


class Detail(StrEnum):
    CONCISE = "concise"
    EXPLAINED = "explained"


class Framing(StrEnum):
    """What the reader is being asked to do with the report."""

    OPERATIONAL = "operational"
    STRATEGIC = "strategic"
    AD_HOC = "ad_hoc"


#: §18.4 binds a framing to each period.
FRAMING_BY_PERIOD = {
    ReportPeriod.DAILY: Framing.OPERATIONAL,
    ReportPeriod.WEEKLY: Framing.STRATEGIC,
    ReportPeriod.ON_DEMAND: Framing.AD_HOC,
}

MAX_CONCISE_LINES = 6

_STATE_HEADLINES = {
    "no_data": "Данных за период нет.",
    "stale": "Данные устарели — решения на них принимать нельзя.",
    "partial": "Данные неполные.",
    "ready": "Данные полные.",
}

_CONFIDENCE_LABELS = {
    ReportConfidence.HIGH: "высокая",
    ReportConfidence.MEDIUM: "средняя",
    ReportConfidence.LOW: "низкая",
}


@dataclass(frozen=True, slots=True)
class Trend:
    """Change against the previous comparable period.

    ``comparable`` is false when the two periods cannot honestly be set side
    by side — a different project, or a previous period with no data. A trend
    computed across those would look like a real movement.
    """

    comparable: bool
    conversion_delta: int | None = None
    coverage_delta: float | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class RenderedReport:
    period: ReportPeriod
    framing: Framing
    detail: Detail
    headline: str
    lines: tuple[str, ...]
    uncertainty: tuple[str, ...]
    trend: Trend | None = None

    @property
    def is_concise(self) -> bool:
        return self.detail is Detail.CONCISE


def compare_periods(current: ReportSnapshot, previous: ReportSnapshot | None) -> Trend:
    if previous is None:
        return Trend(comparable=False, reason="no_previous_period")
    if previous.project_id != current.project_id:
        return Trend(comparable=False, reason="different_project")
    if previous.period != current.period:
        return Trend(comparable=False, reason="different_period_length")
    if previous.record_count == 0 or current.record_count == 0:
        return Trend(comparable=False, reason="empty_period")
    coverage_delta = (
        current.coverage - previous.coverage
        if current.coverage is not None and previous.coverage is not None
        else None
    )
    return Trend(
        comparable=True,
        conversion_delta=current.conversion_count - previous.conversion_count,
        coverage_delta=coverage_delta,
    )


def _currency_lines(pairs: tuple[tuple[str, int], ...], label: str) -> list[str]:
    if not pairs:
        return [f"{label}: —"]
    rendered = ", ".join(f"{amount} {currency}" for currency, amount in pairs)
    if len(pairs) > 1:
        # never a single combined figure without a confirmed rate
        return [f"{label} по валютам: {rendered}"]
    return [f"{label}: {rendered}"]


def _headline(snapshot: ReportSnapshot, framing: Framing) -> str:
    state = _STATE_HEADLINES.get(snapshot.state, _STATE_HEADLINES["partial"])
    if snapshot.no_data:
        return state
    if framing is Framing.STRATEGIC:
        return f"{snapshot.conversion_count} конверсий за период. {state}"
    return f"{snapshot.conversion_count} конверсий, записей {snapshot.record_count}. {state}"


def render(
    snapshot: ReportSnapshot,
    *,
    detail: Detail = Detail.CONCISE,
    previous: ReportSnapshot | None = None,
) -> RenderedReport:
    """Render one snapshot. Concise unless an explanation was requested."""
    framing = FRAMING_BY_PERIOD.get(snapshot.period, Framing.AD_HOC)
    trend = compare_periods(snapshot, previous) if framing is Framing.STRATEGIC else None
    lines: list[str] = []

    if snapshot.no_data:
        # nothing to summarize, but the reader still needs to know why
        lines.append("Записей за период не найдено.")
        if snapshot.missing_data:
            lines.append(f"Не хватает: {', '.join(snapshot.missing_data)}")
        return RenderedReport(
            period=snapshot.period,
            framing=framing,
            detail=detail,
            headline=_headline(snapshot, framing),
            lines=tuple(lines),
            uncertainty=snapshot.uncertainty,
            trend=trend,
        )

    lines.extend(_currency_lines(snapshot.revenue_by_currency, "Выручка"))
    lines.extend(_currency_lines(snapshot.cost_by_currency, "Затраты"))

    # A degraded state belongs in the short form as well; hiding it in the
    # explanation would let a partial report read as a complete one.
    if snapshot.missing_data:
        lines.append(f"Неполнота: {', '.join(snapshot.missing_data[:3])}")
    if snapshot.uncertainty:
        lines.append(f"Неопределённость: {', '.join(snapshot.uncertainty)}")

    if trend is not None:
        if trend.comparable and trend.conversion_delta is not None:
            sign = "+" if trend.conversion_delta > 0 else ""
            lines.append(f"К предыдущему периоду: {sign}{trend.conversion_delta} конверсий")
        elif trend.reason:
            lines.append(f"Сравнение с предыдущим периодом невозможно: {trend.reason}")

    if detail is Detail.CONCISE:
        return RenderedReport(
            period=snapshot.period,
            framing=framing,
            detail=detail,
            headline=_headline(snapshot, framing),
            lines=tuple(lines[:MAX_CONCISE_LINES]),
            uncertainty=snapshot.uncertainty,
            trend=trend,
        )

    lines.append(f"Достоверность: {_CONFIDENCE_LABELS[snapshot.confidence]}")
    lines.append(
        "Полнота данных: "
        + (f"{round(snapshot.coverage * 100)}%" if snapshot.coverage is not None else "неизвестна")
    )
    lines.append(f"Записей в выборке: {snapshot.sample_size}")
    lines.append(f"Без атрибуции: {snapshot.attribution_unknown}")
    lines.append(f"Незавершённых конверсий: {snapshot.pending_conversions}")
    if snapshot.missing_data:
        lines.append(f"Полный список неполноты: {', '.join(snapshot.missing_data)}")
    if trend is not None and trend.comparable and trend.coverage_delta is not None:
        lines.append(f"Изменение полноты: {trend.coverage_delta:+.2f}")

    return RenderedReport(
        period=snapshot.period,
        framing=framing,
        detail=detail,
        headline=_headline(snapshot, framing),
        lines=tuple(lines),
        uncertainty=snapshot.uncertainty,
        trend=trend,
    )
