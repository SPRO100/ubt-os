"""Canonical browser and deterministic Telegram control-surface lifecycle.

This module is deliberately transport-neutral.  It owns validation,
authorization, idempotency, context fencing and honest delivery states; a
transport adapter only supplies a subject and renders the returned state.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Any
from ubt_os.api.control_surface_contracts import CapabilityPermission, ControlSurfaceMutationRequest, CursorPage
from ubt_os.core.control_surface_persistence import (
    ControlSurfaceStateStore,
    ControlSurfaceStoreUnavailable,
    InMemoryControlSurfaceStateStore,
    Partition,
)
from ubt_os.api.money_contracts import Money
from ubt_os.core.attribution_economics_core import (
    AttributionDisposition,
    AttributionEventType,
    AttributionLedger,
    EconomicsLedger,
    ProfitTotals,
)
from ubt_os.core.content_production_core import ContentArtifact, ContentProductionPipeline
from ubt_os.core.publication_core import (
    AccountFleet,
    AccountHealth,
    AccountRecord,
    AccountSafetyState,
    BoundaryViolation,
    CalendarCore,
    PublicationCore,
)
from ubt_os.core.report_presentation import Detail, RenderedReport, render
from ubt_os.core.reporting_core import ReportConfidence, ReportPeriod, ReportRecord, ReportSnapshot, ReportingCore


class Surface(StrEnum):
    BROWSER = "browser"
    TELEGRAM_FAKE = "telegram_fake"


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class Lifecycle(StrEnum):
    READY = "ready"
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"
    #: Sent back to its author with a note. Distinct from REJECTED on purpose:
    #: "no" and "not like this" call for different next steps, and collapsing
    #: them loses the only information the author needs. Canonical v3 §7.5
    #: enumerates execution states and does not name this one; it is a
    #: repository Core state for the approval decision, and the canonical
    #: specification files are unchanged.
    REVISION_REQUESTED = "revision_requested"
    RETRYABLE = "retryable"
    DLQ = "dlq"
    DUPLICATE = "duplicate"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class NormalizedError:
    code: str
    message: str
    retryable: bool = False


@dataclass(frozen=True, slots=True)
class Identity:
    user_id: str
    role: Role
    project_ids: frozenset[str]
    authenticated: bool = True
    server_verified: bool = False

    @classmethod
    def server_principal(cls, user_id: str, role: Role, project_ids: frozenset[str]) -> "Identity":
        return cls(user_id, role, project_ids, authenticated=True, server_verified=True)


@dataclass(frozen=True, slots=True)
class WorkspaceContext:
    workspace_id: str
    project_id: str
    subproject_id: str | None = None
    version: int = 1


@dataclass(frozen=True, slots=True)
class ActionProposal:
    action_id: str
    context: WorkspaceContext
    action_type: str
    reason: str
    approval_required: bool
    state: Lifecycle = Lifecycle.PROPOSED
    executed: bool = False
    confirmation_token: str = ""
    risk: str = "standard"
    #: What the approver asked to be changed. Empty unless revision was asked.
    revision_note: str = ""
    #: The proposal this one replaces, when an author answered a revision.
    supersedes: str | None = None


@dataclass(frozen=True, slots=True)
class SurfaceResponse:
    surface: Surface
    lifecycle: Lifecycle
    context: WorkspaceContext | None = None
    action: ActionProposal | None = None
    report: ReportSnapshot | None = None
    delivery: Lifecycle = Lifecycle.READY
    error: NormalizedError | None = None
    duplicate: bool = False
    trace_id: str = ""
    controls: tuple[str, ...] = ()
    dashboard_link: str | None = None


@dataclass(frozen=True, slots=True)
class SurfaceProjection:
    """A read-only view of one project for an operator screen.

    ``authorized`` defaults to ``False`` so a projection built by accident —
    or by a future branch that forgets to set it — denies rather than
    discloses.  ``state_is_durable`` travels with the data because a view
    assembled from a non-durable store is a different claim than one that
    survived a restart, and the screen has to be able to say which it is.
    """

    authorized: bool = False
    context: "WorkspaceContext | None" = None
    active_context: "WorkspaceContext | None" = None
    awaiting_decision: tuple[ActionProposal, ...] = ()
    settled: tuple[ActionProposal, ...] = ()
    paused: bool = False
    state_is_durable: bool = False
    #: What this identity may decide, per action type.  Advisory only: it lets
    #: a screen stop offering a decision the caller cannot make, and it is
    #: never the thing that enforces it.  The server re-checks every decision.
    permissions: tuple[CapabilityPermission, ...] = ()
    error: NormalizedError | None = None


@dataclass(frozen=True, slots=True)
class RenderedReportPair:
    """One report in both forms, rendered by the same code path."""

    report_id: str
    concise: RenderedReport
    explained: RenderedReport


@dataclass(frozen=True, slots=True)
class ReportProjection:
    """Read-only reports for one project.

    ``authorized`` defaults to ``False`` for the same reason it does on
    :class:`SurfaceProjection`: an accidental construction must deny.
    """

    authorized: bool = False
    items: tuple[RenderedReportPair, ...] = ()
    error: NormalizedError | None = None


@dataclass(frozen=True, slots=True)
class FleetSummary:
    total: int = 0
    publishable: int = 0
    needs_attention: int = 0
    warming: int = 0


@dataclass(frozen=True, slots=True)
class FleetProjection:
    """A read-only page of one project's account fleet.

    ``authorized`` defaults to ``False`` for the same reason it does on
    :class:`SurfaceProjection`. ``summary`` is computed over the whole scoped
    fleet, not just the returned page, so an operator sees the true count of
    accounts needing attention even when the page itself is empty.
    """

    authorized: bool = False
    accounts: tuple[AccountRecord, ...] = ()
    summary: FleetSummary | None = None
    next_cursor: str | None = None
    error: NormalizedError | None = None


#: An account whose health/safety asks for a human before it publishes again.
_ATTENTION_HEALTH = frozenset({AccountHealth.DEGRADED, AccountHealth.BLOCKED, AccountHealth.PAUSED})
_ATTENTION_SAFETY = frozenset({AccountSafetyState.MANUAL_REVIEW, AccountSafetyState.PAUSED})


def fleet_view(
    fleet: AccountFleet,
    *,
    identity: Identity,
    workspace_id: str,
    project_id: str,
    subproject_id: str | None = None,
    cursor: str | None = None,
    limit: int = 100,
) -> FleetProjection:
    """One project's account fleet, scoped and summarized, as a pure read.

    Authorization mirrors :meth:`ControlSurfaceEngine._authorized`: identity
    must be server-verified and the project must be in its granted set. This
    module owns identity and role; `AccountFleet` does not and must not, so
    the check lives here rather than being duplicated with a weaker version
    inside `publication_core`.
    """
    if not (
        _bounded_identifier(identity.user_id, required=True)
        and _bounded_identifier(workspace_id, required=True)
        and _bounded_identifier(project_id, required=True)
        and _bounded_identifier(subproject_id, required=False)
    ):
        return FleetProjection(error=NormalizedError("invalid_scope", "identifier is out of bounds"))
    if not (identity.authenticated and identity.server_verified and project_id in identity.project_ids):
        return FleetProjection(error=NormalizedError("not_authorized", "identity may not read this project"))

    # AccountFleet.page() raises on an out-of-range limit rather than
    # clamping it — appropriate for a method callers are expected to use
    # correctly, but this one is reached from an HTTP query parameter with
    # no range validation of its own. Clamping here, the same way the other
    # reads in this module already do, means a bad `limit` still resolves to
    # a page rather than an unhandled 500.
    bounded_limit = max(1, min(limit, AccountFleet.MAX_PAGE_SIZE))
    try:
        page = fleet.page(
            workspace_id=workspace_id,
            project_id=project_id,
            subproject_id=subproject_id,
            cursor=cursor,
            limit=bounded_limit,
        )
    except ValueError:
        # A malformed cursor, or one pointing past a fleet that has since
        # shrunk, is not a caller error worth a 500 — it is what a client
        # legitimately gets after being idle across a page-size change. The
        # honest, unsurprising recovery is the first page, the same page a
        # fresh request with no cursor at all would have received.
        page = fleet.page(
            workspace_id=workspace_id,
            project_id=project_id,
            subproject_id=subproject_id,
            cursor=None,
            limit=bounded_limit,
        )

    total = 0
    publishable = 0
    needs_attention = 0
    warming = 0
    for batch in fleet.batches(workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id):
        for account in batch:
            total += 1
            if account.publishable:
                publishable += 1
            if account.health in _ATTENTION_HEALTH or account.safety in _ATTENTION_SAFETY:
                needs_attention += 1
            if account.safety is AccountSafetyState.WARMUP:
                warming += 1

    return FleetProjection(
        authorized=True,
        accounts=page.items,
        summary=FleetSummary(total=total, publishable=publishable, needs_attention=needs_attention, warming=warming),
        next_cursor=page.next_cursor,
    )


@dataclass(frozen=True, slots=True)
class PipelineProjection:
    """A read-only page of one project's content lineage.

    ``authorized`` defaults to ``False`` for the same reason it does on the
    other projections. ``by_stage`` is computed over the whole scoped set of
    artifacts, not just the returned page, so the stage counts stay accurate
    even when the visible page is narrow.
    """

    authorized: bool = False
    items: tuple[ContentArtifact, ...] = ()
    by_stage: tuple[tuple[str, int], ...] = ()
    error: NormalizedError | None = None


#: Repository-only bound: `ContentProductionPipeline.artifacts` is a plain
#: dict with no cursor of its own, so a read must cap what it returns rather
#: than trusting the caller's `limit`.
_PIPELINE_PAGE_MAX = 500


def content_pipeline_view(
    pipeline: ContentProductionPipeline,
    *,
    identity: Identity,
    workspace_id: str,
    project_id: str,
    subproject_id: str | None = None,
    limit: int = 100,
) -> PipelineProjection:
    """One project's content lineage, scoped and summarized, as a pure read.

    Authorization mirrors :func:`fleet_view`'s: this module owns identity and
    role, `content_production_core` does not, so the check belongs here
    rather than being reimplemented — more weakly — inside that module.

    `ContentProductionPipeline.artifacts` has no pagination of its own, so
    this filters and bounds every artifact in one pass rather than exposing
    an unbounded scan as a "page".
    """
    if not (
        _bounded_identifier(identity.user_id, required=True)
        and _bounded_identifier(workspace_id, required=True)
        and _bounded_identifier(project_id, required=True)
        and _bounded_identifier(subproject_id, required=False)
    ):
        return PipelineProjection(error=NormalizedError("invalid_scope", "identifier is out of bounds"))
    if not (identity.authenticated and identity.server_verified and project_id in identity.project_ids):
        return PipelineProjection(error=NormalizedError("not_authorized", "identity may not read this project"))

    by_stage: dict[str, int] = {}
    page: list[ContentArtifact] = []
    bounded = max(1, min(limit, _PIPELINE_PAGE_MAX))
    for artifact in pipeline.artifacts.values():
        if artifact.workspace_id != workspace_id or artifact.project_id != project_id:
            continue
        if subproject_id is not None and artifact.subproject_id != subproject_id:
            continue
        by_stage[artifact.stage.value] = by_stage.get(artifact.stage.value, 0) + 1
        if len(page) < bounded:
            page.append(artifact)

    return PipelineProjection(
        authorized=True,
        items=tuple(page),
        by_stage=tuple(sorted(by_stage.items())),
    )


@dataclass(frozen=True, slots=True)
class CalendarEntry:
    """One planned publication, with the platform/artifact/state the raw
    :class:`~ubt_os.core.publication_core.CalendarSlot` does not carry on its
    own -- joined in from :class:`PublicationCore` and
    :class:`ContentProductionPipeline` rather than fabricated."""

    slot_id: str
    publication_id: str
    account_id: str
    scheduled_for: datetime
    state: str
    platform: str | None = None
    artifact_id: str | None = None


@dataclass(frozen=True, slots=True)
class CalendarProjection:
    """A read-only page of one project's publication calendar."""

    authorized: bool = False
    items: tuple[CalendarEntry, ...] = ()
    error: NormalizedError | None = None


_CALENDAR_PAGE_MAX = 500


def calendar_view(
    calendar: CalendarCore,
    publications: PublicationCore,
    pipeline: ContentProductionPipeline,
    *,
    identity: Identity,
    workspace_id: str,
    project_id: str,
    subproject_id: str | None = None,
    limit: int = 100,
) -> CalendarProjection:
    """Join `CalendarSlot` + `PublicationRecord` + `ContentArtifact` into one
    scheduling row, entirely server-side.

    `CalendarSlot` on its own carries no platform, artifact or publication
    state -- the reference screen wants all three. Rather than the client
    fabricating them, this performs the join once here: `PublicationRecord`
    (looked up by the slot's own `publication_id`) supplies `state` and the
    artifact reference; `ContentArtifact` (looked up by that reference)
    supplies `platform`. A slot whose publication record cannot be found
    (should not happen -- `PublicationCore.schedule` is what creates a slot
    in the first place) is skipped rather than reported with fabricated
    values.

    Authorization mirrors :func:`content_pipeline_view` and :func:`fleet_view`.
    """
    if not (
        _bounded_identifier(identity.user_id, required=True)
        and _bounded_identifier(workspace_id, required=True)
        and _bounded_identifier(project_id, required=True)
        and _bounded_identifier(subproject_id, required=False)
    ):
        return CalendarProjection(error=NormalizedError("invalid_scope", "identifier is out of bounds"))
    if not (identity.authenticated and identity.server_verified and project_id in identity.project_ids):
        return CalendarProjection(error=NormalizedError("not_authorized", "identity may not read this project"))

    bounded = max(1, min(limit, _CALENDAR_PAGE_MAX))
    entries: list[CalendarEntry] = []
    for slot in calendar.slots(workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id):
        if len(entries) >= bounded:
            break
        try:
            record = publications.get(
                slot.publication_id,
                workspace_id=workspace_id,
                project_id=project_id,
                subproject_id=slot.subproject_id,
            )
        except BoundaryViolation:
            continue
        artifact = pipeline.artifacts.get(record.request.content_ref)
        entries.append(
            CalendarEntry(
                slot_id=slot.slot_id,
                publication_id=slot.publication_id,
                account_id=slot.account_id,
                scheduled_for=slot.scheduled_for,
                state=str(record.state),
                platform=artifact.platform if artifact is not None else None,
                artifact_id=artifact.artifact_id if artifact is not None else None,
            )
        )

    return CalendarProjection(authorized=True, items=tuple(entries))


@dataclass(frozen=True, slots=True)
class AttributionSummary:
    """Conversion coverage for one project.

    ``coverage`` is ``None`` rather than ``0`` when there are no conversions
    to measure against — a project with nothing to attribute yet is a
    different claim than one where every conversion failed to attribute, and
    collapsing them into the same number would erase that difference.
    """

    conversions: int = 0
    unattributed: int = 0
    coverage: float | None = None


@dataclass(frozen=True, slots=True)
class ProfitCenterProjection:
    """Revenue, cost and profit by currency, plus attribution coverage.

    ``authorized`` defaults to ``False`` for the same reason it does on the
    other projections. Rounding remainders are deliberately absent:
    `MonetizationRegistry.calculate` computes a `rounding_note` per call but
    nothing durable stores it, so there is no ledger here to read — serving
    an empty list would claim "every calculation was exact" when the honest
    claim is "this was never recorded."
    """

    authorized: bool = False
    profit_by_currency: tuple[ProfitTotals, ...] = ()
    attribution: AttributionSummary | None = None
    error: NormalizedError | None = None


def _rescale(amount: int, from_scale: int, to_scale: int) -> int:
    """Convert a minor-unit amount between explicit base-10 scales."""
    return amount * 10 ** (to_scale - from_scale)


def _add_profit_totals(first: ProfitTotals, second: ProfitTotals) -> ProfitTotals:
    """Sum two same-currency totals, e.g. from different markets.

    Each `ProfitTotals` was already computed correctly, in isolation, by
    `EconomicsLedger.totals`; this only combines two already-honest results
    and never re-derives revenue or cost from raw events, so it cannot
    reintroduce a reversal/correction bug that ledger already guards against.
    """
    scale = max(first.revenue.scale, second.revenue.scale)
    revenue = _rescale(first.revenue.amount, first.revenue.scale, scale) + _rescale(
        second.revenue.amount, second.revenue.scale, scale
    )
    cost = _rescale(first.cost.amount, first.cost.scale, scale) + _rescale(second.cost.amount, second.cost.scale, scale)
    currency = first.currency
    return ProfitTotals(
        currency=currency,
        revenue=Money(amount=revenue, scale=scale, currency=currency),
        cost=Money(amount=cost, scale=scale, currency=currency),
        profit=Money(amount=revenue - cost, scale=scale, currency=currency),
    )


def profit_center_view(
    *,
    economics_ledger: EconomicsLedger,
    attribution_ledger: AttributionLedger,
    identity: Identity,
    workspace_id: str,
    project_id: str,
    subproject_id: str | None = None,
) -> ProfitCenterProjection:
    """One project's profit and attribution coverage, as a pure read.

    Both ledgers scope `.totals()`/`.by_project()` to one market at a time;
    neither offers a project-wide, all-markets call. This enumerates the
    markets actually present in the project's own events — never a caller-
    supplied list, which could otherwise be used to probe scopes the caller
    was never authorized for — and combines results per currency without
    ever summing across currencies.
    """
    if not (
        _bounded_identifier(identity.user_id, required=True)
        and _bounded_identifier(workspace_id, required=True)
        and _bounded_identifier(project_id, required=True)
        and _bounded_identifier(subproject_id, required=False)
    ):
        return ProfitCenterProjection(error=NormalizedError("invalid_scope", "identifier is out of bounds"))
    if not (identity.authenticated and identity.server_verified and project_id in identity.project_ids):
        return ProfitCenterProjection(error=NormalizedError("not_authorized", "identity may not read this project"))

    def _in_scope(event_workspace: str, event_project: str, event_subproject: str | None) -> bool:
        return (
            event_workspace == workspace_id
            and event_project == project_id
            and (subproject_id is None or event_subproject == subproject_id)
        )

    economics_markets = {
        event.market_id
        for event in economics_ledger.events
        if _in_scope(event.workspace_id, event.project_id, event.subproject_id)
    }
    merged: dict[str, ProfitTotals] = {}
    for market_id in economics_markets:
        for currency, totals in economics_ledger.totals(
            project_id, workspace_id=workspace_id, market_id=market_id, subproject_id=subproject_id
        ).items():
            merged[currency] = _add_profit_totals(merged[currency], totals) if currency in merged else totals

    attribution_markets = {
        event.market_id
        for event in attribution_ledger.events
        if _in_scope(event.workspace_id, event.project_id, event.subproject_id)
    }
    conversions = 0
    unattributed = 0
    for market_id in attribution_markets:
        for event in attribution_ledger.by_project(
            project_id, workspace_id=workspace_id, market_id=market_id, subproject_id=subproject_id, limit=1000
        ):
            if event.event_type is not AttributionEventType.CONVERSION:
                continue
            conversions += 1
            if event.disposition is AttributionDisposition.UNKNOWN:
                unattributed += 1

    return ProfitCenterProjection(
        authorized=True,
        profit_by_currency=tuple(sorted(merged.values(), key=lambda item: item.currency)),
        attribution=AttributionSummary(
            conversions=conversions,
            unattributed=unattributed,
            coverage=((conversions - unattributed) / conversions) if conversions else None,
        ),
    )


@dataclass(slots=True)
class _Thread:
    context: WorkspaceContext | None = None
    actions: dict[str, ActionProposal] = field(default_factory=dict)
    reports: dict[str, ReportSnapshot] = field(default_factory=dict)
    processed: set[str] = field(default_factory=set)
    deliveries: dict[str, Lifecycle] = field(default_factory=dict)


#: Identifier bound shared with the Project Brain boundary.  Keys are built
#: from these values, so an unbounded identifier would otherwise escape the
#: state machine as a store ``ValueError`` instead of a normalized rejection.
MAX_IDENTIFIER_LENGTH = 200


def _bounded_identifier(value: str | None, *, required: bool) -> bool:
    if value is None:
        return not required
    return bool(value) and len(value) <= MAX_IDENTIFIER_LENGTH


def _key(*parts: str | None) -> str:
    """Unambiguous composite key; JSON keeps separators out of the values."""
    return json.dumps(list(parts), separators=(",", ":"))


def _encode_context(context: WorkspaceContext | None) -> dict[str, Any] | None:
    if context is None:
        return None
    return {
        "workspace_id": context.workspace_id,
        "project_id": context.project_id,
        "subproject_id": context.subproject_id,
        "version": context.version,
    }


def _decode_context(document: dict[str, Any] | None) -> WorkspaceContext | None:
    if document is None:
        return None
    return WorkspaceContext(
        workspace_id=document["workspace_id"],
        project_id=document["project_id"],
        subproject_id=document["subproject_id"],
        version=document["version"],
    )


def _encode_action(action: ActionProposal) -> dict[str, Any]:
    return {
        "action_id": action.action_id,
        "context": _encode_context(action.context),
        "action_type": action.action_type,
        "reason": action.reason,
        "approval_required": action.approval_required,
        "state": action.state.value,
        "executed": action.executed,
        "confirmation_token": action.confirmation_token,
        "risk": action.risk,
        "revision_note": action.revision_note,
        "supersedes": action.supersedes,
    }


def _decode_action(document: dict[str, Any]) -> ActionProposal:
    context = _decode_context(document["context"])
    if context is None:
        raise ValueError("stored action proposal has no context")
    return ActionProposal(
        action_id=document["action_id"],
        context=context,
        action_type=document["action_type"],
        reason=document["reason"],
        approval_required=document["approval_required"],
        state=Lifecycle(document["state"]),
        executed=document["executed"],
        confirmation_token=document["confirmation_token"],
        risk=document["risk"],
        revision_note=document.get("revision_note", ""),
        supersedes=document.get("supersedes"),
    )


def _encode_report(report: ReportSnapshot) -> dict[str, Any]:
    return {
        "report_id": report.report_id,
        "project_id": report.project_id,
        "period": report.period.value,
        "record_count": report.record_count,
        "conversion_count": report.conversion_count,
        "revenue_by_currency": [list(pair) for pair in report.revenue_by_currency],
        "cost_by_currency": [list(pair) for pair in report.cost_by_currency],
        "confidence": report.confidence.value,
        "missing_data": list(report.missing_data),
        "uncertainty": list(report.uncertainty),
        "state": report.state,
        "coverage": report.coverage,
        "attribution_unknown": report.attribution_unknown,
        "pending_conversions": report.pending_conversions,
        "sample_size": report.sample_size,
    }


def _decode_report(document: dict[str, Any]) -> ReportSnapshot:
    return ReportSnapshot(
        report_id=document["report_id"],
        project_id=document["project_id"],
        period=ReportPeriod(document["period"]),
        record_count=document["record_count"],
        conversion_count=document["conversion_count"],
        revenue_by_currency=tuple((str(pair[0]), int(pair[1])) for pair in document["revenue_by_currency"]),
        cost_by_currency=tuple((str(pair[0]), int(pair[1])) for pair in document["cost_by_currency"]),
        confidence=ReportConfidence(document["confidence"]),
        missing_data=tuple(document["missing_data"]),
        uncertainty=tuple(document["uncertainty"]),
        state=document["state"],
        coverage=document["coverage"],
        attribution_unknown=document["attribution_unknown"],
        pending_conversions=document["pending_conversions"],
        sample_size=document["sample_size"],
    )


def _encode_thread(thread: _Thread) -> dict[str, Any]:
    return {
        "context": _encode_context(thread.context),
        "actions": {action_id: _encode_action(action) for action_id, action in thread.actions.items()},
        "reports": {report_id: _encode_report(report) for report_id, report in thread.reports.items()},
        "processed": sorted(thread.processed),
        "deliveries": {report_id: state.value for report_id, state in thread.deliveries.items()},
    }


def _decode_thread(document: dict[str, Any]) -> _Thread:
    return _Thread(
        context=_decode_context(document["context"]),
        actions={action_id: _decode_action(item) for action_id, item in document["actions"].items()},
        reports={report_id: _decode_report(item) for report_id, item in document["reports"].items()},
        processed=set(document["processed"]),
        deliveries={report_id: Lifecycle(state) for report_id, state in document["deliveries"].items()},
    )


class ThreadKind(StrEnum):
    """Closed set. A Strategy Lab conversation creates no permission and is
    not bound to any project; a Project Thread is bound to exactly one
    project. The distinction is structural, not just a label: a Strategy Lab
    thread's key carries no project identifier at all (see
    :func:`thread_id_for`), and neither kind's message log has any code path
    into `ControlSurfaceEngine.dispatch`'s action ledger -- posting a message
    creates no proposal, in either kind."""

    PROJECT_THREAD = "project_thread"
    STRATEGY_LAB = "strategy_lab"


@dataclass(frozen=True, slots=True)
class ThreadMessage:
    sequence: int
    #: Always "user": this module makes no provider call, so nothing here
    #: ever originates an "orchestrator"-authored reply.
    author: str
    text: str
    occurred_at: datetime


@dataclass(frozen=True, slots=True)
class ThreadProjection:
    authorized: bool = False
    kind: ThreadKind = ThreadKind.STRATEGY_LAB
    messages: tuple[ThreadMessage, ...] = ()
    error: NormalizedError | None = None


_MESSAGE_TEXT_MAX = 4000
_MESSAGE_LOG_MAX = 500


def thread_id_for(
    kind: ThreadKind,
    *,
    identity: Identity,
    workspace_id: str,
    project_id: str | None = None,
    subproject_id: str | None = None,
) -> str:
    """Deterministic per-kind key, structurally collision-free between kinds.

    `PROJECT_THREAD` reuses the same four-part shape
    (kind, user, workspace, project, subproject) `ControlSurfaceEngine`'s own
    action/report thread already keys by -- a Project Thread's messages and
    its actions are addressed the same way. `STRATEGY_LAB` carries no
    project component at all: its key cannot collide with any
    `PROJECT_THREAD` key because the two are never built from the same
    number of parts, not merely because their literal kind tags differ.
    """
    if kind is ThreadKind.PROJECT_THREAD:
        if not project_id:
            raise ValueError("a project thread requires a project id")
        return _key(str(kind), identity.user_id, workspace_id, project_id, subproject_id)
    if project_id is not None or subproject_id is not None:
        raise ValueError("a strategy lab thread is not scoped to a project")
    return _key(str(kind), identity.user_id, workspace_id)


def _encode_messages(messages: tuple[ThreadMessage, ...]) -> dict[str, Any]:
    return {
        "messages": [
            {
                "sequence": message.sequence,
                "author": message.author,
                "text": message.text,
                "occurred_at": message.occurred_at.isoformat(),
            }
            for message in messages
        ]
    }


def _decode_messages(document: dict[str, Any] | None) -> tuple[ThreadMessage, ...]:
    if document is None:
        return ()
    return tuple(
        ThreadMessage(
            sequence=int(item["sequence"]),
            author=str(item["author"]),
            text=str(item["text"]),
            occurred_at=datetime.fromisoformat(str(item["occurred_at"])),
        )
        for item in document["messages"]
    )


class ControlSurfaceEngine:
    """One canonical state machine shared by browser and fake Telegram.

    The engine keeps no state of its own.  All thread, active-context and
    idempotency state lives behind :class:`ControlSurfaceStateStore`, so
    replacing the repository adapter with a server-owned durable adapter does
    not change a single lifecycle rule.
    """

    def __init__(self, store: ControlSurfaceStateStore | None = None) -> None:
        self._store: ControlSurfaceStateStore = store or InMemoryControlSurfaceStateStore()
        self._reporting = ReportingCore()

    @property
    def state_store(self) -> ControlSurfaceStateStore:
        return self._store

    def state_is_durable(self) -> bool:
        """Honest durability of the configured backend, never assumed."""
        return bool(getattr(self._store, "durable", False))

    @staticmethod
    def _trace(surface: Surface, request_id: str) -> str:
        return hashlib.sha256(f"{surface}:{request_id}".encode()).hexdigest()[:24]

    @staticmethod
    def _token(action_id: str, context_version: int) -> str:
        return hashlib.sha256(f"{action_id}:{context_version}".encode()).hexdigest()[:20]

    @staticmethod
    def context_switch_token(current: WorkspaceContext, target: WorkspaceContext) -> str:
        return hashlib.sha256(f"{current.workspace_id}:{current.project_id}:{current.subproject_id}:{current.version}->{target.workspace_id}:{target.project_id}:{target.subproject_id}".encode()).hexdigest()[:20]

    @staticmethod
    def _reject(surface: Surface, request_id: str, code: str, message: str, *, retryable: bool = False) -> SurfaceResponse:
        return SurfaceResponse(surface, Lifecycle.REJECTED, error=NormalizedError(code, message, retryable), trace_id=ControlSurfaceEngine._trace(surface, request_id))

    @staticmethod
    def _thread_key(identity: Identity, context: WorkspaceContext) -> str:
        return _key(identity.user_id, context.workspace_id, context.project_id, context.subproject_id)

    @staticmethod
    def _scope_key(identity: Identity, context: WorkspaceContext) -> str:
        return _key(identity.user_id, context.workspace_id)

    def _thread(self, identity: Identity, context: WorkspaceContext) -> tuple[str, _Thread]:
        key = self._thread_key(identity, context)
        document = self._store.read(Partition.THREAD, key)
        thread = _decode_thread(document) if document is not None else _Thread()
        if thread.context is None:
            thread.context = context
        scope = self._scope_key(identity, context)
        if thread.context is not None and self._store.read(Partition.ACTIVE_CONTEXT, scope) is None:
            self._set_active_context(scope, thread.context)
        self._save_thread(key, thread)
        return key, thread

    def _save_thread(self, key: str, thread: _Thread) -> None:
        self._store.write(Partition.THREAD, key, _encode_thread(thread))

    def is_paused(self, workspace_id: str) -> bool:
        """Whether a workspace-wide emergency pause is in force.

        Fails closed: if the store cannot answer, this reports paused rather
        than running. The alternative — treating an outage as "not paused"
        — would let actions proceed during exactly the moment nobody can
        confirm whether a deliberate stop is in force. The bool-only return
        can't also say "unknown"; a caller that needs to distinguish an
        outage from a confirmed state should go through `dispatch` or a
        projection, both of which surface `state_store_unavailable`
        explicitly instead of collapsing it into this fail-closed default.
        """
        try:
            document = self._store.read(Partition.WORKSPACE_PAUSE, _key(workspace_id))
        except ControlSurfaceStoreUnavailable:
            return True
        return bool(document and document.get("paused"))

    def _set_paused(self, workspace_id: str, *, paused: bool, actor: str, action: str) -> None:
        self._store.write(
            Partition.WORKSPACE_PAUSE,
            _key(workspace_id),
            {"paused": paused, "actor": actor, "action": action},
        )

    def _active_context(self, scope_key: str) -> WorkspaceContext | None:
        document = self._store.read(Partition.ACTIVE_CONTEXT, scope_key)
        return _decode_context(document["context"]) if document is not None else None

    def _set_active_context(self, scope_key: str, context: WorkspaceContext) -> None:
        self._store.write(Partition.ACTIVE_CONTEXT, scope_key, {"context": _encode_context(context)})

    @staticmethod
    def _bounded_scope(identity: Identity, context: WorkspaceContext) -> bool:
        """Keys are derived from these values; unbounded input is rejected."""
        return (
            _bounded_identifier(identity.user_id, required=True)
            and _bounded_identifier(context.workspace_id, required=True)
            and _bounded_identifier(context.project_id, required=True)
            and _bounded_identifier(context.subproject_id, required=False)
        )

    def _authorized(self, identity: Identity, context: WorkspaceContext) -> bool:
        return identity.authenticated and identity.server_verified and context.project_id in identity.project_ids

    #: Approving one of these puts the workspace into emergency pause.
    _PAUSING_ACTIONS = frozenset({"orchestrator.pause", "orchestrator.stop"})
    #: The only action that may be proposed or approved while paused.
    _RESUME_ACTION = "orchestrator.resume"

    # proposal roles are intentionally broader than approval roles.  Editors
    # may prepare proposals, but may never make final decisions.
    _ACTION_POLICIES: dict[str, tuple[frozenset[Role], frozenset[Role], str]] = {
        "report.preview": (frozenset({Role.OWNER, Role.ADMIN, Role.EDITOR}), frozenset({Role.OWNER, Role.ADMIN}), "standard"),
        "publication.publish": (frozenset({Role.OWNER, Role.ADMIN, Role.EDITOR}), frozenset({Role.OWNER}), "high"),
        "policy.activate": (frozenset({Role.OWNER, Role.ADMIN, Role.EDITOR}), frozenset({Role.OWNER}), "high"),
        "project.create": (frozenset({Role.OWNER, Role.ADMIN, Role.EDITOR}), frozenset({Role.OWNER}), "high"),
        "project.resume": (frozenset({Role.OWNER, Role.ADMIN, Role.EDITOR}), frozenset({Role.OWNER}), "high"),
        "orchestrator.pause": (frozenset({Role.OWNER, Role.ADMIN, Role.EDITOR}), frozenset({Role.OWNER, Role.ADMIN}), "standard"),
        "orchestrator.stop": (frozenset({Role.OWNER, Role.ADMIN, Role.EDITOR}), frozenset({Role.OWNER}), "high"),
        "orchestrator.resume": (frozenset({Role.OWNER, Role.ADMIN, Role.EDITOR}), frozenset({Role.OWNER}), "high"),
    }

    def dispatch(
        self,
        *,
        surface: Surface,
        identity: Identity,
        context: WorkspaceContext,
        command: str,
        request_id: str,
        action_type: str | None = None,
        confirmation_token: str | None = None,
        report_period: ReportPeriod | None = None,
        records: tuple[ReportRecord, ...] = (),
        delivery_available: bool = True,
        delivery_state: Lifecycle | None = None,
        expected_sources: tuple[str, ...] = (),
        stale: bool = False,
        period_start: Any = None,
        period_end: Any = None,
        switch_confirmation_token: str | None = None,
        revision_note: str | None = None,
        supersedes: str | None = None,
    ) -> SurfaceResponse:
        """Validate and execute one command, or report an honest outage.

        The actual logic lives in `_dispatch_unsafe`; this only adds the
        boundary an adapter failure crosses through.  Wrapping here, once,
        rather than at each of the dozen call sites `_dispatch_unsafe` makes
        against the store, means an adapter outage can never fall through as
        a silent `None` read partway through a command — it always resolves
        to `Lifecycle.UNAVAILABLE`, distinct from every other rejection.
        """
        try:
            return self._dispatch_unsafe(
                surface=surface,
                identity=identity,
                context=context,
                command=command,
                request_id=request_id,
                action_type=action_type,
                confirmation_token=confirmation_token,
                report_period=report_period,
                records=records,
                delivery_available=delivery_available,
                delivery_state=delivery_state,
                expected_sources=expected_sources,
                stale=stale,
                period_start=period_start,
                period_end=period_end,
                switch_confirmation_token=switch_confirmation_token,
                revision_note=revision_note,
                supersedes=supersedes,
            )
        except ControlSurfaceStoreUnavailable:
            return SurfaceResponse(
                surface,
                Lifecycle.UNAVAILABLE,
                context=context,
                error=NormalizedError("state_store_unavailable", "state store is unavailable", retryable=True),
                trace_id=self._trace(surface, request_id),
            )

    def _dispatch_unsafe(
        self,
        *,
        surface: Surface,
        identity: Identity,
        context: WorkspaceContext,
        command: str,
        request_id: str,
        action_type: str | None = None,
        confirmation_token: str | None = None,
        report_period: ReportPeriod | None = None,
        records: tuple[ReportRecord, ...] = (),
        delivery_available: bool = True,
        delivery_state: Lifecycle | None = None,
        expected_sources: tuple[str, ...] = (),
        stale: bool = False,
        period_start: Any = None,
        period_end: Any = None,
        switch_confirmation_token: str | None = None,
        revision_note: str | None = None,
        supersedes: str | None = None,
    ) -> SurfaceResponse:
        trace = self._trace(surface, request_id)
        if not request_id or not re.fullmatch(r"[A-Za-z0-9._:-]{1,200}", request_id):
            return self._reject(surface, request_id or "missing", "invalid_request_id", "request id is invalid")
        if any(ord(char) < 32 for char in command) or len(command) > 200:
            return self._reject(surface, request_id, "malicious_command", "command rejected")
        if not self._bounded_scope(identity, context):
            return self._reject(surface, request_id, "invalid_context_identifier", "identity or context identifier is out of bounds")
        if not self._authorized(identity, context):
            return self._reject(surface, request_id, "forbidden", "authenticated identity is not authorized for project")
        active_key = self._scope_key(identity, context)
        # Project-scoped reservation: the store owns atomicity, so a durable
        # adapter enforces the same replay rule across processes.
        if not self._store.reserve(Partition.REQUEST_LEDGER, _key(self._thread_key(identity, context), request_id)):
            return SurfaceResponse(surface, Lifecycle.DUPLICATE, context=context, duplicate=True, trace_id=trace)
        active_context = self._active_context(active_key)
        if command == "context.switch":
            current = active_context or context
            current_key, current_thread = self._thread(identity, current)
            if switch_confirmation_token != self.context_switch_token(current, context):
                return self._reject(surface, request_id, "context_confirmation_required", "context change requires explicit confirmation")
            switched_context = replace(context, version=current.version + 1)
            # The source thread is recorded first: a same-project switch maps
            # both loads to one stored entity, and saving the source last would
            # silently roll back the switch and un-clear the proposals.
            current_thread.processed.add(request_id)
            self._save_thread(current_key, current_thread)
            thread_key, thread = self._thread(identity, switched_context)
            thread.context = switched_context
            thread.actions.clear()
            self._save_thread(thread_key, thread)
            self._set_active_context(active_key, switched_context)
            return SurfaceResponse(surface, Lifecycle.READY, context=switched_context, trace_id=trace)
        thread_key, thread = self._thread(identity, context)
        if request_id in thread.processed:
            return SurfaceResponse(surface, Lifecycle.DUPLICATE, context=thread.context, duplicate=True, trace_id=trace)
        thread.processed.add(request_id)
        self._save_thread(thread_key, thread)
        if thread.context and (context.project_id != thread.context.project_id or context.version != thread.context.version) and command in {"action.confirm", "action.execute"}:
            return self._reject(surface, request_id, "stale_context", "confirmation context is stale")
        if command in {"control.pause", "control.stop"}:
            action_type = "orchestrator.pause" if command == "control.pause" else "orchestrator.stop"
            command = "action.propose"
        if command == "action.propose":
            if not action_type or not re.fullmatch(r"[a-z][a-z0-9_.-]{2,80}", action_type):
                return self._reject(surface, request_id, "invalid_action_type", "typed action type is invalid")
            policy = self._ACTION_POLICIES.get(action_type)
            if policy is None:
                return self._reject(surface, request_id, "unregistered_action", "action type is not in the closed registry")
            if identity.role not in policy[0]:
                return self._reject(surface, request_id, "proposal_forbidden", "role cannot create this proposal")
            # A pause that still lets work be proposed is not a pause.
            if action_type != self._RESUME_ACTION and self.is_paused(context.workspace_id):
                return self._reject(surface, request_id, "workspace_paused", "workspace is under emergency pause")
            superseded = None
            if supersedes is not None:
                superseded = thread.actions.get(supersedes)
                if superseded is None or superseded.state is not Lifecycle.REVISION_REQUESTED:
                    # only a proposal actually sent back may be replaced this
                    # way; otherwise a rejected action could be resurrected
                    return self._reject(surface, request_id, "not_awaiting_revision", "referenced proposal is not awaiting revision")
                if superseded.action_type != action_type:
                    return self._reject(surface, request_id, "revision_changes_action", "a revision may not change the action type")
            action_id = hashlib.sha256(f"{identity.user_id}:{request_id}".encode()).hexdigest()[:24]
            proposal = ActionProposal(action_id, context, action_type, "owner policy review required", True, confirmation_token=self._token(action_id, context.version), risk=policy[2], supersedes=supersedes if superseded else None)
            thread.actions[action_id] = proposal
            self._save_thread(thread_key, thread)
            return SurfaceResponse(surface, Lifecycle.PROPOSED, context=context, action=proposal, trace_id=trace)
        if command == "action.confirm":
            if not confirmation_token:
                return self._reject(surface, request_id, "confirmation_required", "explicit confirmation token is required")
            action = next((item for item in thread.actions.values() if item.confirmation_token == confirmation_token), None)
            if action is None or action.context != context:
                return self._reject(surface, request_id, "stale_confirmation", "confirmation token is stale or invalid")
            policy = self._ACTION_POLICIES.get(action.action_type)
            if policy is None or identity.role not in policy[1]:
                return self._reject(surface, request_id, "approval_forbidden", "only owner or admin may approve")
            if action.action_type != self._RESUME_ACTION and self.is_paused(context.workspace_id):
                return self._reject(surface, request_id, "workspace_paused", "workspace is under emergency pause")
            if action.state is Lifecycle.REVISION_REQUESTED:
                # the author was asked to change it; approving the version that
                # was sent back would silently discard the request
                return self._reject(surface, request_id, "awaiting_revision", "proposal was sent back for revision")
            if action.state is not Lifecycle.PROPOSED:
                # A decided proposal stays decided.  Without this, replaying a
                # confirmation resurrects a rejected action, and re-approving
                # an approved one fires its side effect a second time — which
                # for a pausing action means re-pausing a workspace someone
                # has since resumed.
                return self._reject(surface, request_id, "not_pending", "only a pending proposal may be approved")
            approved = replace(action, state=Lifecycle.APPROVED)
            thread.actions[action.action_id] = approved
            self._save_thread(thread_key, thread)
            # The approval is what takes effect; a proposal never pauses.
            if action.action_type in self._PAUSING_ACTIONS:
                self._set_paused(context.workspace_id, paused=True, actor=identity.user_id, action=action.action_type)
            elif action.action_type == self._RESUME_ACTION:
                self._set_paused(context.workspace_id, paused=False, actor=identity.user_id, action=action.action_type)
            return SurfaceResponse(surface, Lifecycle.APPROVED, context=context, action=approved, trace_id=trace)
        if command == "action.revise":
            # Sending back is an approval-level decision: whoever could say yes
            # is the one who may say "not like this".
            if not confirmation_token:
                return self._reject(surface, request_id, "confirmation_required", "explicit confirmation token is required")
            note = (revision_note or "").strip()
            if not note or len(note) > 1000 or any(ord(char) < 32 and char not in "\n\t" for char in note):
                return self._reject(surface, request_id, "revision_note_required", "a revision must say what to change")
            action = next((item for item in thread.actions.values() if item.confirmation_token == confirmation_token), None)
            if action is None or action.context != context:
                return self._reject(surface, request_id, "stale_confirmation", "confirmation token is stale or invalid")
            policy = self._ACTION_POLICIES.get(action.action_type)
            if policy is None or identity.role not in policy[1]:
                return self._reject(surface, request_id, "approval_forbidden", "only owner or admin may approve")
            # Sending back is a decision, so the pause covers it too.
            if action.action_type != self._RESUME_ACTION and self.is_paused(context.workspace_id):
                return self._reject(surface, request_id, "workspace_paused", "workspace is under emergency pause")
            if action.state is not Lifecycle.PROPOSED:
                return self._reject(surface, request_id, "not_pending", "only a pending proposal may be sent back")
            revised = replace(action, state=Lifecycle.REVISION_REQUESTED, revision_note=note)
            thread.actions[action.action_id] = revised
            self._save_thread(thread_key, thread)
            return SurfaceResponse(surface, Lifecycle.REVISION_REQUESTED, context=context, action=revised, trace_id=trace)
        if command == "action.reject":
            # The third canonical decision. Saying no is an approval-level
            # call, like the other two, and it is final: a rejected proposal
            # is closed, not returned for another attempt.
            if not confirmation_token:
                return self._reject(surface, request_id, "confirmation_required", "explicit confirmation token is required")
            action = next((item for item in thread.actions.values() if item.confirmation_token == confirmation_token), None)
            if action is None or action.context != context:
                return self._reject(surface, request_id, "stale_confirmation", "confirmation token is stale or invalid")
            policy = self._ACTION_POLICIES.get(action.action_type)
            if policy is None or identity.role not in policy[1]:
                return self._reject(surface, request_id, "approval_forbidden", "only owner or admin may approve")
            # A pause stops decisions, and refusing is a decision.  Rejecting
            # is harmless in itself, but exempting it would make the pause a
            # half-measure that some decisions slip past.
            if action.action_type != self._RESUME_ACTION and self.is_paused(context.workspace_id):
                return self._reject(surface, request_id, "workspace_paused", "workspace is under emergency pause")
            # A proposal sent back for revision may still be rejected outright:
            # asking for a change does not commit the approver to accepting it.
            if action.state not in (Lifecycle.PROPOSED, Lifecycle.REVISION_REQUESTED):
                return self._reject(surface, request_id, "not_pending", "only a pending proposal may be rejected")
            rejected = replace(action, state=Lifecycle.REJECTED)
            thread.actions[action.action_id] = rejected
            self._save_thread(thread_key, thread)
            return SurfaceResponse(surface, Lifecycle.REJECTED, context=context, action=rejected, trace_id=trace)
        if command == "report.request":
            period = report_period or ReportPeriod.ON_DEMAND
            report_id = hashlib.sha256(f"{identity.user_id}:{context.project_id}:{period}".encode()).hexdigest()[:24]
            if report_id in thread.reports:
                return SurfaceResponse(surface, Lifecycle.DUPLICATE, context=context, report=thread.reports[report_id], duplicate=True, trace_id=trace)
            report = self._reporting.build(report_id=report_id, project_id=context.project_id, period=period, records=records, expected_sources=expected_sources, stale=stale, period_start=period_start, period_end=period_end)
            thread.reports[report_id] = report
            requested_delivery = delivery_state or (Lifecycle.READY if delivery_available else Lifecycle.RETRYABLE)
            if requested_delivery != Lifecycle.READY:
                thread.deliveries[report_id] = requested_delivery
                self._save_thread(thread_key, thread)
                code = "delivery_dlq" if requested_delivery == Lifecycle.DLQ else "responder_unavailable"
                return SurfaceResponse(surface, Lifecycle.UNAVAILABLE, context=context, report=report, delivery=requested_delivery, error=NormalizedError(code, "delivery is not confirmed", requested_delivery == Lifecycle.RETRYABLE), trace_id=trace)
            thread.deliveries[report_id] = Lifecycle.READY
            self._save_thread(thread_key, thread)
            return SurfaceResponse(surface, Lifecycle.READY, context=context, report=report, delivery=Lifecycle.READY, trace_id=trace)
        if command == "surface.menu":
            return SurfaceResponse(surface, Lifecycle.READY, context=context, trace_id=trace, controls=("pause", "stop", "dashboard"), dashboard_link=f"/dashboard/workspaces/{context.workspace_id}/projects/{context.project_id}")
        return self._reject(surface, request_id, "unknown_command", "command is not registered")

    def menu_sections(self) -> tuple[str, ...]:
        return ("today", "orchestrator", "strategy_lab", "projects", "campaigns", "decisions", "content", "publications", "costs", "reports", "analytics", "knowledge", "system_health", "alerts", "settings")

    def alerts(self) -> tuple[str, ...]:
        return ("auth", "publish", "budget", "conversion", "source", "policy", "learning", "backup", "auto_pause")

    def capabilities(self, identity: Identity) -> tuple[CapabilityPermission, ...]:
        return tuple(
            CapabilityPermission(
                capability=action_type,
                allowed_roles=tuple(sorted(role.value for role in policy[1])),
                available=identity.role in policy[1] and identity.server_verified,
                reason=None if identity.role in policy[1] and identity.server_verified else "capability_unavailable",
            )
            for action_type, policy in sorted(self._ACTION_POLICIES.items())
        )

    def page_reports(self, *, identity: Identity, context: WorkspaceContext, cursor: str | None = None, limit: int = 25) -> CursorPage:
        if not self._bounded_scope(identity, context) or not self._authorized(identity, context):
            return CursorPage(items=(), next_cursor=None)
        document = self._store.read(Partition.THREAD, self._thread_key(identity, context))
        if document is None:
            return CursorPage(items=(), next_cursor=None)
        thread = _decode_thread(document)
        rows = sorted(thread.reports.values(), key=lambda item: item.report_id)
        start = 0
        if cursor:
            start = next((index + 1 for index, row in enumerate(rows) if row.report_id == cursor), len(rows))
        bounded = max(1, min(limit, 200))
        page = rows[start : start + bounded]
        return CursorPage(items=tuple({"report_id": row.report_id, "project_id": row.project_id, "state": row.state} for row in page), next_cursor=page[-1].report_id if len(rows) > start + bounded else None)

    def projection(
        self,
        *,
        identity: Identity,
        context: WorkspaceContext,
    ) -> SurfaceProjection:
        """The operator's current view of one project, as a pure read.

        This deliberately does not go through :meth:`_thread`, which creates a
        thread and seeds the active context as a side effect.  Reading a
        screen must never bring state into existence: if it did, opening a
        dashboard would silently author the very context the operator was
        trying to inspect, and a project nobody has worked in would become
        indistinguishable from one they had.

        An unauthorized caller is told so rather than handed an empty view.
        Empty and forbidden lead an operator to opposite conclusions — "there
        is nothing to approve" versus "you cannot see what is waiting" — and
        collapsing them is how a stalled queue goes unnoticed.
        """
        if not self._bounded_scope(identity, context):
            return SurfaceProjection(
                error=NormalizedError("invalid_scope", "identifier is out of bounds"),
            )
        if not self._authorized(identity, context):
            return SurfaceProjection(
                error=NormalizedError("not_authorized", "identity may not read this project"),
            )

        try:
            document = self._store.read(Partition.THREAD, self._thread_key(identity, context))
            active_context = self._active_context(self._scope_key(identity, context))
        except ControlSurfaceStoreUnavailable:
            # Distinct from the two errors above: those are about the
            # caller, this is about the backend. An empty projection here
            # would tell an authorized operator "nothing is waiting" when
            # the honest answer is "the read failed."
            return SurfaceProjection(
                error=NormalizedError("state_store_unavailable", "state store is unavailable", retryable=True),
            )
        thread = _decode_thread(document) if document is not None else _Thread()
        # The pause is workspace-wide, so it is reported even when this
        # project's thread is empty: a paused workspace is the single most
        # important thing on the screen, and an untouched project must not
        # look unaffected by it.
        paused = self.is_paused(context.workspace_id)

        awaiting = tuple(
            sorted(
                (
                    action
                    for action in thread.actions.values()
                    if action.state in (Lifecycle.PROPOSED, Lifecycle.REVISION_REQUESTED)
                ),
                key=lambda action: action.action_id,
            )
        )
        settled = tuple(
            sorted(
                (
                    action
                    for action in thread.actions.values()
                    if action.state not in (Lifecycle.PROPOSED, Lifecycle.REVISION_REQUESTED)
                ),
                key=lambda action: action.action_id,
            )
        )
        return SurfaceProjection(
            authorized=True,
            context=thread.context,
            active_context=active_context,
            awaiting_decision=awaiting,
            settled=settled,
            paused=paused,
            state_is_durable=self.state_is_durable(),
            permissions=self.capabilities(identity),
        )

    def rendered_reports(
        self,
        *,
        identity: Identity,
        context: WorkspaceContext,
        limit: int = 25,
    ) -> "ReportProjection":
        """Reports for one project, rendered both ways, as a pure read.

        Both the concise and the explained form are produced here rather than
        letting the browser re-derive the long version. A report is a claim
        about money and coverage; two renderings assembled by different code
        can disagree, and the one an operator expands to check the short form
        is exactly the one that must not.

        Like :meth:`projection`, this creates no state and refuses rather than
        returning an empty page.
        """
        if not self._bounded_scope(identity, context):
            return ReportProjection(error=NormalizedError("invalid_scope", "identifier is out of bounds"))
        if not self._authorized(identity, context):
            return ReportProjection(
                error=NormalizedError("not_authorized", "identity may not read this project")
            )

        try:
            document = self._store.read(Partition.THREAD, self._thread_key(identity, context))
        except ControlSurfaceStoreUnavailable:
            # An empty report list here would say "nothing was produced";
            # the honest claim is "the read failed."
            return ReportProjection(
                error=NormalizedError("state_store_unavailable", "state store is unavailable", retryable=True)
            )
        if document is None:
            return ReportProjection(authorized=True)
        thread = _decode_thread(document)
        snapshots = sorted(thread.reports.values(), key=lambda item: item.report_id)
        bounded = max(1, min(limit, 200))

        items: list[RenderedReportPair] = []
        # Previous-period comparison only makes sense against the same period
        # length, and `compare_periods` says so itself when it does not.
        by_period: dict[ReportPeriod, ReportSnapshot] = {}
        for snapshot in snapshots[:bounded]:
            previous = by_period.get(snapshot.period)
            items.append(
                RenderedReportPair(
                    report_id=snapshot.report_id,
                    concise=render(snapshot, detail=Detail.CONCISE, previous=previous),
                    explained=render(snapshot, detail=Detail.EXPLAINED, previous=previous),
                )
            )
            by_period[snapshot.period] = snapshot
        return ReportProjection(authorized=True, items=tuple(items))

    def mutate(
        self,
        request: ControlSurfaceMutationRequest,
        *,
        surface: Surface,
        identity: Identity,
        context: WorkspaceContext,
    ) -> SurfaceResponse:
        """Apply a validated server-owned request; payload cannot forge state.

        A decision (`action.confirm`/`action.revise`/`action.reject`) is
        named by the caller through ``payload["action_id"]``, never through a
        confirmation token — the projection deliberately never hands the
        token out (:class:`ProjectedAction` omits it), because seeing a
        queue must not confer the power to clear it. This is where that id
        gets resolved back into the token `dispatch` actually requires,
        by looking it up in the caller's own thread rather than trusting
        anything the browser could have supplied directly.

        An unknown or absent `action_id` resolves no token; `dispatch`'s own
        commands then reject with `confirmation_required` exactly as they
        would for any other request that never had one, so an invalid id
        fails the same honest way a missing token always has.
        """
        if request.workspace_id != context.workspace_id or request.project_id != context.project_id:
            return self._reject(surface, request.trace_id, "context_mismatch", "request context does not match server context")
        confirmation_token: str | None = None
        action_id = request.payload.get("action_id")
        try:
            if isinstance(action_id, str) and action_id:
                _, thread = self._thread(identity, context)
                action = thread.actions.get(action_id)
                if action is not None:
                    confirmation_token = action.confirmation_token
        except ControlSurfaceStoreUnavailable:
            return SurfaceResponse(
                surface,
                Lifecycle.UNAVAILABLE,
                context=context,
                error=NormalizedError("state_store_unavailable", "state store is unavailable", retryable=True),
                trace_id=self._trace(surface, request.idempotency_key),
            )
        revision_note = request.payload.get("revision_note")
        response = self.dispatch(
            surface=surface,
            identity=identity,
            context=context,
            command=request.command,
            request_id=request.idempotency_key,
            action_type=str(request.payload.get("action_type")) if request.payload.get("action_type") else None,
            confirmation_token=confirmation_token,
            revision_note=str(revision_note) if isinstance(revision_note, str) and revision_note else None,
        )
        return replace(response, trace_id=request.trace_id)

    def _thread_scope_error(
        self,
        *,
        identity: Identity,
        kind: ThreadKind,
        workspace_id: str,
        project_id: str | None,
        subproject_id: str | None,
    ) -> NormalizedError | None:
        if not (
            _bounded_identifier(identity.user_id, required=True)
            and _bounded_identifier(workspace_id, required=True)
            and _bounded_identifier(project_id, required=False)
            and _bounded_identifier(subproject_id, required=False)
        ):
            return NormalizedError("invalid_scope", "identifier is out of bounds")
        if not (identity.authenticated and identity.server_verified):
            return NormalizedError("not_authorized", "identity is not server-verified")
        if kind is ThreadKind.PROJECT_THREAD:
            if not project_id or project_id not in identity.project_ids:
                return NormalizedError("not_authorized", "identity may not read this project's thread")
        elif project_id is not None or subproject_id is not None:
            return NormalizedError("invalid_scope", "strategy lab is not project-scoped")
        return None

    def thread_messages_view(
        self,
        *,
        identity: Identity,
        kind: ThreadKind,
        workspace_id: str,
        project_id: str | None = None,
        subproject_id: str | None = None,
    ) -> ThreadProjection:
        """Read one thread's message log, newest last.

        Authorization mirrors the other views: a `PROJECT_THREAD` read is
        refused unless the identity's own project scope covers it; a
        `STRATEGY_LAB` read only requires a server-verified identity, since
        it is not scoped to any project by design.
        """
        error = self._thread_scope_error(
            identity=identity, kind=kind, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id
        )
        if error is not None:
            return ThreadProjection(kind=kind, error=error)
        thread_key = thread_id_for(kind, identity=identity, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id)
        try:
            document = self._store.read(Partition.MESSAGE_LOG, thread_key)
        except ControlSurfaceStoreUnavailable:
            return ThreadProjection(
                kind=kind, error=NormalizedError("state_store_unavailable", "state store is unavailable", retryable=True)
            )
        return ThreadProjection(authorized=True, kind=kind, messages=_decode_messages(document))

    def post_thread_message(
        self,
        *,
        identity: Identity,
        kind: ThreadKind,
        workspace_id: str,
        text: str,
        request_id: str,
        occurred_at: datetime,
        project_id: str | None = None,
        subproject_id: str | None = None,
    ) -> ThreadProjection:
        """Append one user message; idempotent on `request_id`.

        `occurred_at` is supplied by the caller rather than read from a
        clock here, the same discipline every other deterministic Core
        module in this codebase follows -- the router layer owns wall-clock
        time, this module only orders and stores what it is given. Posting
        never creates an `ActionProposal`: there is no code path from this
        method into `dispatch`'s action ledger, in either `ThreadKind`.
        """
        error = self._thread_scope_error(
            identity=identity, kind=kind, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id
        )
        if error is not None:
            return ThreadProjection(kind=kind, error=error)
        if not _bounded_identifier(request_id, required=True):
            return ThreadProjection(kind=kind, error=NormalizedError("invalid_scope", "request id is out of bounds"))
        stripped = text.strip()
        if not stripped or len(stripped) > _MESSAGE_TEXT_MAX:
            return ThreadProjection(kind=kind, error=NormalizedError("invalid_message", "message text is empty or exceeds the bounded length"))

        thread_key = thread_id_for(kind, identity=identity, workspace_id=workspace_id, project_id=project_id, subproject_id=subproject_id)
        try:
            reserved = self._store.reserve(Partition.REQUEST_LEDGER, _key(thread_key, request_id))
            document = self._store.read(Partition.MESSAGE_LOG, thread_key)
        except ControlSurfaceStoreUnavailable:
            return ThreadProjection(
                kind=kind, error=NormalizedError("state_store_unavailable", "state store is unavailable", retryable=True)
            )
        existing = _decode_messages(document)
        if not reserved:
            # A retried request replays the log as it stands; it must not
            # append a second time.
            return ThreadProjection(authorized=True, kind=kind, messages=existing)

        next_sequence = existing[-1].sequence + 1 if existing else 1
        updated = existing + (ThreadMessage(sequence=next_sequence, author="user", text=stripped, occurred_at=occurred_at),)
        if len(updated) > _MESSAGE_LOG_MAX:
            updated = updated[-_MESSAGE_LOG_MAX:]
        try:
            self._store.write(Partition.MESSAGE_LOG, thread_key, _encode_messages(updated))
        except ControlSurfaceStoreUnavailable:
            return ThreadProjection(
                kind=kind, error=NormalizedError("state_store_unavailable", "state store is unavailable", retryable=True)
            )
        return ThreadProjection(authorized=True, kind=kind, messages=updated)
