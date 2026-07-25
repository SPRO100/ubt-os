"""Liveness and protected readiness contracts."""
from __future__ import annotations

from fastapi import APIRouter, Request, Response

from ubt_os.api.contracts import LiveResponse, ReadinessResponse
from ubt_os.api.errors import trace_id_for

public_router = APIRouter()
protected_router = APIRouter()


@public_router.get(
    "/health/live",
    response_model=LiveResponse,
    summary="Process liveness",
)
async def live() -> LiveResponse:
    return LiveResponse()


@protected_router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Dependency readiness",
)
def ready(request: Request, response: Response) -> ReadinessResponse:
    health = request.app.state.dependency_checker()
    if not health.ready:
        response.status_code = 503
    return ReadinessResponse(
        status="ready" if health.ready else "degraded",
        dependencies=health.as_dict(),
        trace_id=trace_id_for(request),
    )
