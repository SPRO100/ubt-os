from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Request

from ubt_os.api.account_edition_identity_contracts import (
    AccountEditionBindingItem,
    AccountEditionBindingRequest,
    AccountEditionBindingResponse,
)
from ubt_os.api.dependencies import require_dashboard_session, require_trusted_origin
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.supabase_auth import AuthenticatedUser

router = APIRouter()
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=200, pattern=r"^[A-Za-z0-9._:-]+$")]


async def _scope(request: Request, user: AuthenticatedUser, workspace_id: UUID, project_id: UUID, *, write: bool) -> str:
    role = await request.app.state.domain_store.require_workspace_role(
        workspace_id=workspace_id, auth_user_id=user.id, trace_id=trace_id_for(request), write=write,
    )
    checker = getattr(request.app.state.domain_store, "require_project_scope", None)
    if checker is None:
        raise ApiProblem(503, "project_scope_unavailable", "Project scope verification is unavailable")
    await checker(workspace_id=workspace_id, project_id=project_id, trace_id=trace_id_for(request))
    return role


def _response(
    *,
    workspace_id: UUID,
    project_id: UUID,
    account_id: UUID,
    item: dict[str, Any] | None,
    reason: str | None = None,
) -> AccountEditionBindingResponse:
    binding = AccountEditionBindingItem.model_validate(item) if item is not None else None
    return AccountEditionBindingResponse(
        status="available" if item else "unavailable" if reason else "empty",
        workspace_id=workspace_id,
        project_id=project_id,
        account_id=account_id,
        item=binding,
        reason=reason,
    )


@router.get("/workspaces/{workspace_id}/projects/{project_id}/accounts/{account_id}/account-edition-binding", response_model=AccountEditionBindingResponse)
async def get_binding(workspace_id: UUID, project_id: UUID, account_id: UUID, request: Request,
                      user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)]) -> AccountEditionBindingResponse:
    await _scope(request, user, workspace_id, project_id, write=False)
    try:
        item = await request.app.state.account_edition_identity_store.get(
            workspace_id=workspace_id, project_id=project_id, account_id=account_id, trace_id=trace_id_for(request),
        )
    except ApiProblem as exc:
        if exc.status_code < 500: raise
        return _response(workspace_id=workspace_id, project_id=project_id, account_id=account_id, item=None, reason=exc.code)
    return _response(workspace_id=workspace_id, project_id=project_id, account_id=account_id, item=item)


@router.post("/workspaces/{workspace_id}/projects/{project_id}/accounts/{account_id}/account-edition-binding", response_model=AccountEditionBindingResponse)
async def bind(workspace_id: UUID, project_id: UUID, account_id: UUID, body: AccountEditionBindingRequest,
               request: Request, key: IdempotencyKey,
               user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
               _origin: Annotated[None, Depends(require_trusted_origin)]) -> AccountEditionBindingResponse:
    role = await _scope(request, user, workspace_id, project_id, write=True)
    if role != "owner": raise ApiProblem(403, "owner_required", "Only the workspace owner may bind an Account Edition")
    binding_id = uuid4()
    async def operation() -> dict:
        return await request.app.state.account_edition_identity_store.bind(
            binding_id=binding_id, workspace_id=workspace_id, project_id=project_id, account_id=account_id,
            account_edition_id=body.account_edition_id, expected_version=body.expected_version, auth_user_id=user.id,
            idempotency_key=key, trace_id=trace_id_for(request),
        )
    result = await execute_audited_idempotent(
        writer=request.app.state.security_audit_writer, idempotency_store=request.app.state.idempotency_store,
        route=f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/accounts/{account_id}/account-edition-binding/bind",
        key=key, payload=body.model_dump(mode="json"), operation=operation, event_type="account_edition.binding",
        actor_id=user.id, trace_id=trace_id_for(request), resource_type="account-edition-binding", resource_id=str(binding_id),
    )
    return _response(workspace_id=workspace_id, project_id=project_id, account_id=account_id, item=result)


@router.delete("/workspaces/{workspace_id}/projects/{project_id}/accounts/{account_id}/account-edition-binding", response_model=AccountEditionBindingResponse)
async def unbind(workspace_id: UUID, project_id: UUID, account_id: UUID, body: AccountEditionBindingRequest,
                 request: Request, key: IdempotencyKey,
                 user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
                 _origin: Annotated[None, Depends(require_trusted_origin)]) -> AccountEditionBindingResponse:
    role = await _scope(request, user, workspace_id, project_id, write=True)
    if role != "owner": raise ApiProblem(403, "owner_required", "Only the workspace owner may unbind an Account Edition")
    async def operation() -> dict:
        result = await request.app.state.account_edition_identity_store.unbind(
            workspace_id=workspace_id, project_id=project_id, account_id=account_id,
            account_edition_id=body.account_edition_id, expected_version=body.expected_version, auth_user_id=user.id,
            idempotency_key=key, trace_id=trace_id_for(request),
        )
        return result or {"state": "unbound"}
    result = await execute_audited_idempotent(
        writer=request.app.state.security_audit_writer, idempotency_store=request.app.state.idempotency_store,
        route=f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/accounts/{account_id}/account-edition-binding/unbind",
        key=key, payload=body.model_dump(mode="json"), operation=operation, event_type="account_edition.unbinding",
        actor_id=user.id, trace_id=trace_id_for(request), resource_type="account-edition-binding", resource_id=str(account_id),
    )
    return _response(
        workspace_id=workspace_id,
        project_id=project_id,
        account_id=account_id,
        item=result if result.get("binding_id") else None,
    )
