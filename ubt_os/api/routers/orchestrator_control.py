"""Authenticated Phase 3 policy/action control-plane routes."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Header, Query, Request

from ubt_os.api.dependencies import (
    require_dashboard_session,
    require_orchestrator_v3_enabled,
    require_trusted_origin,
)
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.api.orchestrator_contracts import (
    ActionProposalCreateRequest,
    ActionResponse,
    ApprovalDecisionRequest,
    ConversationTurnRequest,
    ConversationTurnResponse,
    MessageCreateRequest,
    PauseRequest,
    PauseStateResponse,
    ThreadCreateRequest,
    ThreadDetailResponse,
    ThreadKind,
    ThreadResponse,
    ProjectActionDecisionRequest,
    ProjectActionDecisionResponse,
)
from ubt_os.services.orchestrator_authorization import (
    require_action_decision_role,
)
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.supabase_auth import AuthenticatedUser

_CONTROL_NAMESPACE = UUID("3d220d2d-48ba-4e5f-8df8-17a2a14284a1")
IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=200,
        pattern=r"^[A-Za-z0-9._:-]+$",
    ),
]
Mutation = Callable[[], Awaitable[dict[str, Any]]]

read_router = APIRouter(
    dependencies=[Depends(require_orchestrator_v3_enabled)],
)
mutation_router = APIRouter(
    dependencies=[
        Depends(require_orchestrator_v3_enabled),
        Depends(require_trusted_origin),
    ],
)


def _resource_id(kind: str, parent: UUID, actor: str, key: str) -> UUID:
    return uuid5(_CONTROL_NAMESPACE, f"{kind}\0{parent}\0{actor}\0{key}")


def _project_decision_id(action_id: UUID, actor: str, key: str) -> UUID:
    return uuid5(_CONTROL_NAMESPACE, f"{action_id}\0{actor}\0{key}")


async def _role(
    request: Request,
    user: AuthenticatedUser,
    workspace_id: UUID,
    *,
    write: bool = True,
) -> str:
    return await request.app.state.domain_store.require_workspace_role(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
        write=write,
    )


async def _mutate(
    *,
    request: Request,
    user: AuthenticatedUser,
    workspace_id: UUID,
    key: str,
    operation_name: str,
    payload: dict[str, Any],
    resource_type: str,
    resource_id: UUID,
    operation: Mutation,
) -> dict[str, Any]:
    return await execute_audited_idempotent(
        writer=request.app.state.security_audit_writer,
        idempotency_store=request.app.state.idempotency_store,
        route=(
            f"/api/v1/orchestrator-control/{operation_name}"
            f"/workspaces/{workspace_id}/users/{user.id}"
            f"/resources/{resource_id}"
        ),
        key=key,
        payload=payload,
        operation=operation,
        event_type=f"orchestrator.{operation_name}",
        actor_id=user.id,
        trace_id=trace_id_for(request),
        resource_type=resource_type,
        resource_id=str(resource_id),
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/orchestrator/threads",
    response_model=ThreadResponse,
)
async def create_thread(
    workspace_id: UUID,
    body: ThreadCreateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ThreadResponse:
    await _role(request, user, workspace_id)
    if body.kind == "project" and body.project_id is None:
        raise ApiProblem(422, "project_thread_requires_project", "Project is required")
    if body.kind == "strategy_lab" and body.project_id is not None:
        raise ApiProblem(422, "strategy_lab_is_unscoped", "Strategy Lab cannot execute a project")
    thread_id = _resource_id("thread", workspace_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.orchestrator_control_store.create_thread(
            thread_id=thread_id,
            workspace_id=workspace_id,
            project_id=body.project_id,
            kind=body.kind.value,
            title=body.title,
            auth_user_id=user.id,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="thread-create",
        payload=body.model_dump(mode="json"),
        resource_type="conversation-thread",
        resource_id=thread_id,
        operation=execute,
    )
    return ThreadResponse.model_validate(result)


@read_router.get(
    "/workspaces/{workspace_id}/orchestrator/threads",
    response_model=list[ThreadResponse],
)
async def list_threads(
    workspace_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    kind: ThreadKind | None = None,
    project_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[ThreadResponse]:
    await _role(request, user, workspace_id, write=False)
    rows = await request.app.state.orchestrator_control_store.list_threads(
        workspace_id=workspace_id,
        kind=kind.value if kind else None,
        project_id=project_id,
        limit=limit,
        trace_id=trace_id_for(request),
    )
    return [ThreadResponse.model_validate(row) for row in rows]


@read_router.get(
    "/workspaces/{workspace_id}/orchestrator/threads/{thread_id}",
    response_model=ThreadDetailResponse,
)
async def get_thread(
    workspace_id: UUID,
    thread_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ThreadDetailResponse:
    await _role(request, user, workspace_id, write=False)
    store = request.app.state.orchestrator_control_store
    thread = await store.get_thread(
        thread_id=thread_id,
        workspace_id=workspace_id,
        trace_id=trace_id_for(request),
    )
    messages = await store.list_messages(
        thread_id=thread_id,
        workspace_id=workspace_id,
        limit=500,
        trace_id=trace_id_for(request),
    )
    actions = await store.list_actions(
        thread_id=thread_id,
        workspace_id=workspace_id,
        limit=100,
        trace_id=trace_id_for(request),
    )
    return ThreadDetailResponse.model_validate(
        {"thread": thread, "messages": messages, "actions": actions}
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/orchestrator/threads/{thread_id}/messages",
)
async def append_message(
    workspace_id: UUID,
    thread_id: UUID,
    body: MessageCreateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> dict[str, Any]:
    await _role(request, user, workspace_id)
    message_id = _resource_id("message", thread_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.orchestrator_control_store.append_message(
            message_id=message_id,
            thread_id=thread_id,
            workspace_id=workspace_id,
            role=body.role,
            content=body.content,
            auth_user_id=user.id,
            trace_id=trace_id_for(request),
        )

    return await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="message-append",
        payload=body.model_dump(mode="json"),
        resource_type="conversation-message",
        resource_id=message_id,
        operation=execute,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/orchestrator/threads/{thread_id}/turns",
    response_model=ConversationTurnResponse,
)
async def process_turn(
    workspace_id: UUID,
    thread_id: UUID,
    body: ConversationTurnRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ConversationTurnResponse:
    await _role(request, user, workspace_id)
    user_message_id = _resource_id("turn-user", thread_id, user.id, key)
    assistant_message_id = _resource_id(
        "turn-assistant",
        thread_id,
        user.id,
        key,
    )
    action_id = _resource_id("turn-action", thread_id, user.id, key)
    job_id = _resource_id("turn-action-job", action_id, user.id, key)

    async def execute() -> dict[str, Any]:
        result = await request.app.state.orchestrator_conversation_service.handle_turn(
            workspace_id=workspace_id,
            thread_id=thread_id,
            user_message_id=user_message_id,
            assistant_message_id=assistant_message_id,
            action_id=action_id,
            job_id=job_id,
            body=body,
            auth_user_id=user.id,
            trace_id=trace_id_for(request),
        )
        return result.model_dump(mode="json")

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="conversation-turn",
        payload={"thread_id": str(thread_id), **body.model_dump(mode="json")},
        resource_type="conversation-turn",
        resource_id=user_message_id,
        operation=execute,
    )
    return ConversationTurnResponse.model_validate(result)


@mutation_router.post(
    "/workspaces/{workspace_id}/orchestrator/actions",
    response_model=ActionResponse,
)
async def propose_action(
    workspace_id: UUID,
    body: ActionProposalCreateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ActionResponse:
    await _role(request, user, workspace_id)
    action_id = _resource_id(
        "action",
        body.project_id or workspace_id,
        user.id,
        key,
    )
    job_id = _resource_id("action-job", action_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.orchestrator_control_store.propose_action(
            action_id=action_id,
            job_id=job_id,
            workspace_id=workspace_id,
            project_id=body.project_id,
            thread_id=body.thread_id,
            action_domain=body.action_domain,
            action_type=body.action_type,
            intent=body.intent,
            rationale=body.rationale,
            expected_effect=body.expected_effect,
            payload=body.payload,
            estimated_cost_minor=body.estimated_cost_minor,
            estimated_cost_scale=body.estimated_cost_scale,
            currency=body.currency,
            risk_score=body.risk_score,
            evidence=body.evidence,
            rollback_plan=body.rollback_plan,
            auth_user_id=user.id,
            idempotency_key=str(action_id),
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="action-propose",
        payload=body.model_dump(mode="json"),
        resource_type="action-proposal",
        resource_id=action_id,
        operation=execute,
    )
    return ActionResponse.model_validate(result)


async def _decide(
    *,
    workspace_id: UUID,
    action_id: UUID,
    decision: Literal["approved", "rejected"],
    body: ApprovalDecisionRequest,
    request: Request,
    key: str,
    user: AuthenticatedUser,
) -> ActionResponse:
    role = await _role(request, user, workspace_id)
    action = await request.app.state.orchestrator_control_store.get_action(
        action_id=action_id,
        workspace_id=workspace_id,
        trace_id=trace_id_for(request),
    )
    require_action_decision_role(role, action)
    approval_id = _resource_id("approval", action_id, user.id, key)
    job_id = _resource_id("approval-job", action_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.orchestrator_control_store.decide_action(
            action_id=action_id,
            job_id=job_id,
            approval_id=approval_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            decision=decision,
            reason=body.reason,
            expected_status=body.expected_status,
            idempotency_key=str(approval_id),
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name=f"action-{decision}",
        payload={"action_id": str(action_id), **body.model_dump(mode="json")},
        resource_type="action-proposal",
        resource_id=action_id,
        operation=execute,
    )
    return ActionResponse.model_validate(result)


@mutation_router.post(
    "/workspaces/{workspace_id}/orchestrator/actions/{action_id}/approve",
    response_model=ActionResponse,
)
async def approve_action(
    workspace_id: UUID,
    action_id: UUID,
    body: ApprovalDecisionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ActionResponse:
    return await _decide(
        workspace_id=workspace_id,
        action_id=action_id,
        decision="approved",
        body=body,
        request=request,
        key=key,
        user=user,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/orchestrator/actions/{action_id}/reject",
    response_model=ActionResponse,
)
async def reject_action(
    workspace_id: UUID,
    action_id: UUID,
    body: ApprovalDecisionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ActionResponse:
    return await _decide(
        workspace_id=workspace_id,
        action_id=action_id,
        decision="rejected",
        body=body,
        request=request,
        key=key,
        user=user,
    )


async def _decide_project_action(
    *,
    workspace_id: UUID,
    project_id: UUID,
    action_id: UUID,
    decision: Literal["approved", "revised", "rejected"],
    body: ProjectActionDecisionRequest,
    request: Request,
    key: str,
    user: AuthenticatedUser,
) -> ProjectActionDecisionResponse:
    role = await _role(request, user, workspace_id)
    decision_id = _project_decision_id(action_id, user.id, key)

    async def execute() -> dict[str, Any]:
        # Keep the optimistic pre-check inside the idempotent operation. A
        # retry with the same key must be served by Redis before this block is
        # entered, even though the first decision changed the proposal's
        # status away from needs_approval.
        action = await request.app.state.orchestrator_control_store.get_action(
            action_id=action_id,
            workspace_id=workspace_id,
            project_id=project_id,
            trace_id=trace_id_for(request),
        )
        require_action_decision_role(role, action)
        if action.get("status") != body.expected_status:
            raise ApiProblem(
                409,
                "action_status_changed",
                "Action status changed before the decision was recorded",
            )
        return await request.app.state.orchestrator_control_store.decide_project_scoped_action(
            decision_id=decision_id,
            workspace_id=workspace_id,
            project_id=project_id,
            action_id=action_id,
            auth_user_id=user.id,
            decision=decision,
            reason=body.reason,
            expected_status=body.expected_status,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name=f"project-action-{decision}",
        payload={
            "project_id": str(project_id),
            "action_id": str(action_id),
            "decision": decision,
            **body.model_dump(mode="json"),
        },
        resource_type="project-action-decision",
        resource_id=action_id,
        operation=execute,
    )
    return ProjectActionDecisionResponse.model_validate(result)


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/actions/{action_id}/approve",
    response_model=ProjectActionDecisionResponse,
)
async def approve_project_action(
    workspace_id: UUID,
    project_id: UUID,
    action_id: UUID,
    body: ProjectActionDecisionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ProjectActionDecisionResponse:
    return await _decide_project_action(
        workspace_id=workspace_id,
        project_id=project_id,
        action_id=action_id,
        decision="approved",
        body=body,
        request=request,
        key=key,
        user=user,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/actions/{action_id}/revise",
    response_model=ProjectActionDecisionResponse,
)
async def revise_project_action(
    workspace_id: UUID,
    project_id: UUID,
    action_id: UUID,
    body: ProjectActionDecisionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ProjectActionDecisionResponse:
    return await _decide_project_action(
        workspace_id=workspace_id,
        project_id=project_id,
        action_id=action_id,
        decision="revised",
        body=body,
        request=request,
        key=key,
        user=user,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/actions/{action_id}/reject",
    response_model=ProjectActionDecisionResponse,
)
async def reject_project_action(
    workspace_id: UUID,
    project_id: UUID,
    action_id: UUID,
    body: ProjectActionDecisionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ProjectActionDecisionResponse:
    return await _decide_project_action(
        workspace_id=workspace_id,
        project_id=project_id,
        action_id=action_id,
        decision="rejected",
        body=body,
        request=request,
        key=key,
        user=user,
    )


@read_router.get(
    "/workspaces/{workspace_id}/orchestrator/pause",
    response_model=PauseStateResponse,
)
async def get_pause_state(
    workspace_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> PauseStateResponse:
    await _role(request, user, workspace_id, write=False)
    row = await request.app.state.orchestrator_control_store.get_pause(
        workspace_id=workspace_id,
        trace_id=trace_id_for(request),
    )
    return PauseStateResponse.model_validate(row)


@mutation_router.post(
    "/workspaces/{workspace_id}/orchestrator/pause",
    response_model=PauseStateResponse,
)
async def set_pause_state(
    workspace_id: UUID,
    body: PauseRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> PauseStateResponse:
    role = await _role(request, user, workspace_id)
    if not body.paused and role != "owner":
        raise ApiProblem(
            403,
            "orchestrator_resume_denied",
            "Only owner can resume execution",
        )
    state_id = _resource_id("pause-state", workspace_id, user.id, key)

    async def execute() -> dict[str, Any]:
        return await request.app.state.orchestrator_control_store.set_pause(
            workspace_id=workspace_id,
            auth_user_id=user.id,
            paused=body.paused,
            reason=body.reason,
            trace_id=trace_id_for(request),
        )

    result = await _mutate(
        request=request,
        user=user,
        workspace_id=workspace_id,
        key=key,
        operation_name="emergency-pause" if body.paused else "emergency-resume",
        payload=body.model_dump(mode="json"),
        resource_type="orchestrator-control-state",
        resource_id=state_id,
        operation=execute,
    )
    return PauseStateResponse.model_validate(result)
