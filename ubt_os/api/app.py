"""FastAPI application factory for the versioned strangler gateway."""
from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from ubt_os import __version__
from ubt_os.api.dependencies import (
    require_authenticated,
    require_authenticated_or_dashboard_session,
    require_new_api_enabled,
)
from ubt_os.api.errors import (
    ApiProblem,
    api_problem_handler,
    http_exception_handler,
    unhandled_exception_handler,
    validation_error_handler,
)
from ubt_os.api.legacy import LegacyApiClient
from ubt_os.api.middleware import RequestBodyLimitMiddleware, RequestContextMiddleware
from ubt_os.api.routers import (
    attribution,
    account_edition_identity,
    auth,
    dashboard,
    dashboard_data,
    dashboard_mutations,
    expansion,
    content_v3,
    media,
    control_surfaces,
    domain,
    economics_inputs,
    health,
    orchestrator,
    orchestrator_control,
    phase8,
    profit_center,
    publication,
    publication_calendar,
    project_brain,
    system,
    white_pilots,
)
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.control_surfaces_core import ControlSurfaceEngine
from ubt_os.core.control_surface_supabase_store import SupabaseControlSurfaceStateStore
from ubt_os.services.control_surface_resolver import ProductionControlSurfaceResolver
from ubt_os.services.health import DependencyHealth, check_dependencies
from ubt_os.services.attribution import AttributionStore
from ubt_os.services.attribution_adapters import AttributionAdapterRegistry
from ubt_os.services.attribution_privacy import AttributionPrivacy
from ubt_os.services.content_v3 import ContentV3Store
from ubt_os.services.domain import DomainStore
from ubt_os.services.durable_jobs import DurableJobStore
from ubt_os.services.expansion import ExpansionStore
from ubt_os.services.idempotency import IdempotencyStore, RedisIdempotencyStore
from ubt_os.services.n8n_api import N8nApiClient
from ubt_os.services.orchestrator_control import OrchestratorControlStore
from ubt_os.services.orchestrator_conversation import (
    OrchestratorConversationService,
)
from ubt_os.services.phase8 import Phase8Store
from ubt_os.services.profit_center import ProfitCenterStore
from ubt_os.services.project_brain import ProjectBrainStore
from ubt_os.services.publication import PublicationStore
from ubt_os.services.account_edition_identity import AccountEditionIdentityStore
from ubt_os.services.economics_inputs import EconomicsInputStore
from ubt_os.services.publication_calendar import PublicationCalendarStore
from ubt_os.services.security_audit import (
    LoggingSecurityAuditWriter,
    SecurityAuditWriter,
    SupabaseSecurityAuditWriter,
)
from ubt_os.services.supabase_data import SupabaseDataClient
from ubt_os.services.supabase_auth import DashboardAuthProvider, SupabaseAuthClient
from ubt_os.services.telegram_identity import TelegramIdentityStore
from ubt_os.services.telegram_bot import TelegramApiClient, TelegramBotService
from ubt_os.services.white_pilots import WhitePilotStore
from ubt_os.core.media_route_parity import MediaProviders
from ubt_os.services.media_operations import MediaOperationStore
from ubt_os.services.webhook_replay import (
    AsyncRedisWebhookReplayStore,
    AsyncWebhookReplayStore,
)

DependencyChecker = Callable[[], DependencyHealth]


def create_app(
    settings: GatewaySettings | None = None,
    *,
    dependency_checker: DependencyChecker | None = None,
    legacy_client: LegacyApiClient | None = None,
    idempotency_store: IdempotencyStore | None = None,
    webhook_replay_store: AsyncWebhookReplayStore | None = None,
    dashboard_auth: DashboardAuthProvider | None = None,
    n8n_client: N8nApiClient | None = None,
    supabase_data_client: SupabaseDataClient | None = None,
    security_audit_writer: SecurityAuditWriter | None = None,
    telegram_identity_store: TelegramIdentityStore | None = None,
    domain_store: DomainStore | None = None,
    durable_job_store: DurableJobStore | None = None,
    orchestrator_control_store: OrchestratorControlStore | None = None,
    orchestrator_conversation_service: OrchestratorConversationService | None = None,
    project_brain_store: ProjectBrainStore | None = None,
    content_v3_store: ContentV3Store | None = None,
    publication_store: PublicationStore | None = None,
    publication_calendar_store: PublicationCalendarStore | None = None,
    attribution_store: AttributionStore | None = None,
    attribution_adapter_registry: AttributionAdapterRegistry | None = None,
    phase8_store: Phase8Store | None = None,
    profit_center_store: ProfitCenterStore | None = None,
    telegram_bot_service: TelegramBotService | None = None,
    white_pilot_store: WhitePilotStore | None = None,
    expansion_store: ExpansionStore | None = None,
    media_providers: MediaProviders | None = None,
    media_operation_store: MediaOperationStore | None = None,
    control_surface_resolver: ProductionControlSurfaceResolver | None = None,
) -> FastAPI:
    gateway_settings = GatewaySettings.from_env() if settings is None else settings
    owns_idempotency_store = idempotency_store is None
    mutation_store = idempotency_store or RedisIdempotencyStore(
        gateway_settings.redis_url,
        gateway_settings.idempotency_ttl_seconds,
    )
    owns_webhook_replay_store = webhook_replay_store is None
    replay_store = webhook_replay_store or AsyncRedisWebhookReplayStore(
        gateway_settings.redis_url,
    )
    data_client = supabase_data_client or SupabaseDataClient(
        gateway_settings.supabase_data
    )
    audit_writer = security_audit_writer
    if audit_writer is None:
        audit_writer = (
            SupabaseSecurityAuditWriter(data_client)
            if gateway_settings.security.flags.security_audit_v2
            else LoggingSecurityAuditWriter()
        )
    identity_store = telegram_identity_store or TelegramIdentityStore(
        data_client
    )
    canonical_phase8_store = phase8_store or Phase8Store(data_client)
    canonical_white_pilot_store = white_pilot_store or WhitePilotStore(
        data_client
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if owns_idempotency_store and isinstance(
            mutation_store,
            RedisIdempotencyStore,
        ):
            await mutation_store.aclose()
        if owns_webhook_replay_store and isinstance(
            replay_store,
            AsyncRedisWebhookReplayStore,
        ):
            await replay_store.aclose()

    app = FastAPI(
        title="UBT OS API",
        summary="Versioned gateway for the incremental UBT OS migration",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.gateway_settings = gateway_settings
    app.state.dependency_checker = dependency_checker or check_dependencies
    app.state.legacy_client = legacy_client or LegacyApiClient(gateway_settings)
    app.state.idempotency_store = mutation_store
    app.state.webhook_replay_store = replay_store
    app.state.dashboard_auth = dashboard_auth or SupabaseAuthClient(
        gateway_settings.dashboard_session
    )
    app.state.n8n_client = n8n_client or N8nApiClient(gateway_settings.n8n)
    app.state.supabase_data_client = data_client
    app.state.security_audit_writer = audit_writer
    app.state.telegram_identity_store = identity_store
    app.state.domain_store = domain_store or DomainStore(data_client)
    # `control_surface_resolver` stays unset (None) exactly like every other
    # unconfigured integration when Supabase credentials are absent -- the
    # router's own `resolver is None` fail-closed branch already handles
    # that honestly (`control_surface_resolver_unavailable`), unchanged.
    app.state.control_surface_resolver = control_surface_resolver or (
        ProductionControlSurfaceResolver(
            ControlSurfaceEngine(
                store=SupabaseControlSurfaceStateStore(
                    supabase_url=gateway_settings.supabase_data.supabase_url or "",
                    service_key=gateway_settings.supabase_data.service_key,
                    timeout_seconds=gateway_settings.supabase_data.timeout_seconds,
                )
            ),
            app.state.domain_store,
        )
        if gateway_settings.supabase_data.configured
        else None
    )
    app.state.durable_job_store = durable_job_store or DurableJobStore(data_client)
    app.state.orchestrator_control_store = (
        orchestrator_control_store or OrchestratorControlStore(data_client)
    )
    app.state.project_brain_store = (
        project_brain_store or ProjectBrainStore(data_client)
    )
    app.state.orchestrator_conversation_service = (
        orchestrator_conversation_service
        or OrchestratorConversationService(
            control_store=app.state.orchestrator_control_store,
            project_brain_store=app.state.project_brain_store,
        )
    )
    app.state.content_v3_store = content_v3_store or ContentV3Store(data_client)
    app.state.publication_store = publication_store or PublicationStore(data_client)
    app.state.account_edition_identity_store = AccountEditionIdentityStore(data_client)
    app.state.publication_calendar_store = publication_calendar_store or PublicationCalendarStore(data_client)
    app.state.attribution_store = attribution_store or AttributionStore(data_client)
    app.state.attribution_privacy = AttributionPrivacy(
        gateway_settings.attribution_privacy
    )
    app.state.attribution_adapter_registry = (
        attribution_adapter_registry or AttributionAdapterRegistry()
    )
    app.state.phase8_store = canonical_phase8_store
    app.state.profit_center_store = profit_center_store or ProfitCenterStore(data_client)
    app.state.economics_input_store = EconomicsInputStore(data_client)
    app.state.telegram_bot_service = telegram_bot_service or TelegramBotService(
        identity_store=identity_store,
        phase8_store=canonical_phase8_store,
        sender=TelegramApiClient(gateway_settings.telegram_bot),
        conversation_service=app.state.orchestrator_conversation_service,
    )
    app.state.white_pilot_store = canonical_white_pilot_store
    app.state.expansion_store = expansion_store or ExpansionStore(data_client)
    # Provider-neutral by default: no adapter means structured provider_unavailable.
    app.state.media_providers = media_providers or MediaProviders()
    app.state.media_operation_store = media_operation_store or MediaOperationStore(data_client)

    cors_origins = [
        origin
        for origin in gateway_settings.security.cors_allowed_origins
        if origin != "*"
    ]
    if (
        "*" in gateway_settings.security.cors_allowed_origins
        and not gateway_settings.security.flags.security_strict_auth
    ):
        cors_origins.append("*")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=gateway_settings.security.flags.dashboard_bff,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "X-Request-Id",
            "X-Webhook-Signature",
            "X-Webhook-Timestamp",
            "X-Webhook-Nonce",
            "X-Usage-Source",
            "X-Telegram-Bot-Api-Secret-Token",
        ],
    )
    app.add_middleware(
        RequestBodyLimitMiddleware,
        max_bytes=gateway_settings.security.max_request_body_bytes,
    )
    app.add_middleware(
        RequestContextMiddleware,
        hsts_enabled=gateway_settings.security.flags.tls_hsts,
    )

    app.add_exception_handler(ApiProblem, api_problem_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

    app.include_router(health.public_router, prefix="/api/v1", tags=["health"])
    app.include_router(
        attribution.public_router,
        tags=["attribution-v7"],
    )
    app.include_router(auth.router, prefix="/api/v1/auth", tags=["auth"])
    app.include_router(
        dashboard.router,
        prefix="/api/v1/dashboard",
        tags=["dashboard"],
    )
    app.include_router(
        dashboard.read_router,
        prefix="/api/v1/dashboard",
        tags=["dashboard"],
    )
    app.include_router(
        dashboard_data.router,
        prefix="/api/v1/dashboard/data",
        tags=["dashboard-data"],
    )
    app.include_router(
        dashboard_mutations.router,
        prefix="/api/v1/dashboard/data",
        tags=["dashboard-data"],
    )
    app.include_router(domain.read_router, prefix="/api/v1", tags=["domain"])
    app.include_router(domain.mutation_router, prefix="/api/v1", tags=["domain"])
    app.include_router(
        orchestrator_control.read_router,
        prefix="/api/v1",
        tags=["orchestrator-control"],
    )
    app.include_router(
        orchestrator_control.mutation_router,
        prefix="/api/v1",
        tags=["orchestrator-control"],
    )
    app.include_router(
        project_brain.read_router,
        prefix="/api/v1",
        tags=["project-brain"],
    )
    app.include_router(
        project_brain.mutation_router,
        prefix="/api/v1",
        tags=["project-brain"],
    )
    app.include_router(
        content_v3.read_router,
        prefix="/api/v1",
        tags=["content-v3"],
    )
    app.include_router(
        content_v3.mutation_router,
        prefix="/api/v1",
        tags=["content-v3"],
    )
    app.include_router(media.router, prefix="/api/v1", tags=["media"])
    app.include_router(
        publication.read_router,
        prefix="/api/v1",
        tags=["publication-v6"],
    )
    app.include_router(
        publication.mutation_router,
        prefix="/api/v1",
        tags=["publication-v6"],
    )
    app.include_router(
        publication_calendar.router,
        prefix="/api/v1",
        tags=["publication-calendar-v7"],
    )
    app.include_router(
        publication_calendar.mutation_router,
        prefix="/api/v1",
        tags=["publication-calendar-v7"],
    )
    app.include_router(account_edition_identity.router, prefix="/api/v1", tags=["account-edition-identity"])
    app.include_router(
        attribution.read_router,
        prefix="/api/v1",
        tags=["attribution-v7"],
    )
    app.include_router(
        attribution.mutation_router,
        prefix="/api/v1",
        tags=["attribution-v7"],
    )
    app.include_router(
        attribution.ingest_router,
        prefix="/api/v1",
        tags=["attribution-v7"],
    )
    app.include_router(
        phase8.telegram_router,
        prefix="/api/v1",
        tags=["telegram-v2"],
    )
    app.include_router(
        phase8.read_router,
        prefix="/api/v1",
        tags=["dashboard-v3"],
    )
    app.include_router(
        profit_center.router,
        prefix="/api/v1",
        tags=["profit-center"],
    )
    app.include_router(
        economics_inputs.router,
        prefix="/api/v1",
        tags=["economics-inputs"],
    )
    app.include_router(
        phase8.mutation_router,
        prefix="/api/v1",
        tags=["dashboard-v3"],
    )
    app.include_router(
        control_surfaces.router,
        prefix="/api/v1",
        tags=["control-surfaces"],
    )
    app.include_router(
        white_pilots.read_router,
        prefix="/api/v1",
        tags=["white-pilots-v9"],
    )
    app.include_router(
        white_pilots.mutation_router,
        prefix="/api/v1",
        tags=["white-pilots-v9"],
    )
    app.include_router(
        white_pilots.ingest_router,
        prefix="/api/v1",
        tags=["white-pilots-v9"],
    )
    app.include_router(
        expansion.read_router,
        prefix="/api/v1",
        tags=["expansion-v10"],
    )
    app.include_router(
        expansion.mutation_router,
        prefix="/api/v1",
        tags=["expansion-v10"],
    )
    app.include_router(
        expansion.ingest_router,
        prefix="/api/v1",
        tags=["expansion-v10"],
    )

    protected = APIRouter(
        prefix="/api/v1",
        dependencies=[
            Depends(require_new_api_enabled),
            Depends(require_authenticated),
        ],
    )
    protected.include_router(health.protected_router, tags=["health"])
    dashboard_health = APIRouter(
        prefix="/api/v1",
        dependencies=[
            Depends(require_new_api_enabled),
            Depends(require_authenticated_or_dashboard_session),
        ],
    )
    dashboard_health.include_router(health.dashboard_router, tags=["health"])
    app.include_router(dashboard_health)
    protected.include_router(system.router, tags=["system"])
    protected.include_router(orchestrator.router, tags=["orchestrator"])

    @protected.get(
        "/openapi.json",
        include_in_schema=False,
        summary="Protected OpenAPI schema",
    )
    async def openapi_schema(request: Request) -> dict:
        return request.app.openapi()

    app.include_router(protected)
    return app


app = create_app()
