"""Public and authenticated routes for Phase 7 attribution/economics."""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import RedirectResponse

from ubt_os.api.attribution_contracts import (
    AttributionResourceResponse,
    ConversionDefinitionRequest,
    ConversionIngestRequest,
    CostEventRequest,
    EconomicsPeriodRequest,
    ExchangeRateRequest,
    LeadIngestRequest,
    ProviderBenchmarkRequest,
    ProviderRequest,
    ProviderRoutePreviewRequest,
    ProviderUpdateRequest,
    TrackingDomainRequest,
    TrackingDomainUpdateRequest,
    TrackingLinkRequest,
    TrackingLinkUpdateRequest,
)
from ubt_os.api.dependencies import (
    AuthContext,
    require_attribution_v7_enabled,
    require_authenticated,
    require_dashboard_session,
    require_trusted_origin,
)
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.services.provider_router import (
    ProviderCandidate,
    ProviderRouteRequest,
    ProviderRouteUnavailable,
    route_provider,
)
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.supabase_auth import AuthenticatedUser

_ATTRIBUTION_NAMESPACE = UUID("96cf7342-7acd-4867-8fc3-7a84b8968d01")
_SAFE_CONTEXT = re.compile(r"^[A-Za-z0-9._:/+-]{1,200}$")

IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=200,
        pattern=r"^[A-Za-z0-9._:-]+$",
    ),
]
AdapterKey = Annotated[
    str,
    Header(
        alias="X-Attribution-Adapter",
        min_length=2,
        max_length=80,
        pattern=r"^[a-z][a-z0-9_.-]{1,79}$",
    ),
]
Mutation = Callable[[], Awaitable[dict[str, Any]]]

public_router = APIRouter(
    dependencies=[Depends(require_attribution_v7_enabled)],
)
read_router = APIRouter(
    dependencies=[Depends(require_attribution_v7_enabled)],
)
mutation_router = APIRouter(
    dependencies=[
        Depends(require_attribution_v7_enabled),
        Depends(require_trusted_origin),
    ],
)
ingest_router = APIRouter(
    dependencies=[Depends(require_attribution_v7_enabled)],
)


def _resource_id(kind: str, parent: UUID, actor: str, key: str) -> UUID:
    return uuid5(
        _ATTRIBUTION_NAMESPACE,
        f"{kind}\0{parent}\0{actor}\0{key}",
    )


async def _role(
    request: Request,
    user: AuthenticatedUser,
    workspace_id: UUID,
    *,
    write: bool,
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
    workspace_id: UUID,
    key: str,
    operation_name: str,
    payload: dict[str, Any],
    resource_type: str,
    resource_id: UUID,
    actor_id: str,
    operation: Mutation,
) -> dict[str, Any]:
    return await execute_audited_idempotent(
        writer=request.app.state.security_audit_writer,
        idempotency_store=request.app.state.idempotency_store,
        route=(
            f"/api/v1/attribution-v7/{operation_name}"
            f"/workspaces/{workspace_id}/actors/{actor_id}"
            f"/resources/{resource_id}"
        ),
        key=key,
        payload=payload,
        operation=operation,
        event_type=f"attribution_v7.{operation_name}",
        actor_id=actor_id,
        trace_id=trace_id_for(request),
        resource_type=resource_type,
        resource_id=str(resource_id),
    )


def _response(
    *,
    resource_type: str,
    resource_id: UUID,
    workspace_id: UUID,
    project_id: UUID | None,
    data: dict[str, Any],
) -> AttributionResourceResponse:
    return AttributionResourceResponse(
        resource_type=resource_type,
        resource_id=resource_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


def _conversion_payload(
    request: Request,
    body: ConversionIngestRequest,
    ingestion_method: str,
) -> dict[str, Any]:
    payload = body.model_dump(
        mode="json",
        exclude={"attribution_key"},
        exclude_none=True,
    )
    payload["ingestion_method"] = ingestion_method
    if body.attribution_key is not None:
        payload["attribution_key_hash"] = (
            request.app.state.attribution_privacy.attribution_key(
                body.attribution_key.get_secret_value()
            )
        )
    return payload


def _lead_payload(
    request: Request,
    body: LeadIngestRequest,
) -> dict[str, Any]:
    payload = body.model_dump(
        mode="json",
        exclude={"contact_reference", "keyword"},
        exclude_none=True,
    )
    privacy = request.app.state.attribution_privacy
    if body.contact_reference is not None:
        payload["contact_reference_hash"] = privacy.contact_reference(
            body.contact_reference.get_secret_value()
        )
    if body.keyword is not None:
        payload["keyword_hash"] = privacy.keyword(
            body.keyword.get_secret_value()
        )
    return payload


def _require_adapter(
    request: Request,
    auth: AuthContext,
    adapter_key: str,
) -> None:
    if auth.kind != "hmac":
        raise ApiProblem(
            403,
            "signed_postback_required",
            "A replay-safe signed postback is required",
        )
    allowed = request.app.state.gateway_settings.attribution_privacy.allowed_source_keys
    if adapter_key not in allowed:
        raise ApiProblem(
            403,
            "attribution_adapter_denied",
            "Attribution adapter is not allowed",
        )


def _safe_context_value(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()[:200]
    return normalized if _SAFE_CONTEXT.fullmatch(normalized) else None


def _destination_with_click(
    destination_url: str,
    click_id: str,
    allowed_subids: list[str],
    request: Request,
) -> str:
    parsed = urlsplit(destination_url)
    replaced = {"ubt_click_id", *allowed_subids}
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key not in replaced
    ]
    for key in allowed_subids:
        value = request.query_params.get(key)
        if value is not None and len(value) <= 300 and "\x00" not in value:
            query.append((key, value))
    query.append(("ubt_click_id", click_id))
    return urlunsplit(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            urlencode(query, doseq=True),
            parsed.fragment,
        )
    )


@public_router.get("/r/{slug}", include_in_schema=False)
async def redirect_tracking_link(slug: str, request: Request) -> RedirectResponse:
    hostname = (request.url.hostname or "").lower().rstrip(".")
    if not hostname:
        raise ApiProblem(404, "tracking_link_unavailable", "Tracking link is unavailable")

    privacy = request.app.state.attribution_privacy
    occurred_at = datetime.now(UTC)
    peer_address = request.client.host if request.client else None
    client_address = privacy.client_address(
        peer_address,
        request.headers.get("X-Forwarded-For"),
    )
    user_agent = request.headers.get("User-Agent", "")
    click_id = uuid4()
    request_key = trace_id_for(request)
    raw_attribution_key = request.query_params.get("attribution_key")
    source_metadata = {
        key: value
        for key, value in {
            "utm_source": _safe_context_value(request.query_params.get("utm_source")),
            "utm_medium": _safe_context_value(request.query_params.get("utm_medium")),
            "utm_campaign": _safe_context_value(
                request.query_params.get("utm_campaign")
            ),
            "referrer_origin": privacy.referrer_origin(
                request.headers.get("Referer")
            ),
        }.items()
        if value is not None
    }
    result = await request.app.state.attribution_store.record_click(
        click_id=click_id,
        hostname=hostname,
        slug=slug,
        occurred_at=occurred_at,
        fingerprint_hash=privacy.fingerprint(
            client_address,
            user_agent,
            occurred_at=occurred_at,
        ),
        attribution_key_hash=(
            privacy.attribution_key(raw_attribution_key)
            if raw_attribution_key
            else None
        ),
        dedupe_key=privacy.dedupe_key(hostname, slug, request_key),
        flags={
            "is_test": False,
            "is_bot": privacy.is_bot(user_agent),
            "is_internal": privacy.is_internal(client_address),
        },
        source_metadata=source_metadata,
        platform_context={
            "agent_family": privacy.agent_family(user_agent),
        },
        technical_metadata={
            "address_family": privacy.address_family(client_address),
            "privacy_schema": "hmac-v1",
        },
        trace_id=trace_id_for(request),
    )
    if result.get("rate_limited") is True:
        raise ApiProblem(
            429,
            "tracking_rate_limited",
            "Tracking request rate limit exceeded",
            headers={"Retry-After": "60"},
        )
    returned_click_id = result.get("click_id")
    destination = result.get("destination_url")
    allowed_subids = result.get("allowed_subids", [])
    if (
        not returned_click_id
        or not isinstance(destination, str)
        or not isinstance(allowed_subids, list)
        or any(not isinstance(value, str) for value in allowed_subids)
    ):
        raise ApiProblem(
            404,
            "tracking_link_unavailable",
            "Tracking link is unavailable",
        )
    response = RedirectResponse(
        _destination_with_click(
            destination,
            str(returned_click_id),
            allowed_subids,
            request,
        ),
        status_code=307,
    )
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@mutation_router.post(
    "/workspaces/{workspace_id}/tracking-domains",
    response_model=AttributionResourceResponse,
)
async def create_tracking_domain(
    workspace_id: UUID,
    body: TrackingDomainRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    domain_id = _resource_id("tracking-domain", workspace_id, user.id, key)
    payload = body.model_dump(mode="json")

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.create_domain(
            domain_id=domain_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="tracking-domain-create",
        payload=payload,
        resource_type="tracking-domain",
        resource_id=domain_id,
        actor_id=user.id,
        operation=execute,
    )
    return _response(
        resource_type="tracking-domain",
        resource_id=domain_id,
        workspace_id=workspace_id,
        project_id=None,
        data=data,
    )


@mutation_router.patch(
    "/workspaces/{workspace_id}/tracking-domains/{domain_id}",
    response_model=AttributionResourceResponse,
)
async def update_tracking_domain(
    workspace_id: UUID,
    domain_id: UUID,
    body: TrackingDomainUpdateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    payload = body.model_dump(
        mode="json",
        exclude={"expected_version"},
        exclude_none=True,
    )

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.update_domain(
            domain_id=domain_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            expected_version=body.expected_version,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="tracking-domain-update",
        payload=body.model_dump(mode="json", exclude_none=True),
        resource_type="tracking-domain",
        resource_id=domain_id,
        actor_id=user.id,
        operation=execute,
    )
    return _response(
        resource_type="tracking-domain",
        resource_id=domain_id,
        workspace_id=workspace_id,
        project_id=None,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/tracking-links",
    response_model=AttributionResourceResponse,
)
async def create_tracking_link(
    workspace_id: UUID,
    project_id: UUID,
    body: TrackingLinkRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    link_id = _resource_id("tracking-link", project_id, user.id, key)
    payload = body.model_dump(mode="json", exclude_none=True)

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.create_link(
            link_id=link_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="tracking-link-create",
        payload=payload,
        resource_type="tracking-link",
        resource_id=link_id,
        actor_id=user.id,
        operation=execute,
    )
    return _response(
        resource_type="tracking-link",
        resource_id=link_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.patch(
    "/workspaces/{workspace_id}/projects/{project_id}/tracking-links/{link_id}",
    response_model=AttributionResourceResponse,
)
async def update_tracking_link(
    workspace_id: UUID,
    project_id: UUID,
    link_id: UUID,
    body: TrackingLinkUpdateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    payload = body.model_dump(
        mode="json",
        exclude={"expected_version"},
        exclude_none=True,
    )

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.update_link(
            link_id=link_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            expected_version=body.expected_version,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="tracking-link-update",
        payload=body.model_dump(mode="json", exclude_none=True),
        resource_type="tracking-link",
        resource_id=link_id,
        actor_id=user.id,
        operation=execute,
    )
    return _response(
        resource_type="tracking-link",
        resource_id=link_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/conversion-definitions",
    response_model=AttributionResourceResponse,
)
async def create_conversion_definition(
    workspace_id: UUID,
    project_id: UUID,
    body: ConversionDefinitionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    definition_id = _resource_id(
        "conversion-definition",
        project_id,
        user.id,
        key,
    )
    payload = body.model_dump(mode="json", exclude_none=True)

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.create_conversion_definition(
            definition_id=definition_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="conversion-definition-create",
        payload=payload,
        resource_type="conversion-definition",
        resource_id=definition_id,
        actor_id=user.id,
        operation=execute,
    )
    return _response(
        resource_type="conversion-definition",
        resource_id=definition_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


async def _ingest_conversion(
    *,
    workspace_id: UUID,
    project_id: UUID,
    body: ConversionIngestRequest,
    request: Request,
    key: str,
    actor_type: str,
    actor_id: str,
    ingestion_method: str,
) -> AttributionResourceResponse:
    conversion_id = _resource_id("conversion", project_id, actor_id, key)
    attribution_id = _resource_id("attribution", project_id, actor_id, key)
    payout_id = _resource_id("payout", project_id, actor_id, key)
    payload = _conversion_payload(request, body, ingestion_method)

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.ingest_conversion(
            conversion_id=conversion_id,
            attribution_id=attribution_id,
            payout_id=payout_id,
            workspace_id=workspace_id,
            project_id=project_id,
            actor_type=actor_type,
            actor_id=actor_id,
            idempotency_key=key,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name=f"conversion-{ingestion_method}",
        payload=payload,
        resource_type="conversion-event",
        resource_id=conversion_id,
        actor_id=actor_id,
        operation=execute,
    )
    return _response(
        resource_type="conversion-event",
        resource_id=conversion_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/conversions",
    response_model=AttributionResourceResponse,
)
async def ingest_manual_conversion(
    workspace_id: UUID,
    project_id: UUID,
    body: ConversionIngestRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    return await _ingest_conversion(
        workspace_id=workspace_id,
        project_id=project_id,
        body=body,
        request=request,
        key=key,
        actor_type="user",
        actor_id=user.id,
        ingestion_method="manual",
    )


@ingest_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/postbacks/conversions",
    response_model=AttributionResourceResponse,
)
async def ingest_signed_conversion(
    workspace_id: UUID,
    project_id: UUID,
    body: ConversionIngestRequest,
    request: Request,
    key: IdempotencyKey,
    adapter_key: AdapterKey,
    auth: Annotated[AuthContext, Depends(require_authenticated)],
) -> AttributionResourceResponse:
    _require_adapter(request, auth, adapter_key)
    if body.source_key != adapter_key:
        raise ApiProblem(
            422,
            "attribution_source_mismatch",
            "Postback source does not match the signed adapter",
        )
    return await _ingest_conversion(
        workspace_id=workspace_id,
        project_id=project_id,
        body=body,
        request=request,
        key=key,
        actor_type="adapter",
        actor_id=adapter_key,
        ingestion_method="signed_postback",
    )


async def _ingest_lead(
    *,
    workspace_id: UUID,
    project_id: UUID,
    body: LeadIngestRequest,
    request: Request,
    key: str,
    actor_type: str,
    actor_id: str,
) -> AttributionResourceResponse:
    lead_id = _resource_id("lead", project_id, actor_id, key)
    payload = _lead_payload(request, body)

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.ingest_lead(
            lead_id=lead_id,
            workspace_id=workspace_id,
            project_id=project_id,
            actor_type=actor_type,
            actor_id=actor_id,
            idempotency_key=key,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="lead-ingest",
        payload=payload,
        resource_type="lead-event",
        resource_id=lead_id,
        actor_id=actor_id,
        operation=execute,
    )
    return _response(
        resource_type="lead-event",
        resource_id=lead_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/leads",
    response_model=AttributionResourceResponse,
)
async def ingest_manual_lead(
    workspace_id: UUID,
    project_id: UUID,
    body: LeadIngestRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    if body.adapter_type != "manual":
        raise ApiProblem(
            422,
            "manual_lead_adapter_invalid",
            "Dashboard lead ingestion requires the manual adapter type",
        )
    return await _ingest_lead(
        workspace_id=workspace_id,
        project_id=project_id,
        body=body,
        request=request,
        key=key,
        actor_type="user",
        actor_id=user.id,
    )


@ingest_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/postbacks/leads",
    response_model=AttributionResourceResponse,
)
async def ingest_signed_lead(
    workspace_id: UUID,
    project_id: UUID,
    body: LeadIngestRequest,
    request: Request,
    key: IdempotencyKey,
    adapter_key: AdapterKey,
    auth: Annotated[AuthContext, Depends(require_authenticated)],
) -> AttributionResourceResponse:
    _require_adapter(request, auth, adapter_key)
    if body.adapter_type == "manual":
        raise ApiProblem(
            422,
            "signed_lead_adapter_invalid",
            "Signed lead ingestion cannot use the manual adapter type",
        )
    return await _ingest_lead(
        workspace_id=workspace_id,
        project_id=project_id,
        body=body,
        request=request,
        key=key,
        actor_type="adapter",
        actor_id=adapter_key,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/providers",
    response_model=AttributionResourceResponse,
)
async def create_provider(
    workspace_id: UUID,
    body: ProviderRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    provider_id = _resource_id("provider", workspace_id, user.id, key)
    payload = body.model_dump(mode="json", exclude_none=True)

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.create_provider(
            provider_id=provider_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="provider-create",
        payload=payload,
        resource_type="provider",
        resource_id=provider_id,
        actor_id=user.id,
        operation=execute,
    )
    return _response(
        resource_type="provider",
        resource_id=provider_id,
        workspace_id=workspace_id,
        project_id=None,
        data=data,
    )


@mutation_router.patch(
    "/workspaces/{workspace_id}/providers/{provider_id}",
    response_model=AttributionResourceResponse,
)
async def update_provider(
    workspace_id: UUID,
    provider_id: UUID,
    body: ProviderUpdateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    payload = body.model_dump(
        mode="json",
        exclude={"expected_version"},
        exclude_none=True,
    )

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.update_provider(
            provider_id=provider_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            expected_version=body.expected_version,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="provider-update",
        payload=body.model_dump(mode="json", exclude_none=True),
        resource_type="provider",
        resource_id=provider_id,
        actor_id=user.id,
        operation=execute,
    )
    return _response(
        resource_type="provider",
        resource_id=provider_id,
        workspace_id=workspace_id,
        project_id=None,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/providers/{provider_id}/benchmarks",
    response_model=AttributionResourceResponse,
)
async def record_provider_benchmark(
    workspace_id: UUID,
    provider_id: UUID,
    body: ProviderBenchmarkRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    benchmark_id = _resource_id("provider-benchmark", provider_id, user.id, key)
    payload = body.model_dump(mode="json", exclude_none=True)

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.record_benchmark(
            benchmark_id=benchmark_id,
            provider_id=provider_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="provider-benchmark",
        payload=payload,
        resource_type="provider-benchmark",
        resource_id=benchmark_id,
        actor_id=user.id,
        operation=execute,
    )
    return _response(
        resource_type="provider-benchmark",
        resource_id=benchmark_id,
        workspace_id=workspace_id,
        project_id=None,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/exchange-rates",
    response_model=AttributionResourceResponse,
)
async def record_exchange_rate(
    workspace_id: UUID,
    body: ExchangeRateRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    rate_id = _resource_id("exchange-rate", workspace_id, user.id, key)
    payload = body.model_dump(mode="json")

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.record_exchange_rate(
            rate_id=rate_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            idempotency_key=key,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="exchange-rate",
        payload=payload,
        resource_type="exchange-rate",
        resource_id=rate_id,
        actor_id=user.id,
        operation=execute,
    )
    return _response(
        resource_type="exchange-rate",
        resource_id=rate_id,
        workspace_id=workspace_id,
        project_id=None,
        data=data,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/costs",
    response_model=AttributionResourceResponse,
)
async def record_cost(
    workspace_id: UUID,
    project_id: UUID,
    body: CostEventRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    cost_id = _resource_id("cost", project_id, user.id, key)
    payload = body.model_dump(mode="json", exclude_none=True)

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.record_cost(
            cost_id=cost_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            idempotency_key=key,
            payload=payload,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="cost-record",
        payload=payload,
        resource_type="cost-event",
        resource_id=cost_id,
        actor_id=user.id,
        operation=execute,
    )
    return _response(
        resource_type="cost-event",
        resource_id=cost_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


def _provider_candidate(row: dict[str, Any]) -> ProviderCandidate:
    limits = row.get("limits")
    max_units: Decimal | None = None
    if isinstance(limits, dict) and limits.get("max_units") is not None:
        max_units = Decimal(str(limits["max_units"]))
    formats = row.get("supported_formats")
    if not isinstance(formats, list):
        raise ValueError("provider formats are invalid")
    return ProviderCandidate(
        provider_id=str(row["id"]),
        provider_key=str(row["provider_key"]),
        category=str(row["category"]),
        price_per_unit=Decimal(str(row["price_per_unit"])),
        currency=str(row["currency"]),
        quality_score=Decimal(str(row["quality_score"])),
        latency_ms=int(row["latency_ms"]),
        success_rate=Decimal(str(row["success_rate"])),
        supported_formats=frozenset(str(value) for value in formats),
        health=str(row["health"]),
        maturity=str(row["maturity"]),
        approval_threshold_amount=(
            Decimal(str(row["approval_threshold_amount"]))
            if row.get("approval_threshold_amount") is not None
            else None
        ),
        max_units=max_units,
    )


@read_router.post(
    "/workspaces/{workspace_id}/provider-routing/preview",
    response_model=AttributionResourceResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def preview_provider_route(
    workspace_id: UUID,
    body: ProviderRoutePreviewRequest,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=False)
    rows = await request.app.state.attribution_store.list_provider_candidates(
        workspace_id=workspace_id,
        category=body.category,
        trace_id=trace_id_for(request),
    )
    try:
        candidates = [_provider_candidate(row) for row in rows]
        decision = route_provider(
            candidates,
            ProviderRouteRequest(
                category=body.category,
                output_format=body.output_format,
                units=body.units,
                currency=body.currency,
                minimum_quality=body.minimum_quality,
                minimum_success_rate=body.minimum_success_rate,
                maximum_latency_ms=body.maximum_latency_ms,
                budget=body.budget,
                allow_canary=body.allow_canary,
            ),
        )
        provider_id = UUID(decision.provider_id)
    except (ProviderRouteUnavailable, InvalidOperation, ValueError, KeyError):
        raise ApiProblem(
            422,
            "provider_route_unavailable",
            "No healthy provider satisfies the routing constraints",
        ) from None
    return _response(
        resource_type="provider-route-decision",
        resource_id=provider_id,
        workspace_id=workspace_id,
        project_id=None,
        data={
            "provider_id": decision.provider_id,
            "provider_key": decision.provider_key,
            "estimated_amount": str(decision.estimated_amount),
            "currency": decision.currency,
            "approval_required": decision.approval_required,
            "rationale": list(decision.rationale),
        },
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/reports/snapshots",
    response_model=AttributionResourceResponse,
)
async def capture_economics_snapshot(
    workspace_id: UUID,
    project_id: UUID,
    body: EconomicsPeriodRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AttributionResourceResponse:
    await _role(request, user, workspace_id, write=True)
    snapshot_id = _resource_id("economics-snapshot", project_id, user.id, key)
    payload = body.model_dump(mode="json")

    async def execute() -> dict[str, Any]:
        return await request.app.state.attribution_store.capture_snapshot(
            snapshot_id=snapshot_id,
            workspace_id=workspace_id,
            project_id=project_id,
            auth_user_id=user.id,
            period_start=body.period_start,
            period_end=body.period_end,
            base_currency=body.base_currency,
            trace_id=trace_id_for(request),
        )

    data = await _mutate(
        request=request,
        workspace_id=workspace_id,
        key=key,
        operation_name="economics-snapshot",
        payload=payload,
        resource_type="economics-snapshot",
        resource_id=snapshot_id,
        actor_id=user.id,
        operation=execute,
    )
    return _response(
        resource_type="economics-snapshot",
        resource_id=snapshot_id,
        workspace_id=workspace_id,
        project_id=project_id,
        data=data,
    )


@read_router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/reports/economics",
)
async def get_economics_report(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    period_start: Annotated[datetime, Query()],
    period_end: Annotated[datetime, Query()],
    base_currency: Annotated[
        str,
        Query(pattern=r"^[A-Za-z0-9]{3,12}$"),
    ],
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> dict[str, Any]:
    await _role(request, user, workspace_id, write=False)
    if period_end <= period_start:
        raise ApiProblem(
            422,
            "economics_period_invalid",
            "Report period is invalid",
        )
    return await request.app.state.attribution_store.report(
        workspace_id=workspace_id,
        project_id=project_id,
        auth_user_id=user.id,
        period_start=period_start,
        period_end=period_end,
        base_currency=base_currency.upper(),
        trace_id=trace_id_for(request),
    )
