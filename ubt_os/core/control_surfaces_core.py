"""Canonical browser and deterministic Telegram control-surface lifecycle.

This module is deliberately transport-neutral.  It owns validation,
authorization, idempotency, context fencing and honest delivery states; a
transport adapter only supplies a subject and renders the returned state.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace
from enum import StrEnum
from ubt_os.api.control_surface_contracts import ControlSurfaceMutationRequest
from ubt_os.core.reporting_core import ReportPeriod, ReportRecord, ReportSnapshot, ReportingCore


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


@dataclass(slots=True)
class _Thread:
    context: WorkspaceContext | None = None
    actions: dict[str, ActionProposal] = field(default_factory=dict)
    reports: dict[str, ReportSnapshot] = field(default_factory=dict)
    processed: set[str] = field(default_factory=set)
    deliveries: dict[str, Lifecycle] = field(default_factory=dict)


class ControlSurfaceEngine:
    """One canonical state machine shared by browser and fake Telegram."""

    def __init__(self) -> None:
        self._threads: dict[tuple[str, str], _Thread] = {}
        self._reporting = ReportingCore()

    @staticmethod
    def _trace(surface: Surface, request_id: str) -> str:
        return hashlib.sha256(f"{surface}:{request_id}".encode()).hexdigest()[:24]

    @staticmethod
    def _token(action_id: str, context_version: int) -> str:
        return hashlib.sha256(f"{action_id}:{context_version}".encode()).hexdigest()[:20]

    @staticmethod
    def _reject(surface: Surface, request_id: str, code: str, message: str, *, retryable: bool = False) -> SurfaceResponse:
        return SurfaceResponse(surface, Lifecycle.REJECTED, error=NormalizedError(code, message, retryable), trace_id=ControlSurfaceEngine._trace(surface, request_id))

    def _thread(self, identity: Identity, context: WorkspaceContext) -> _Thread:
        key = (identity.user_id, context.workspace_id)
        thread = self._threads.setdefault(key, _Thread())
        if thread.context is None:
            thread.context = context
        return thread

    def _authorized(self, identity: Identity, context: WorkspaceContext) -> bool:
        return identity.authenticated and context.project_id in identity.project_ids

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
    ) -> SurfaceResponse:
        trace = self._trace(surface, request_id)
        if not request_id or not re.fullmatch(r"[A-Za-z0-9._:-]{1,200}", request_id):
            return self._reject(surface, request_id or "missing", "invalid_request_id", "request id is invalid")
        if any(ord(char) < 32 for char in command) or len(command) > 200:
            return self._reject(surface, request_id, "malicious_command", "command rejected")
        if not self._authorized(identity, context):
            return self._reject(surface, request_id, "forbidden", "authenticated identity is not authorized for project")
        thread = self._thread(identity, context)
        if request_id in thread.processed:
            return SurfaceResponse(surface, Lifecycle.DUPLICATE, context=thread.context, duplicate=True, trace_id=trace)
        thread.processed.add(request_id)
        if command == "context.switch":
            version = (thread.context.version + 1) if thread.context else 1
            thread.context = WorkspaceContext(context.workspace_id, context.project_id, context.subproject_id, version)
            thread.actions.clear()  # atomic context change invalidates confirmations
            return SurfaceResponse(surface, Lifecycle.READY, context=thread.context, trace_id=trace)
        if thread.context and (context.project_id != thread.context.project_id or context.version != thread.context.version) and command in {"action.confirm", "action.execute"}:
            return self._reject(surface, request_id, "stale_context", "confirmation context is stale")
        if command == "action.propose":
            if not action_type or not re.fullmatch(r"[a-z][a-z0-9_.-]{2,80}", action_type):
                return self._reject(surface, request_id, "invalid_action_type", "typed action type is invalid")
            action_id = hashlib.sha256(f"{identity.user_id}:{request_id}".encode()).hexdigest()[:24]
            proposal = ActionProposal(action_id, context, action_type, "owner policy review required", True, confirmation_token=self._token(action_id, context.version))
            thread.actions[action_id] = proposal
            return SurfaceResponse(surface, Lifecycle.PROPOSED, context=context, action=proposal, trace_id=trace)
        if command == "action.confirm":
            if not confirmation_token:
                return self._reject(surface, request_id, "confirmation_required", "explicit confirmation token is required")
            action = next((item for item in thread.actions.values() if item.confirmation_token == confirmation_token), None)
            if action is None or action.context.version != context.version:
                return self._reject(surface, request_id, "stale_confirmation", "confirmation token is stale or invalid")
            if identity.role not in {Role.OWNER, Role.ADMIN}:
                return self._reject(surface, request_id, "approval_forbidden", "only owner or admin may approve")
            approved = replace(action, state=Lifecycle.APPROVED)
            thread.actions[action.action_id] = approved
            return SurfaceResponse(surface, Lifecycle.APPROVED, context=context, action=approved, trace_id=trace)
        if command == "report.request":
            period = report_period or ReportPeriod.ON_DEMAND
            report_id = hashlib.sha256(f"{identity.user_id}:{context.project_id}:{period}".encode()).hexdigest()[:24]
            if report_id in thread.reports:
                return SurfaceResponse(surface, Lifecycle.DUPLICATE, context=context, report=thread.reports[report_id], duplicate=True, trace_id=trace)
            report = self._reporting.build(report_id=report_id, project_id=context.project_id, period=period, records=records)
            thread.reports[report_id] = report
            if not delivery_available:
                thread.deliveries[report_id] = Lifecycle.RETRYABLE
                return SurfaceResponse(surface, Lifecycle.UNAVAILABLE, context=context, report=report, delivery=Lifecycle.RETRYABLE, error=NormalizedError("responder_unavailable", "delivery responder unavailable", True), trace_id=trace)
            thread.deliveries[report_id] = Lifecycle.READY
            return SurfaceResponse(surface, Lifecycle.READY, context=context, report=report, delivery=Lifecycle.READY, trace_id=trace)
        if command == "surface.menu":
            return SurfaceResponse(surface, Lifecycle.READY, context=context, trace_id=trace)
        return self._reject(surface, request_id, "unknown_command", "command is not registered")

    def menu_sections(self) -> tuple[str, ...]:
        return ("today", "projects", "decisions", "content", "publications", "reports", "analytics", "alerts", "settings")

    def alerts(self) -> tuple[str, ...]:
        return ("auth", "publish", "budget", "conversion", "source", "policy", "learning", "backup")

    def mutate(
        self,
        request: ControlSurfaceMutationRequest,
        *,
        surface: Surface,
        identity: Identity,
        context: WorkspaceContext,
    ) -> SurfaceResponse:
        """Apply a validated server-owned request; payload cannot forge state."""
        if request.workspace_id != context.workspace_id or request.project_id != context.project_id:
            return self._reject(surface, request.trace_id, "context_mismatch", "request context does not match server context")
        return self.dispatch(
            surface=surface,
            identity=identity,
            context=context,
            command=request.command,
            request_id=request.idempotency_key,
            action_type=str(request.payload.get("action_type")) if request.payload.get("action_type") else None,
        )
