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
from typing import Any
from ubt_os.api.control_surface_contracts import CapabilityPermission, ControlSurfaceMutationRequest, CursorPage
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
        self._threads: dict[tuple[str, str, str, str | None], _Thread] = {}
        self._active_contexts: dict[tuple[str, str], WorkspaceContext] = {}
        self._processed_requests: dict[tuple[str, str, str, str | None], set[str]] = {}
        self._reporting = ReportingCore()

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

    def _thread(self, identity: Identity, context: WorkspaceContext) -> _Thread:
        key = (identity.user_id, context.workspace_id, context.project_id, context.subproject_id)
        thread = self._threads.setdefault(key, _Thread())
        if thread.context is None:
            thread.context = context
        self._active_contexts.setdefault((identity.user_id, context.workspace_id), thread.context)
        return thread

    def _authorized(self, identity: Identity, context: WorkspaceContext) -> bool:
        return identity.authenticated and identity.server_verified and context.project_id in identity.project_ids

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
    ) -> SurfaceResponse:
        trace = self._trace(surface, request_id)
        if not request_id or not re.fullmatch(r"[A-Za-z0-9._:-]{1,200}", request_id):
            return self._reject(surface, request_id or "missing", "invalid_request_id", "request id is invalid")
        if any(ord(char) < 32 for char in command) or len(command) > 200:
            return self._reject(surface, request_id, "malicious_command", "command rejected")
        if not self._authorized(identity, context):
            return self._reject(surface, request_id, "forbidden", "authenticated identity is not authorized for project")
        active_key = (identity.user_id, context.workspace_id)
        request_ledger_key = (identity.user_id, context.workspace_id, context.project_id, context.subproject_id)
        request_ledger = self._processed_requests.setdefault(request_ledger_key, set())
        if request_id in request_ledger:
            return SurfaceResponse(surface, Lifecycle.DUPLICATE, context=context, duplicate=True, trace_id=trace)
        request_ledger.add(request_id)
        active_context = self._active_contexts.get(active_key)
        if command == "context.switch":
            current = active_context or context
            current_thread = self._thread(identity, current)
            if switch_confirmation_token != self.context_switch_token(current, context):
                return self._reject(surface, request_id, "context_confirmation_required", "context change requires explicit confirmation")
            switched_context = replace(context, version=current.version + 1)
            thread = self._thread(identity, switched_context)
            thread.context = switched_context
            thread.actions.clear()
            self._active_contexts[active_key] = switched_context
            current_thread.processed.add(request_id)
            return SurfaceResponse(surface, Lifecycle.READY, context=switched_context, trace_id=trace)
        thread = self._thread(identity, context)
        if request_id in thread.processed:
            return SurfaceResponse(surface, Lifecycle.DUPLICATE, context=thread.context, duplicate=True, trace_id=trace)
        thread.processed.add(request_id)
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
            action_id = hashlib.sha256(f"{identity.user_id}:{request_id}".encode()).hexdigest()[:24]
            proposal = ActionProposal(action_id, context, action_type, "owner policy review required", True, confirmation_token=self._token(action_id, context.version), risk=policy[2])
            thread.actions[action_id] = proposal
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
            approved = replace(action, state=Lifecycle.APPROVED)
            thread.actions[action.action_id] = approved
            return SurfaceResponse(surface, Lifecycle.APPROVED, context=context, action=approved, trace_id=trace)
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
                code = "delivery_dlq" if requested_delivery == Lifecycle.DLQ else "responder_unavailable"
                return SurfaceResponse(surface, Lifecycle.UNAVAILABLE, context=context, report=report, delivery=requested_delivery, error=NormalizedError(code, "delivery is not confirmed", requested_delivery == Lifecycle.RETRYABLE), trace_id=trace)
            thread.deliveries[report_id] = Lifecycle.READY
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
        if not self._authorized(identity, context):
            return CursorPage(items=(), next_cursor=None)
        thread = self._threads.get((identity.user_id, context.workspace_id, context.project_id, context.subproject_id))
        if thread is None:
            return CursorPage(items=(), next_cursor=None)
        rows = sorted(thread.reports.values(), key=lambda item: item.report_id)
        start = 0
        if cursor:
            start = next((index + 1 for index, row in enumerate(rows) if row.report_id == cursor), len(rows))
        bounded = max(1, min(limit, 200))
        page = rows[start : start + bounded]
        return CursorPage(items=tuple({"report_id": row.report_id, "project_id": row.project_id, "state": row.state} for row in page), next_cursor=page[-1].report_id if len(rows) > start + bounded else None)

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
        response = self.dispatch(
            surface=surface,
            identity=identity,
            context=context,
            command=request.command,
            request_id=request.idempotency_key,
            action_type=str(request.payload.get("action_type")) if request.payload.get("action_type") else None,
        )
        return replace(response, trace_id=request.trace_id)
