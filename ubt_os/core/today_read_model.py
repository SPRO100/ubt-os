"""Provider-neutral, project-scoped read model for the Dashboard Today view.

This module only projects durable records that already exist in the Core.  It
does not calculate KPIs, invent evidence, call providers, or grant access.
The runtime adapter supplies typed action rows, alerts emitted by
``alerts_core`` and append-only decision events after enforcing the workspace
and project boundary.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from ubt_os.core.alerts_core import Alert


@dataclass(frozen=True, slots=True)
class TodayUnavailable:
    reason_code: str


@dataclass(frozen=True, slots=True)
class TodayRecommendation:
    action_id: str
    workspace_id: str
    project_id: str
    action_type: str
    intent: str
    status: str
    risk_score: int
    policy_decision: dict[str, Any]
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TodayAlertObservation:
    alert_id: str
    alert: Alert
    status: str
    occurred_at: datetime


@dataclass(frozen=True, slots=True)
class TodayDecisionEvent:
    event_id: str
    workspace_id: str
    project_id: str
    event_type: str
    actor_type: str
    actor_id: str
    explanation: str
    occurred_at: datetime


@dataclass(frozen=True, slots=True)
class TodayKpiMoney:
    """One currency lane preserving the source scale as integer units."""

    currency: str
    revenue_minor: int
    cost_minor: int
    net_minor: int
    scale: int
    source_count: int


@dataclass(frozen=True, slots=True)
class TodayKpi:
    workspace_id: str
    project_id: str
    period_start: datetime
    period_end: datetime
    timezone: str
    status: str
    metrics: dict[str, int | float | None]
    money_by_currency: tuple[TodayKpiMoney, ...]
    captured_at: datetime
    latest_source_at: datetime | None
    freshness: str
    completeness: str
    missing_sources: tuple[str, ...]
    unavailable_reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TodayEvidenceItem:
    evidence_id: str
    source_kind: str
    source_id: str
    source_field: str
    workspace_id: str
    project_id: str
    provenance: dict[str, Any]
    occurred_at: datetime | None
    captured_at: datetime
    freshness: str
    completeness: str
    status: str
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class TodayReadModel:
    workspace_id: str
    project_id: str
    recommendation: TodayRecommendation | None
    recommendation_unavailable: TodayUnavailable | None
    risk_alerts: tuple[TodayAlertObservation, ...]
    risk_alerts_unavailable: TodayUnavailable | None
    decision_audit: tuple[TodayDecisionEvent, ...]
    decision_audit_unavailable: TodayUnavailable | None
    kpi: TodayKpi | TodayUnavailable
    evidence: tuple[TodayEvidenceItem, ...] | TodayUnavailable


def _scoped(row: Mapping[str, Any], *, workspace_id: str, project_id: str) -> bool:
    return str(row.get("workspace_id") or "") == workspace_id and str(row.get("project_id") or "") == project_id


def _as_datetime(value: Any) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo is not None and value.utcoffset() is not None else None


def decimal_to_minor(value: Any, *, scale: int = 6) -> int | None:
    """Convert an explicitly six-decimal Core amount without rounding."""
    try:
        amount = Decimal(str(value))
        scaled = amount * (Decimal(10) ** scale)
    except (InvalidOperation, TypeError, ValueError):
        return None
    if scaled != scaled.to_integral_value():
        return None
    return int(scaled)


def _freshness(captured_at: datetime, *, now: datetime | None = None) -> str:
    anchor = now or datetime.now(UTC)
    age = anchor - captured_at.astimezone(UTC)
    if age.total_seconds() < -300:
        return "unknown"
    return "stale" if age.total_seconds() > 86_400 else "fresh"


def _select_recommendation(
    rows: Iterable[Mapping[str, Any]],
    *,
    workspace_id: str,
    project_id: str,
    allowed_action_types: Set[str],
) -> TodayRecommendation | None:
    candidates: list[TodayRecommendation] = []
    for row in rows:
        action_type = str(row.get("action_type") or "")
        intent = str(row.get("intent") or "").strip()
        status = str(row.get("status") or "")
        policy_decision = row.get("policy_decision")
        created_at = _as_datetime(row.get("created_at"))
        risk_score = row.get("risk_score")
        action_id = str(row.get("id") or "")
        if not _scoped(row, workspace_id=workspace_id, project_id=project_id):
            continue
        if action_type not in allowed_action_types or not action_id or not intent:
            continue
        if not status or not isinstance(risk_score, int) or not 0 <= risk_score <= 100:
            continue
        if not isinstance(policy_decision, dict) or created_at is None:
            continue
        candidates.append(
            TodayRecommendation(
                action_id=action_id,
                workspace_id=workspace_id,
                project_id=project_id,
                action_type=action_type,
                intent=intent,
                status=status,
                risk_score=risk_score,
                policy_decision=dict(policy_decision),
                created_at=created_at,
            )
        )
    if not candidates:
        return None
    return max(candidates, key=lambda item: (item.created_at, item.action_id))


def build_today_read_model(
    *,
    workspace_id: str,
    project_id: str,
    action_rows: Iterable[Mapping[str, Any]],
    alert_observations: Iterable[TodayAlertObservation],
    audit_rows: Iterable[Mapping[str, Any]],
    allowed_action_types: Set[str],
    recommendation_source_available: bool = True,
    alerts_source_available: bool = True,
    decision_audit_source_available: bool = True,
) -> TodayReadModel:
    """Build one bounded project view and fail closed on scope mismatches.

    ``alert_observations`` must already have been built by ``AlertCore``.  A
    caller that cannot establish the scope must not call this function with
    an empty list and claim that the project is quiet; the API adapter returns
    an authorization/data error before building the model instead.
    """
    if not workspace_id or not project_id:
        raise ValueError("Today read model requires workspace and project scope")

    recommendation = _select_recommendation(
        action_rows,
        workspace_id=workspace_id,
        project_id=project_id,
        allowed_action_types=allowed_action_types,
    )
    scoped_alerts = tuple(
        item
        for item in alert_observations
        if item.alert.workspace_id == workspace_id and item.alert.project_id == project_id
    )
    scoped_events: list[TodayDecisionEvent] = []
    for row in audit_rows:
        if not _scoped(row, workspace_id=workspace_id, project_id=project_id):
            continue
        event_id = str(row.get("id") or "")
        event_type = str(row.get("event_type") or "")
        actor_type = str(row.get("actor_type") or "")
        actor_id = str(row.get("actor_id") or "")
        explanation = str(row.get("explanation") or "").strip()
        occurred_at = _as_datetime(row.get("occurred_at"))
        if not all((event_id, event_type, actor_type, actor_id, explanation)):
            continue
        if occurred_at is None:
            continue
        scoped_events.append(
            TodayDecisionEvent(
                event_id=event_id,
                workspace_id=workspace_id,
                project_id=project_id,
                event_type=event_type,
                actor_type=actor_type,
                actor_id=actor_id,
                explanation=explanation,
                occurred_at=occurred_at,
            )
        )
    scoped_events.sort(key=lambda item: (item.occurred_at, item.event_id), reverse=True)

    return TodayReadModel(
        workspace_id=workspace_id,
        project_id=project_id,
        recommendation=recommendation,
        recommendation_unavailable=(
            None
            if recommendation is not None
            else TodayUnavailable(
                "no_saved_typed_action" if recommendation_source_available else "typed_action_source_unavailable"
            )
        ),
        risk_alerts=scoped_alerts,
        risk_alerts_unavailable=(None if alerts_source_available else TodayUnavailable("alerts_source_unavailable")),
        decision_audit=tuple(scoped_events),
        decision_audit_unavailable=(
            None if decision_audit_source_available else TodayUnavailable("decision_audit_source_unavailable")
        ),
        kpi=TodayUnavailable("canonical_kpi_model_unavailable"),
        evidence=TodayUnavailable("canonical_evidence_model_unavailable"),
    )


__all__ = [
    "TodayAlertObservation",
    "TodayDecisionEvent",
    "TodayEvidenceItem",
    "TodayKpi",
    "TodayKpiMoney",
    "TodayReadModel",
    "TodayRecommendation",
    "TodayUnavailable",
    "build_today_read_model",
    "decimal_to_minor",
]
