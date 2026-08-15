"""Liveness and protected readiness contracts."""
from __future__ import annotations

from fastapi import APIRouter, Request, Response

from ubt_os.api.contracts import (
    CapabilityEntry,
    CapabilityResponse,
    IntegrationMaturityEntry,
    IntegrationMaturityResponse,
    LiveResponse,
    ReadinessResponse,
)
from ubt_os.api.errors import trace_id_for
from ubt_os.core.failure_model import IntegrationMaturityRegistry

public_router = APIRouter()
protected_router = APIRouter()
# `/health/integrations` and `/health/capabilities` are the two health reads
# the dashboard actually calls (canonicalClient.js) -- split from
# `protected_router` so they can accept the dashboard's cookie session as
# well as the legacy Bearer/HMAC path `/health/ready` keeps exclusively.
# See `require_authenticated_or_dashboard_session` for why.
dashboard_router = APIRouter()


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


@dashboard_router.get(
    "/health/integrations",
    response_model=IntegrationMaturityResponse,
    summary="Declared integration maturity",
)
def integrations(request: Request) -> IntegrationMaturityResponse:
    """Report declared maturity, and say plainly when nothing was declared.

    An empty registry is the honest answer in repository-only mode, and it is
    reported as ``declared: false`` rather than as a clean bill of health.
    "No integration is unstable" and "no integration has been assessed" look
    identical on a screen that only lists problems, and they are opposite
    claims about how much this deployment can be trusted.
    """
    registry = getattr(request.app.state, "integration_maturity", None)
    if not isinstance(registry, IntegrationMaturityRegistry):
        return IntegrationMaturityResponse(declared=False, trace_id=trace_id_for(request))
    names = registry.declared()
    return IntegrationMaturityResponse(
        declared=bool(names),
        trace_id=trace_id_for(request),
        items=tuple(
            IntegrationMaturityEntry(
                integration=status.integration,
                maturity=str(status.maturity),
                reason=status.reason,
                may_take_production_traffic=status.may_take_production_traffic,
            )
            for status in (registry.status(name) for name in names)
        ),
    )


@dashboard_router.get(
    "/health/capabilities",
    response_model=CapabilityResponse,
    summary="Provider-neutral capability maturity",
)
def capabilities(request: Request) -> CapabilityResponse:
    """Report each closed capability's aggregate state, from the same
    declared-integration registry `/health/integrations` reads.

    Honest the same way: nothing declared is `declared: false`, never a
    silently empty (and therefore reassuring-looking) map.
    """
    registry = getattr(request.app.state, "integration_maturity", None)
    if not isinstance(registry, IntegrationMaturityRegistry):
        return CapabilityResponse(declared=False, trace_id=trace_id_for(request))
    return CapabilityResponse(
        declared=bool(registry.declared()),
        trace_id=trace_id_for(request),
        capabilities={
            str(capability): CapabilityEntry(
                capability=str(capability),
                available=snapshot.available,
                blocking=snapshot.blocking,
                requires_external=snapshot.requires_external,
                reason=snapshot.reason,
            )
            for capability, snapshot in registry.capability_snapshot().items()
        },
    )
