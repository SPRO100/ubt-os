"""Version and rollout metadata for authenticated operators."""
from __future__ import annotations

from fastapi import APIRouter, Request

from ubt_os import __version__
from ubt_os.api.contracts import ApiInfoResponse, RolloutFlagsResponse
from ubt_os.api.errors import trace_id_for

router = APIRouter()


@router.get(
    "/system/info",
    response_model=ApiInfoResponse,
    summary="API version and rollout state",
)
async def info(request: Request) -> ApiInfoResponse:
    flags = request.app.state.gateway_settings.security.flags
    return ApiInfoResponse(
        application_version=__version__,
        flags=RolloutFlagsResponse(
            new_api=flags.new_api,
            dashboard_bff=flags.dashboard_bff,
            rls_enforced=flags.rls_enforced,
            encrypted_tokens_v2=flags.encrypted_tokens_v2,
            tls_hsts=flags.tls_hsts,
            webhook_signature_v2=flags.webhook_signature_v2,
            security_audit_v2=flags.security_audit_v2,
            domain_v2=flags.domain_v2,
            orchestrator_v3=flags.orchestrator_v3,
            project_brain_v4=flags.project_brain_v4,
            content_v3=flags.content_v3,
            publication_v6=flags.publication_v6,
            attribution_v7=flags.attribution_v7,
        ),
        trace_id=trace_id_for(request),
    )
