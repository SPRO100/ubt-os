"""Authenticated, typed API boundary for the repository control-surface core."""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from ubt_os.api.control_surface_contracts import ControlSurfaceMutationRequest, ControlSurfaceMutationResponse
from ubt_os.api.dependencies import require_dashboard_session, require_new_api_enabled, require_trusted_origin
from ubt_os.api.errors import trace_id_for
from ubt_os.services.supabase_auth import AuthenticatedUser

router = APIRouter(
    prefix="/workspaces/{workspace_id}/control-surfaces",
    dependencies=[Depends(require_trusted_origin), Depends(require_new_api_enabled)],
)


@router.post("/mutations", response_model=ControlSurfaceMutationResponse)
async def mutate(
    workspace_id: UUID,
    body: ControlSurfaceMutationRequest,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ControlSurfaceMutationResponse:
    """Accept only server-authenticated requests; no client state is trusted."""
    if body.workspace_id != str(workspace_id):
        return ControlSurfaceMutationResponse(
            state="rejected",
            trace_id=trace_id_for(request),
            idempotent=False,
            error_code="context_mismatch",
            error_message="workspace context does not match route",
        )
    # Role/project membership is resolved by the server-owned domain store in
    # the runtime adapter.  Repository-only mode fails closed when that
    # adapter has not been installed; it never treats a user id as an owner.
    resolver = getattr(request.app.state, "control_surface_resolver", None)
    if resolver is None:
        return ControlSurfaceMutationResponse(
            state="unavailable",
            trace_id=trace_id_for(request),
            idempotent=False,
            error_code="control_surface_resolver_unavailable",
            error_message="server authorization resolver is unavailable",
        )
    return await resolver.mutate(body=body, auth_user=user, trace_id=trace_id_for(request))
