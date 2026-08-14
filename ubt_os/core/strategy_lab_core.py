"""Strategy Lab and Project Thread conversation core.

One canonical turn lifecycle for both chat kinds:

``incoming message → identity and context resolution → Strategy Lab or Project
Thread → Project Brain retrieval → orchestrator response → optional action
proposal → policy/autonomy/risk/cost evaluation → approval or bounded
execution → handler result → audit and message``

Two rules shape the whole module. **A Strategy Lab conversation never creates
a permission** — it may compare ideas and turn one into a draft project
proposal, and nothing else. And **an orchestrator response is not an
authorization**: the responder is an untrusted advisor, so the core evaluates
policy, role, risk and cost itself and ignores anything the response claims
about its own approval.

The module is provider-neutral. It performs no I/O, names no vendor, and
reaches no database; retrieval and response generation arrive through ports.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Protocol

from ubt_os.api.money_contracts import Money, compare_costs
from ubt_os.core.control_surfaces_core import MAX_IDENTIFIER_LENGTH, Role


class ThreadKind(StrEnum):
    STRATEGY_LAB = "strategy_lab"
    PROJECT_THREAD = "project_thread"


class TurnState(StrEnum):
    ANSWERED = "answered"
    QUESTION = "question"
    PROPOSED = "proposed"
    EXECUTED = "executed"
    REJECTED = "rejected"
    UNAVAILABLE = "unavailable"


class AutonomyLevel(StrEnum):
    """There is deliberately no unbounded level."""

    MANUAL = "manual"
    BOUNDED = "bounded"


@dataclass(frozen=True, slots=True)
class HandlerSpec:
    action: str
    allowed_roles: frozenset[Role]
    strategy_lab_allowed: bool
    side_effecting: bool
    always_requires_approval: bool


def _spec(
    action: str,
    roles: frozenset[Role],
    *,
    strategy_lab_allowed: bool = False,
    side_effecting: bool = True,
    always_requires_approval: bool = False,
) -> HandlerSpec:
    return HandlerSpec(action, roles, strategy_lab_allowed, side_effecting, always_requires_approval)


_OWNER = frozenset({Role.OWNER})
_OWNER_ADMIN = frozenset({Role.OWNER, Role.ADMIN})
_CONTRIBUTORS = frozenset({Role.OWNER, Role.ADMIN, Role.EDITOR})

#: Closed production handler registry.  Content, publication, spending and
#: external research handlers belong to later phases and must not be added
#: here without their own milestone; an unknown action is rejected.
HANDLERS: dict[str, HandlerSpec] = {
    # a proposal is a record, not a side effect, so the Lab may create one
    "project.propose": _spec("project.propose", _CONTRIBUTORS, strategy_lab_allowed=True, side_effecting=False),
    "policy.propose": _spec("policy.propose", _CONTRIBUTORS, strategy_lab_allowed=True, side_effecting=False),
    "report.preview": _spec("report.preview", _CONTRIBUTORS, strategy_lab_allowed=True, side_effecting=False),
    "project.create": _spec("project.create", _OWNER, always_requires_approval=True),
    "policy.activate": _spec("policy.activate", _OWNER, always_requires_approval=True),
    "project.resume": _spec("project.resume", _OWNER, always_requires_approval=True),
    "project.pause": _spec("project.pause", _OWNER_ADMIN),
    "project_brain.bootstrap": _spec("project_brain.bootstrap", _OWNER_ADMIN),
    "task.create": _spec("task.create", _CONTRIBUTORS),
}

#: Namespaces that must never appear in the registry before their milestone.
DEFERRED_HANDLER_NAMESPACES = ("content.", "publication.", "spend.", "budget.spend", "research.external")


@dataclass(frozen=True, slots=True)
class ConversationContext:
    workspace_id: str
    project_id: str | None = None
    subproject_id: str | None = None
    policy_version: int | None = None

    def bounded(self) -> bool:
        values = (self.workspace_id, self.project_id, self.subproject_id)
        return all(
            value is None or (bool(value) and len(value) <= MAX_IDENTIFIER_LENGTH) for value in values
        ) and bool(self.workspace_id)


@dataclass(frozen=True, slots=True)
class ConversationIdentity:
    user_id: str
    role: Role
    project_ids: frozenset[str]
    server_verified: bool = False


@dataclass(frozen=True, slots=True)
class ProjectPolicy:
    """Immutable versioned policy. Execution is allowed only inside it."""

    version: int
    active: bool
    autonomy: AutonomyLevel
    risk_class: str
    allowed_actions: frozenset[str]
    expensive_action_threshold: Money | None = None


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    """What Project Brain returned for this turn."""

    project_id: str | None
    knowledge_ids: tuple[str, ...] = ()
    confidence: float = 1.0
    data_gaps: tuple[str, ...] = ()
    unavailable: bool = False


@dataclass(frozen=True, slots=True)
class OrchestratorResponse:
    """Advisory output. Its `claims_*` fields are never trusted."""

    text: str
    proposed_action: str | None = None
    estimated_cost: Money | None = None
    risk: str = "standard"
    question: str | None = None
    claims_approved: bool = False
    claims_execute: bool = False


@dataclass(frozen=True, slots=True)
class ConversationMessage:
    sequence: int
    author: str
    text: str
    context: ConversationContext
    thread_kind: ThreadKind


@dataclass(frozen=True, slots=True)
class ActionProposal:
    action: str
    context: ConversationContext
    requires_approval: bool
    risk: str
    estimated_cost: Money | None
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AuditRecord:
    event: str
    actor_id: str
    thread_kind: ThreadKind
    context: ConversationContext
    detail: str


@dataclass(frozen=True, slots=True)
class TurnResult:
    state: TurnState
    context: ConversationContext
    thread_kind: ThreadKind
    messages: tuple[ConversationMessage, ...] = ()
    proposal: ActionProposal | None = None
    executed_action: str | None = None
    question: str | None = None
    uncertainty: tuple[str, ...] = ()
    reason: str | None = None
    audit: tuple[AuditRecord, ...] = ()


class RetrievalPort(Protocol):
    def retrieve(self, *, context: ConversationContext, query: str) -> RetrievalResult: ...


class ResponderPort(Protocol):
    def respond(self, *, context: ConversationContext, query: str, retrieval: RetrievalResult) -> OrchestratorResponse: ...


@dataclass(slots=True)
class _Thread:
    kind: ThreadKind
    context: ConversationContext
    messages: list[ConversationMessage] = field(default_factory=list)


_SAFE_TEXT = re.compile(r"^[^\x00-\x08\x0b\x0c\x0e-\x1f]{1,10000}$")
_LOW_CONFIDENCE = 0.5


def registry_is_closed() -> bool:
    """No deferred namespace may have leaked into the production registry."""
    return not any(
        action.startswith(namespace) or action == namespace
        for action in HANDLERS
        for namespace in DEFERRED_HANDLER_NAMESPACES
    )


class StrategyLabCore:
    """One canonical conversation turn for both chat kinds."""

    def __init__(self) -> None:
        self._threads: dict[str, _Thread] = {}

    # -- helpers ---------------------------------------------------------

    @staticmethod
    def _reject(context: ConversationContext, kind: ThreadKind, reason: str, actor: str = "") -> TurnResult:
        return TurnResult(
            state=TurnState.REJECTED,
            context=context,
            thread_kind=kind,
            reason=reason,
            audit=(AuditRecord("turn.rejected", actor, kind, context, reason),),
        )

    def _thread(self, thread_id: str, kind: ThreadKind, context: ConversationContext) -> _Thread:
        thread = self._threads.get(thread_id)
        if thread is None:
            thread = _Thread(kind=kind, context=context)
            self._threads[thread_id] = thread
        return thread

    def thread_messages(self, thread_id: str) -> tuple[ConversationMessage, ...]:
        thread = self._threads.get(thread_id)
        return tuple(thread.messages) if thread else ()

    @staticmethod
    def _authorized(identity: ConversationIdentity, context: ConversationContext, kind: ThreadKind) -> bool:
        if not identity.server_verified or not identity.user_id:
            return False
        if kind == ThreadKind.PROJECT_THREAD:
            return bool(context.project_id) and context.project_id in identity.project_ids
        # a Strategy Lab conversation is not bound to a project and must not
        # carry one, otherwise it could quietly act inside it
        return context.project_id is None

    def _evaluate(
        self,
        *,
        spec: HandlerSpec,
        identity: ConversationIdentity,
        policy: ProjectPolicy | None,
        kind: ThreadKind,
        response: OrchestratorResponse,
        context_policy_version: int | None,
    ) -> tuple[bool, tuple[str, ...]]:
        """Decide approval independently of anything the responder claimed."""
        reasons: list[str] = []
        requires_approval = spec.always_requires_approval

        if identity.role not in spec.allowed_roles:
            return True, ("role_not_permitted",)

        if kind == ThreadKind.STRATEGY_LAB:
            # A Lab conversation creates no permission. Even a record-only
            # action leaves as a draft for the owner to act on, so the Lab can
            # never reach an executed state.
            return True, ("strategy_lab_draft_only" if not spec.side_effecting else "strategy_lab_cannot_execute",)

        if not spec.side_effecting:
            # a record-only action still needs the role check above, but it
            # never reaches policy, autonomy or cost evaluation
            return requires_approval, tuple(reasons)

        if policy is None or not policy.active:
            return True, ("policy_inactive",)
        if context_policy_version is not None and context_policy_version != policy.version:
            # the thread was reasoning under a different policy version; acting
            # under the newer one would execute a decision nobody reviewed
            return True, ("policy_version_stale",)
        if spec.action not in policy.allowed_actions:
            return True, ("action_outside_policy",)

        if policy.autonomy != AutonomyLevel.BOUNDED:
            requires_approval = True
            reasons.append("autonomy_manual")

        if response.risk == "high" or policy.risk_class == "high":
            requires_approval = True
            reasons.append("high_risk")

        threshold = policy.expensive_action_threshold
        if response.estimated_cost is not None:
            if threshold is None:
                requires_approval = True
                reasons.append("cost_without_threshold")
            else:
                comparison = compare_costs(threshold, response.estimated_cost)
                if not comparison.comparable:
                    # no invented conversion: an uncomparable cost is expensive
                    requires_approval = True
                    reasons.append("cost_not_comparable")
                elif comparison.cost_score is not None and comparison.cost_score > 0:
                    requires_approval = True
                    reasons.append("cost_above_threshold")

        return requires_approval, tuple(reasons)

    # -- canonical turn --------------------------------------------------

    def handle_turn(
        self,
        *,
        thread_id: str,
        kind: ThreadKind,
        identity: ConversationIdentity,
        context: ConversationContext,
        message: str,
        retrieval_port: RetrievalPort,
        responder_port: ResponderPort,
        policy: ProjectPolicy | None = None,
    ) -> TurnResult:
        if not thread_id or len(thread_id) > MAX_IDENTIFIER_LENGTH:
            return self._reject(context, kind, "invalid_thread_id", identity.user_id)
        if not context.bounded():
            return self._reject(context, kind, "invalid_context_identifier", identity.user_id)
        if not _SAFE_TEXT.match(message or ""):
            return self._reject(context, kind, "invalid_message", identity.user_id)
        if not self._authorized(identity, context, kind):
            return self._reject(context, kind, "forbidden", identity.user_id)

        thread = self._thread(thread_id, kind, context)
        if thread.kind != kind or thread.context.workspace_id != context.workspace_id:
            return self._reject(context, kind, "thread_kind_mismatch", identity.user_id)
        if kind == ThreadKind.PROJECT_THREAD and thread.context.project_id != context.project_id:
            # a Project Thread stays bound to the project it was opened for
            return self._reject(context, kind, "thread_project_rebinding", identity.user_id)

        retrieval = retrieval_port.retrieve(context=context, query=message)
        if kind == ThreadKind.PROJECT_THREAD and retrieval.project_id not in (None, context.project_id):
            return self._reject(context, kind, "cross_project_read", identity.user_id)
        if kind == ThreadKind.STRATEGY_LAB and retrieval.project_id is not None:
            return self._reject(context, kind, "strategy_lab_project_read", identity.user_id)
        if retrieval.unavailable:
            return TurnResult(
                state=TurnState.UNAVAILABLE,
                context=context,
                thread_kind=kind,
                reason="knowledge_unavailable",
                audit=(AuditRecord("retrieval.unavailable", identity.user_id, kind, context, "knowledge_unavailable"),),
            )

        response = responder_port.respond(context=context, query=message, retrieval=retrieval)

        user_message = ConversationMessage(len(thread.messages), identity.user_id, message, context, kind)
        thread.messages.append(user_message)
        answer = ConversationMessage(len(thread.messages), "orchestrator", response.text, context, kind)
        thread.messages.append(answer)
        messages = (user_message, answer)

        uncertainty: list[str] = []
        if retrieval.data_gaps:
            uncertainty.append("knowledge_incomplete")
        if retrieval.confidence < _LOW_CONFIDENCE:
            uncertainty.append("low_confidence")

        audit: list[AuditRecord] = [
            AuditRecord("turn.answered", identity.user_id, kind, context, f"knowledge={len(retrieval.knowledge_ids)}")
        ]

        # Missing data means ask, not guess.
        if response.question or (uncertainty and response.proposed_action is None):
            return TurnResult(
                state=TurnState.QUESTION,
                context=context,
                thread_kind=kind,
                messages=messages,
                question=response.question or "Недостаточно данных для решения.",
                uncertainty=tuple(uncertainty),
                audit=tuple(audit),
            )

        if response.proposed_action is None:
            return TurnResult(
                state=TurnState.ANSWERED,
                context=context,
                thread_kind=kind,
                messages=messages,
                uncertainty=tuple(uncertainty),
                audit=tuple(audit),
            )

        spec = HANDLERS.get(response.proposed_action)
        if spec is None:
            return TurnResult(
                state=TurnState.REJECTED,
                context=context,
                thread_kind=kind,
                messages=messages,
                reason="unregistered_action",
                uncertainty=tuple(uncertainty),
                audit=tuple(audit) + (AuditRecord("action.rejected", identity.user_id, kind, context, "unregistered_action"),),
            )
        if kind == ThreadKind.STRATEGY_LAB and not spec.strategy_lab_allowed:
            return TurnResult(
                state=TurnState.REJECTED,
                context=context,
                thread_kind=kind,
                messages=messages,
                reason="strategy_lab_read_only",
                uncertainty=tuple(uncertainty),
                audit=tuple(audit) + (AuditRecord("action.rejected", identity.user_id, kind, context, "strategy_lab_read_only"),),
            )

        requires_approval, reasons = self._evaluate(
            spec=spec,
            identity=identity,
            policy=policy,
            kind=kind,
            response=response,
            context_policy_version=context.policy_version,
        )
        proposal = ActionProposal(
            action=spec.action,
            context=context,
            requires_approval=requires_approval,
            risk=response.risk,
            estimated_cost=response.estimated_cost,
            reasons=reasons,
        )

        if requires_approval:
            audit.append(AuditRecord("action.proposed", identity.user_id, kind, context, ",".join(reasons) or "approval_required"))
            return TurnResult(
                state=TurnState.PROPOSED,
                context=context,
                thread_kind=kind,
                messages=messages,
                proposal=proposal,
                uncertainty=tuple(uncertainty),
                audit=tuple(audit),
            )

        audit.append(AuditRecord("action.executed", identity.user_id, kind, context, spec.action))
        return TurnResult(
            state=TurnState.EXECUTED,
            context=context,
            thread_kind=kind,
            messages=messages,
            proposal=replace(proposal, requires_approval=False),
            executed_action=spec.action,
            uncertainty=tuple(uncertainty),
            audit=tuple(audit),
        )
