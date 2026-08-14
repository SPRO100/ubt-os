"""Typed server-owned contracts for repository-only control-surface mutations."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ubt_os.api.money_contracts import Money

class ControlSurfaceMutationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    workspace_id: str
    project_id: str
    command: str = Field(min_length=1, max_length=100)
    idempotency_key: str = Field(min_length=8, max_length=200)
    trace_id: str = Field(min_length=1, max_length=200)
    payload: dict[str, Any] = Field(default_factory=dict, max_length=32)

    @field_validator("workspace_id", "project_id", "command", "idempotency_key", "trace_id")
    @classmethod
    def require_text(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("control-surface text fields are required")
        return value.strip()


class CapabilityPermission(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    capability: str
    allowed_roles: tuple[str, ...]
    available: bool
    reason: str | None = None


class ControlSurfaceMutationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    state: str
    trace_id: str
    idempotent: bool
    error_code: str | None = None
    error_message: str | None = None


class CursorPage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    items: tuple[dict[str, Any], ...]
    next_cursor: str | None = None

    @field_validator("items")
    @classmethod
    def bound_items(cls, value: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
        if len(value) > 200:
            raise ValueError("page exceeds bounded limit")
        return value


class ProjectedAction(BaseModel):
    """One proposal as a screen may see it.

    The confirmation token is deliberately absent.  A read is not a grant:
    handing the token out with the listing would let anything that can view a
    queue also approve from it, which is precisely the separation the
    propose/confirm split exists to enforce.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    action_id: str
    action_type: str
    state: str
    risk: str
    approval_required: bool
    revision_note: str | None = None
    supersedes: str | None = None


class ProfitByCurrency(BaseModel):
    """One currency's revenue, cost and profit. Never combined with another."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    currency: str
    revenue: Money
    cost: Money
    profit: Money


class AttributionSummaryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    conversions: int = 0
    unattributed: int = 0
    #: None when there are no conversions to measure coverage against — a
    #: project with nothing to attribute yet is not the same claim as one
    #: where every conversion failed to attribute.
    coverage: float | None = None


class ControlSurfaceProfitCenterResponse(BaseModel):
    """One project's profit by currency and attribution coverage.

    Like the other reads, an unauthorized caller is told so rather than
    handed an empty page. Rounding remainders are absent by design: no
    durable ledger of them exists in the repository core yet.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    authorized: bool
    trace_id: str
    workspace_id: str
    project_id: str
    profit_by_currency: tuple[ProfitByCurrency, ...] = ()
    attribution: AttributionSummaryEntry | None = None
    error_code: str | None = None
    error_message: str | None = None

    @field_validator("profit_by_currency")
    @classmethod
    def bound_currencies(cls, value: tuple[ProfitByCurrency, ...]) -> tuple[ProfitByCurrency, ...]:
        if len(value) > 200:
            raise ValueError("profit center response exceeds bounded currency count")
        return value


class ProjectedArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    artifact_id: str
    stage: str
    moderation: str
    project_id: str


class ControlSurfacePipelineResponse(BaseModel):
    """One project's content lineage.

    Like the other reads, an unauthorized caller is told so rather than
    handed an empty pipeline — an empty lineage and a forbidden one look
    identical unless the contract keeps them apart.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    authorized: bool
    trace_id: str
    workspace_id: str
    project_id: str
    items: tuple[ProjectedArtifact, ...] = ()
    by_stage: dict[str, int] = Field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None

    @field_validator("items")
    @classmethod
    def bound_items(cls, value: tuple[ProjectedArtifact, ...]) -> tuple[ProjectedArtifact, ...]:
        if len(value) > 500:
            raise ValueError("pipeline page exceeds bounded limit")
        return value


class ProjectedMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    sequence: int
    author: str
    text: str
    occurred_at: str


class ControlSurfaceThreadResponse(BaseModel):
    """One thread's message log -- Strategy Lab (no project) or Project
    Thread (bound to one project), never both in the same response.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    authorized: bool
    trace_id: str
    workspace_id: str
    kind: str
    project_id: str | None = None
    messages: tuple[ProjectedMessage, ...] = ()
    error_code: str | None = None
    error_message: str | None = None

    @field_validator("messages")
    @classmethod
    def bound_messages(cls, value: tuple[ProjectedMessage, ...]) -> tuple[ProjectedMessage, ...]:
        if len(value) > 500:
            raise ValueError("thread message log exceeds bounded limit")
        return value


class ControlSurfaceThreadMessageRequest(BaseModel):
    """A user-authored message. The server assigns sequence and author;
    the client supplies neither."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    workspace_id: str
    kind: str
    project_id: str | None = None
    text: str = Field(min_length=1, max_length=4000)
    idempotency_key: str = Field(min_length=8, max_length=200)
    trace_id: str = Field(min_length=1, max_length=200)


class CalendarEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    slot_id: str
    publication_id: str
    account_id: str
    scheduled_at: str
    state: str
    platform: str | None = None
    artifact_id: str | None = None


class ControlSurfaceCalendarResponse(BaseModel):
    """One project's publication calendar.

    Like the other reads, an unauthorized caller is told so rather than
    handed an empty calendar -- an empty schedule and a forbidden one look
    identical unless the contract keeps them apart.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    authorized: bool
    trace_id: str
    workspace_id: str
    project_id: str
    slots: tuple[CalendarEntry, ...] = ()
    error_code: str | None = None
    error_message: str | None = None

    @field_validator("slots")
    @classmethod
    def bound_slots(cls, value: tuple[CalendarEntry, ...]) -> tuple[CalendarEntry, ...]:
        if len(value) > 500:
            raise ValueError("calendar page exceeds bounded limit")
        return value


class ProjectedAccount(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    account_id: str
    project_id: str
    health: str
    safety: str
    publishable: bool
    reasons: tuple[str, ...] = ()


class FleetSummaryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    total: int = 0
    publishable: int = 0
    needs_attention: int = 0
    warming: int = 0


class ControlSurfaceFleetResponse(BaseModel):
    """One project's account fleet.

    Like the projection and the reports read, an unauthorized caller is told
    so rather than handed an empty page — an empty fleet and a forbidden one
    look identical unless the contract keeps them apart.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    authorized: bool
    trace_id: str
    workspace_id: str
    project_id: str
    accounts: tuple[ProjectedAccount, ...] = ()
    summary: FleetSummaryEntry | None = None
    next_cursor: str | None = None
    error_code: str | None = None
    error_message: str | None = None

    @field_validator("accounts")
    @classmethod
    def bound_accounts(cls, value: tuple[ProjectedAccount, ...]) -> tuple[ProjectedAccount, ...]:
        if len(value) > 1000:
            raise ValueError("fleet page exceeds bounded limit")
        return value


class ProjectedReport(BaseModel):
    """One report in both forms.

    Both come from the server so the browser never re-derives the long
    version of a claim about money and coverage.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    report_id: str
    period: str
    framing: str
    headline: str
    lines: tuple[str, ...]
    explained_lines: tuple[str, ...]
    uncertainty: tuple[str, ...] = ()


class ControlSurfaceReportsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    authorized: bool
    trace_id: str
    workspace_id: str
    project_id: str
    items: tuple[ProjectedReport, ...] = ()
    error_code: str | None = None
    error_message: str | None = None

    @field_validator("items")
    @classmethod
    def bound_items(cls, value: tuple[ProjectedReport, ...]) -> tuple[ProjectedReport, ...]:
        if len(value) > 200:
            raise ValueError("report page exceeds bounded limit")
        return value


class ControlSurfaceProjectionResponse(BaseModel):
    """A read-only projection of one project for an operator screen.

    ``authorized`` is carried explicitly rather than being implied by an
    empty list, because "nothing is waiting" and "you may not see what is
    waiting" call for opposite reactions from an operator.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    authorized: bool
    trace_id: str
    workspace_id: str
    project_id: str
    paused: bool = False
    #: False when the projection came from a store that would not survive a
    #: restart. The screen has to be able to say so rather than presenting
    #: volatile state as settled fact.
    state_is_durable: bool = False
    awaiting_decision: tuple[ProjectedAction, ...] = ()
    settled: tuple[ProjectedAction, ...] = ()
    #: What the caller may decide, per action type. A screen uses this to stop
    #: offering a decision that would only be refused; it is not the thing
    #: that refuses it. Every decision is re-checked server-side.
    permissions: tuple[CapabilityPermission, ...] = ()
    error_code: str | None = None
    error_message: str | None = None

    @field_validator("awaiting_decision", "settled")
    @classmethod
    def bound_actions(cls, value: tuple[ProjectedAction, ...]) -> tuple[ProjectedAction, ...]:
        """A projection is a screen, not an export.

        An unbounded listing turns one read into an arbitrarily large
        response; the screen shows a page either way.
        """
        if len(value) > 200:
            raise ValueError("projection exceeds bounded limit")
        return value
