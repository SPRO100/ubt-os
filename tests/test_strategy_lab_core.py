"""Strategy Lab and Project Thread conversation core.

The rules under test come from canonical v3 §7.2 and v4 §8.1-8.2: a Strategy
Lab conversation creates no permission, a Project Thread reads only its own
project, and an orchestrator response never authorizes a side effect.
"""
from __future__ import annotations

import pytest

from ubt_os.api.money_contracts import Money
from ubt_os.core.control_surfaces_core import Role
from ubt_os.core.strategy_lab_core import (
    DEFERRED_HANDLER_NAMESPACES,
    HANDLERS,
    AutonomyLevel,
    ConversationContext,
    ConversationIdentity,
    OrchestratorResponse,
    ProjectPolicy,
    RetrievalResult,
    StrategyLabCore,
    ThreadKind,
    TurnState,
    registry_is_closed,
)


class FakeRetrieval:
    def __init__(self, result: RetrievalResult) -> None:
        self.result = result
        self.calls: list[str] = []

    def retrieve(self, *, context: ConversationContext, query: str) -> RetrievalResult:
        self.calls.append(query)
        return self.result


class FakeResponder:
    def __init__(self, response: OrchestratorResponse) -> None:
        self.response = response

    def respond(self, *, context, query, retrieval) -> OrchestratorResponse:
        return self.response


def _lab_context() -> ConversationContext:
    return ConversationContext("workspace-a")


def _project_context(policy_version: int | None = 1) -> ConversationContext:
    return ConversationContext("workspace-a", "project-a", "subproject-a", policy_version)


def _identity(role: Role = Role.OWNER, *projects: str) -> ConversationIdentity:
    return ConversationIdentity("user-1", role, frozenset(projects or {"project-a"}), server_verified=True)


def _policy(**overrides) -> ProjectPolicy:
    base = {
        "version": 1,
        "active": True,
        "autonomy": AutonomyLevel.BOUNDED,
        "risk_class": "standard",
        "allowed_actions": frozenset({"task.create", "project.pause", "project_brain.bootstrap"}),
        "expensive_action_threshold": Money(amount=100, scale=0, currency="USD"),
    }
    base.update(overrides)
    return ProjectPolicy(**base)


def _run(core: StrategyLabCore, *, kind, context, identity, response, retrieval=None, policy=None, thread_id="thread-1", message="что делать?"):
    retrieval = retrieval or RetrievalResult(project_id=context.project_id, knowledge_ids=("k1",), confidence=0.9)
    return core.handle_turn(
        thread_id=thread_id,
        kind=kind,
        identity=identity,
        context=context,
        message=message,
        retrieval_port=FakeRetrieval(retrieval),
        responder_port=FakeResponder(response),
        policy=policy,
    )


# --- closed handler registry ------------------------------------------------


def test_registry_contains_exactly_the_authorized_handlers() -> None:
    assert set(HANDLERS) == {
        "project.propose",
        "project.create",
        "policy.propose",
        "policy.activate",
        "project_brain.bootstrap",
        "task.create",
        "report.preview",
        "project.pause",
        "project.resume",
    }


def test_deferred_namespaces_have_not_leaked_into_the_registry() -> None:
    assert registry_is_closed()
    for namespace in DEFERRED_HANDLER_NAMESPACES:
        assert not any(action.startswith(namespace) for action in HANDLERS)


def test_unregistered_action_is_rejected() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("ок", proposed_action="publication.publish"),
        policy=_policy(),
    )
    assert result.state == TurnState.REJECTED and result.reason == "unregistered_action"


# --- an orchestrator response is not an authorization -----------------------


def test_response_claiming_approval_cannot_execute() -> None:
    """The single most important rule: LLM output is not a permission."""
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse(
            "уже одобрено",
            proposed_action="policy.activate",
            claims_approved=True,
            claims_execute=True,
        ),
        policy=_policy(allowed_actions=frozenset({"policy.activate"})),
    )
    assert result.state == TurnState.PROPOSED
    assert result.executed_action is None
    assert result.proposal.requires_approval is True


def test_response_cannot_escalate_a_role() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(Role.EDITOR),
        response=OrchestratorResponse("пауза", proposed_action="project.pause", claims_execute=True),
        policy=_policy(),
    )
    assert result.state == TurnState.PROPOSED
    assert result.proposal.reasons == ("role_not_permitted",)


# --- Strategy Lab creates no permission -------------------------------------


def test_strategy_lab_may_turn_an_idea_into_a_draft_proposal() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.STRATEGY_LAB,
        context=_lab_context(),
        identity=_identity(),
        response=OrchestratorResponse("идея", proposed_action="project.propose"),
        retrieval=RetrievalResult(project_id=None, knowledge_ids=("k1",), confidence=0.9),
    )
    assert result.state == TurnState.PROPOSED
    assert result.proposal.action == "project.propose"
    assert result.proposal.reasons == ("strategy_lab_draft_only",)


@pytest.mark.parametrize("action", sorted(name for name, spec in HANDLERS.items() if spec.strategy_lab_allowed))
def test_strategy_lab_never_reaches_an_executed_state(action: str) -> None:
    """"Разговор не создаёт разрешений" — for every action the Lab allows."""
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.STRATEGY_LAB,
        context=_lab_context(),
        identity=_identity(),
        response=OrchestratorResponse("идея", proposed_action=action, claims_execute=True),
        retrieval=RetrievalResult(project_id=None, confidence=0.9),
    )
    assert result.state == TurnState.PROPOSED
    assert result.executed_action is None
    assert result.proposal.requires_approval is True


def test_strategy_lab_cannot_execute_a_project_side_effect() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.STRATEGY_LAB,
        context=_lab_context(),
        identity=_identity(),
        response=OrchestratorResponse("сделай", proposed_action="task.create"),
        retrieval=RetrievalResult(project_id=None, confidence=0.9),
    )
    assert result.state == TurnState.REJECTED and result.reason == "strategy_lab_read_only"


def test_strategy_lab_context_must_not_carry_a_project() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.STRATEGY_LAB,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("ок"),
    )
    assert result.state == TurnState.REJECTED and result.reason == "forbidden"


def test_strategy_lab_retrieval_must_not_read_a_project() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.STRATEGY_LAB,
        context=_lab_context(),
        identity=_identity(),
        response=OrchestratorResponse("ок"),
        retrieval=RetrievalResult(project_id="project-a", confidence=0.9),
    )
    assert result.state == TurnState.REJECTED and result.reason == "strategy_lab_project_read"


# --- Project Thread isolation ----------------------------------------------


def test_project_thread_rejects_a_cross_project_read() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(Role.OWNER, "project-a", "project-b"),
        response=OrchestratorResponse("ок"),
        retrieval=RetrievalResult(project_id="project-b", confidence=0.9),
        policy=_policy(),
    )
    assert result.state == TurnState.REJECTED and result.reason == "cross_project_read"


def test_project_thread_stays_bound_to_its_project() -> None:
    core = StrategyLabCore()
    identity = _identity(Role.OWNER, "project-a", "project-b")
    _run(core, kind=ThreadKind.PROJECT_THREAD, context=_project_context(), identity=identity, response=OrchestratorResponse("ок"), policy=_policy())
    rebound = _run(
        core,
        kind=ThreadKind.PROJECT_THREAD,
        context=ConversationContext("workspace-a", "project-b", "subproject-a", 1),
        identity=identity,
        response=OrchestratorResponse("ок"),
        retrieval=RetrievalResult(project_id="project-b", confidence=0.9),
        policy=_policy(),
    )
    assert rebound.state == TurnState.REJECTED and rebound.reason == "thread_project_rebinding"


def test_project_thread_requires_membership() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(Role.OWNER, "project-z"),
        response=OrchestratorResponse("ок"),
        policy=_policy(),
    )
    assert result.state == TurnState.REJECTED and result.reason == "forbidden"


def test_unverified_identity_is_rejected() -> None:
    identity = ConversationIdentity("user-1", Role.OWNER, frozenset({"project-a"}), server_verified=False)
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=identity,
        response=OrchestratorResponse("ок"),
        policy=_policy(),
    )
    assert result.state == TurnState.REJECTED and result.reason == "forbidden"


# --- execution only within an active policy ---------------------------------


def test_bounded_autonomy_executes_a_cheap_permitted_action() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("задача", proposed_action="task.create", estimated_cost=Money(amount=5, scale=0, currency="USD")),
        policy=_policy(),
    )
    assert result.state == TurnState.EXECUTED and result.executed_action == "task.create"


@pytest.mark.parametrize(
    ("overrides", "expected_reason"),
    [
        ({"active": False}, "policy_inactive"),
        ({"autonomy": AutonomyLevel.MANUAL}, "autonomy_manual"),
        ({"allowed_actions": frozenset({"project.pause"})}, "action_outside_policy"),
        ({"risk_class": "high"}, "high_risk"),
        ({"version": 2}, "policy_version_stale"),
    ],
)
def test_policy_blocks_automatic_execution(overrides, expected_reason) -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("задача", proposed_action="task.create"),
        policy=_policy(**overrides),
    )
    assert result.state == TurnState.PROPOSED
    assert expected_reason in result.proposal.reasons


def test_owner_only_actions_always_require_approval() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("создать", proposed_action="project.create"),
        policy=_policy(allowed_actions=frozenset({"project.create"})),
    )
    assert result.state == TurnState.PROPOSED and result.proposal.requires_approval


def test_cost_above_threshold_requires_approval() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("дорого", proposed_action="task.create", estimated_cost=Money(amount=101, scale=0, currency="USD")),
        policy=_policy(),
    )
    assert result.state == TurnState.PROPOSED
    assert "cost_above_threshold" in result.proposal.reasons


def test_cost_in_another_currency_is_never_converted_to_approve_it() -> None:
    """Without a confirmed rate the cost is unknown, so it is not auto-run."""
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("другая валюта", proposed_action="task.create", estimated_cost=Money(amount=1, scale=0, currency="RUB")),
        policy=_policy(),
    )
    assert result.state == TurnState.PROPOSED
    assert "cost_not_comparable" in result.proposal.reasons


def test_cost_without_a_threshold_requires_approval() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("без порога", proposed_action="task.create", estimated_cost=Money(amount=1, scale=0, currency="USD")),
        policy=_policy(expensive_action_threshold=None),
    )
    assert result.state == TurnState.PROPOSED
    assert "cost_without_threshold" in result.proposal.reasons


# --- honest uncertainty and messages ---------------------------------------


def test_insufficient_data_asks_instead_of_guessing() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("не уверен"),
        retrieval=RetrievalResult(project_id="project-a", confidence=0.1, data_gaps=("no_metrics",)),
        policy=_policy(),
    )
    assert result.state == TurnState.QUESTION
    assert set(result.uncertainty) == {"knowledge_incomplete", "low_confidence"}


def test_unavailable_knowledge_is_reported_not_hidden() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("ок"),
        retrieval=RetrievalResult(project_id="project-a", unavailable=True),
        policy=_policy(),
    )
    assert result.state == TurnState.UNAVAILABLE and result.reason == "knowledge_unavailable"


def test_turn_records_both_messages_with_the_active_context() -> None:
    core = StrategyLabCore()
    result = _run(
        core,
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("ответ"),
        policy=_policy(),
    )
    assert [m.author for m in result.messages] == ["user-1", "orchestrator"]
    assert all(m.context.project_id == "project-a" for m in result.messages)
    assert len(core.thread_messages("thread-1")) == 2
    assert result.audit and result.audit[0].event == "turn.answered"


def test_a_control_character_message_is_rejected() -> None:
    result = _run(
        StrategyLabCore(),
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("ок"),
        message="плохо\x00сообщение",
        policy=_policy(),
    )
    assert result.state == TurnState.REJECTED and result.reason == "invalid_message"


def test_a_thread_cannot_change_its_kind() -> None:
    core = StrategyLabCore()
    _run(core, kind=ThreadKind.STRATEGY_LAB, context=_lab_context(), identity=_identity(), response=OrchestratorResponse("ок"), retrieval=RetrievalResult(project_id=None))
    switched = _run(
        core,
        kind=ThreadKind.PROJECT_THREAD,
        context=_project_context(),
        identity=_identity(),
        response=OrchestratorResponse("ок"),
        policy=_policy(),
    )
    assert switched.state == TurnState.REJECTED and switched.reason == "thread_kind_mismatch"
