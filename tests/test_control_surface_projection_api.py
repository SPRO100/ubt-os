"""Contract tests for the read-only control-surface projection endpoint.

The projection is the first canonical *read* the V4 screens can bind to, and
a read has its own failure mode: an empty view is indistinguishable from a
forbidden one unless the contract keeps them apart. These tests hold that
line, and hold the line that a listing never hands out the power to approve.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.money_contracts import Money
from ubt_os.api.control_surface_contracts import (
    AttributionSummaryEntry,
    CalendarEntry,
    ControlSurfaceCalendarResponse,
    ControlSurfaceMutationRequest,
    ControlSurfaceMutationResponse,
    ControlSurfaceFleetResponse,
    ControlSurfacePipelineResponse,
    ControlSurfaceProfitCenterResponse,
    ControlSurfaceProjectionResponse,
    ControlSurfaceReportsResponse,
    ControlSurfaceThreadResponse,
    FleetSummaryEntry,
    ProfitByCurrency,
    ProjectedAccount,
    ProjectedAction,
    ProjectedArtifact,
    ProjectedMessage,
    ProjectedReport,
)
from ubt_os.api.dependencies import require_dashboard_session
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.control_surfaces_core import (
    ControlSurfaceEngine,
    Identity,
    Lifecycle,
    Role,
    Surface,
    WorkspaceContext,
)
from ubt_os.core.reporting_core import ReportPeriod
from ubt_os.services.health import DependencyHealth
from ubt_os.services.supabase_auth import AuthenticatedUser

WORKSPACE = "11111111-1111-1111-1111-111111111111"


def _settings(**overrides: str) -> GatewaySettings:
    environ = {
        "SECURITY_STRICT_AUTH": "true",
        "NEW_API_ENABLED": "true",
        "AGENTS_API_TOKEN": "gateway-token",
        "CORS_ALLOW_ORIGINS": "https://app.example.com",
        "MAX_REQUEST_BODY_BYTES": "4096",
        "LEGACY_API_BASE_URL": "http://legacy.internal:8080",
    }
    environ.update(overrides)
    return GatewaySettings.from_env(environ)


class _EngineResolver:
    """Minimal server-side resolver over the repository engine.

    It stands in for the runtime adapter: it decides the caller's role and
    project scope itself and never takes them from the request, which is the
    property the endpoint depends on.
    """

    def __init__(self, engine: ControlSurfaceEngine, *, projects: frozenset[str], role: Role = Role.OWNER) -> None:
        self.engine = engine
        self.projects = projects
        self.role = role

    async def project(
        self, *, workspace_id: str, project_id: str, auth_user: Any, trace_id: str
    ) -> ControlSurfaceProjectionResponse:
        identity = Identity.server_principal(auth_user.id, self.role, self.projects)
        context = WorkspaceContext(workspace_id, project_id, None, 1)
        view = self.engine.projection(identity=identity, context=context)
        return ControlSurfaceProjectionResponse(
            authorized=view.authorized,
            trace_id=trace_id,
            workspace_id=workspace_id,
            project_id=project_id,
            paused=view.paused,
            state_is_durable=view.state_is_durable,
            awaiting_decision=tuple(
                ProjectedAction(
                    action_id=action.action_id,
                    action_type=action.action_type,
                    state=str(action.state),
                    risk=action.risk,
                    approval_required=action.approval_required,
                    revision_note=action.revision_note or None,
                    supersedes=action.supersedes,
                )
                for action in view.awaiting_decision
            ),
            settled=tuple(
                ProjectedAction(
                    action_id=action.action_id,
                    action_type=action.action_type,
                    state=str(action.state),
                    risk=action.risk,
                    approval_required=action.approval_required,
                )
                for action in view.settled
            ),
            permissions=view.permissions,
            error_code=view.error.code if view.error else None,
            error_message=view.error.message if view.error else None,
        )


def _client(resolver: Any | None = None) -> TestClient:
    app = create_app(
        _settings(),
        dependency_checker=lambda: DependencyHealth(supabase="ok", redis="ok"),
    )
    if resolver is not None:
        app.state.control_surface_resolver = resolver
    app.dependency_overrides[require_dashboard_session] = lambda: AuthenticatedUser(
        id="user-1", email="owner@example.com"
    )
    return TestClient(app)


def _headers() -> dict[str, str]:
    return {"Origin": "https://app.example.com"}


def _url(project: str = "project-a") -> str:
    return f"/api/v1/workspaces/{WORKSPACE}/control-surfaces/projection?project_id={project}"


def test_projection_without_a_resolver_denies_instead_of_looking_empty() -> None:
    """Repository-only mode must not answer a read with a reassuring blank."""
    with _client() as client:
        response = client.get(_url(), headers=_headers())

    assert response.status_code == 200
    body = response.json()
    assert body["authorized"] is False
    assert body["error_code"] == "control_surface_resolver_unavailable"
    assert body["awaiting_decision"] == []


def test_a_resolver_without_a_read_path_is_not_treated_as_one() -> None:
    """A mutation-only resolver must not be called for a projection."""

    class _MutationOnly:
        async def mutate(self, **_: Any) -> None:  # pragma: no cover - never called
            raise AssertionError("mutate must not serve a read")

    with _client(_MutationOnly()) as client:
        response = client.get(_url(), headers=_headers())

    assert response.json()["error_code"] == "control_surface_resolver_unavailable"


def test_projection_lists_what_is_waiting_for_a_decision() -> None:
    engine = ControlSurfaceEngine()
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({"project-a"}))
    context = WorkspaceContext(WORKSPACE, "project-a", None, 1)
    proposed = engine.dispatch(
        surface=Surface.BROWSER,
        identity=identity,
        context=context,
        command="action.propose",
        action_type="publication.publish",
        request_id="api-1",
    )
    assert proposed.action is not None

    resolver = _EngineResolver(engine, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        response = client.get(_url(), headers=_headers())

    body = response.json()
    assert body["authorized"] is True
    assert len(body["awaiting_decision"]) == 1
    entry = body["awaiting_decision"][0]
    assert entry["action_type"] == "publication.publish"
    assert entry["state"] == Lifecycle.PROPOSED.value
    assert entry["risk"] == "high"


def test_a_listing_never_hands_out_the_power_to_approve() -> None:
    """Seeing a queue must not confer the token that clears it."""
    engine = ControlSurfaceEngine()
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({"project-a"}))
    context = WorkspaceContext(WORKSPACE, "project-a", None, 1)
    proposed = engine.dispatch(
        surface=Surface.BROWSER,
        identity=identity,
        context=context,
        command="action.propose",
        action_type="publication.publish",
        request_id="api-2",
    )
    assert proposed.action is not None and proposed.action.confirmation_token

    resolver = _EngineResolver(engine, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        response = client.get(_url(), headers=_headers())

    assert proposed.action.confirmation_token not in response.text
    assert "confirmation_token" not in response.text


def test_a_project_outside_the_callers_scope_is_refused_not_emptied() -> None:
    engine = ControlSurfaceEngine()
    resolver = _EngineResolver(engine, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        response = client.get(_url("project-secret"), headers=_headers())

    body = response.json()
    assert body["authorized"] is False
    assert body["error_code"] == "not_authorized"
    assert body["awaiting_decision"] == []


def test_projection_reports_a_workspace_pause() -> None:
    engine = ControlSurfaceEngine()
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({"project-a"}))
    context = WorkspaceContext(WORKSPACE, "project-a", None, 1)
    proposed = engine.dispatch(
        surface=Surface.BROWSER,
        identity=identity,
        context=context,
        command="action.propose",
        action_type="orchestrator.pause",
        request_id="api-3",
    )
    assert proposed.action is not None
    engine.dispatch(
        surface=Surface.BROWSER,
        identity=identity,
        context=context,
        command="action.confirm",
        confirmation_token=proposed.action.confirmation_token,
        request_id="api-4",
    )

    resolver = _EngineResolver(engine, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        response = client.get(_url(), headers=_headers())

    assert response.json()["paused"] is True


def test_projection_admits_that_repository_state_is_not_durable() -> None:
    """A volatile view must not be presented as settled fact."""
    engine = ControlSurfaceEngine()
    resolver = _EngineResolver(engine, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        response = client.get(_url(), headers=_headers())

    assert response.json()["state_is_durable"] is False


def test_projection_requires_a_session() -> None:
    """Without the dashboard session the read must not answer at all."""
    app = create_app(
        _settings(),
        dependency_checker=lambda: DependencyHealth(supabase="ok", redis="ok"),
    )
    with TestClient(app) as client:
        response = client.get(_url(), headers=_headers())

    assert response.status_code in {401, 403}


def test_projection_answers_a_same_origin_read_with_no_origin_header() -> None:
    """A same-origin browser GET often carries no `Origin` header at all.

    The trusted-origin check is a CSRF guard for state-changing requests; a
    read-only GET must not depend on it, or every same-origin dashboard load
    fails closed with a false `untrusted_origin` before the session is even
    checked (ARL: control-surfaces reads 403'd in production with a valid
    session because the router applied the origin dependency to every route,
    reads included).
    """
    engine = ControlSurfaceEngine()
    resolver = _EngineResolver(engine, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        response = client.get(_url())  # deliberately no Origin header

    assert response.status_code == 200
    assert response.json()["authorized"] is True


def test_mutations_still_require_a_trusted_origin() -> None:
    """Unlike the reads, the mutation path is a CSRF-sensitive write."""
    with _client() as client:
        response = client.post(
            f"/api/v1/workspaces/{WORKSPACE}/control-surfaces/mutations",
            json={
                "workspace_id": WORKSPACE,
                "project_id": "project-a",
                "command": "action.propose",
                "action_type": "publication.publish",
                "request_id": "no-origin-1",
            },
        )  # deliberately no Origin header

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "untrusted_origin"


def test_projection_tells_the_screen_what_the_caller_may_decide() -> None:
    """An editor should not be offered an approval the server will refuse."""
    engine = ControlSurfaceEngine()
    resolver = _EngineResolver(engine, projects=frozenset({"project-a"}), role=Role.EDITOR)
    with _client(resolver) as client:
        body = client.get(_url(), headers=_headers()).json()

    by_capability = {entry["capability"]: entry for entry in body["permissions"]}
    # editors may prepare proposals but never make final decisions
    assert by_capability["publication.publish"]["available"] is False
    assert by_capability["publication.publish"]["reason"]

    owner_resolver = _EngineResolver(engine, projects=frozenset({"project-a"}), role=Role.OWNER)
    with _client(owner_resolver) as client:
        owner_body = client.get(_url(), headers=_headers()).json()
    owner_caps = {entry["capability"]: entry for entry in owner_body["permissions"]}
    assert owner_caps["publication.publish"]["available"] is True


def test_a_refused_projection_carries_no_permissions() -> None:
    """Being told what you could decide is itself something to withhold."""
    engine = ControlSurfaceEngine()
    resolver = _EngineResolver(engine, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        body = client.get(_url("project-secret"), headers=_headers()).json()

    assert body["authorized"] is False
    assert body["permissions"] == []


# --- reports -----------------------------------------------------------------


class _ReportResolver(_EngineResolver):
    async def reports(
        self, *, workspace_id: str, project_id: str, auth_user: Any, trace_id: str
    ) -> ControlSurfaceReportsResponse:
        identity = Identity.server_principal(auth_user.id, self.role, self.projects)
        context = WorkspaceContext(workspace_id, project_id, None, 1)
        view = self.engine.rendered_reports(identity=identity, context=context)
        return ControlSurfaceReportsResponse(
            authorized=view.authorized,
            trace_id=trace_id,
            workspace_id=workspace_id,
            project_id=project_id,
            items=tuple(
                ProjectedReport(
                    report_id=pair.report_id,
                    period=str(pair.concise.period),
                    framing=str(pair.concise.framing),
                    headline=pair.concise.headline,
                    lines=pair.concise.lines,
                    explained_lines=pair.explained.lines,
                    uncertainty=pair.concise.uncertainty,
                )
                for pair in view.items
            ),
            error_code=view.error.code if view.error else None,
            error_message=view.error.message if view.error else None,
        )


REPORTS_URL = f"/api/v1/workspaces/{WORKSPACE}/control-surfaces/reports"


def test_reports_without_a_resolver_deny_rather_than_look_empty() -> None:
    """"No reports produced" is a claim about the system, not about access."""
    with _client() as client:
        body = client.get(f"{REPORTS_URL}?project_id=project-a", headers=_headers()).json()

    assert body["authorized"] is False
    assert body["error_code"] == "control_surface_resolver_unavailable"
    assert body["items"] == []


def test_a_projection_only_resolver_does_not_serve_reports() -> None:
    engine = ControlSurfaceEngine()
    with _client(_EngineResolver(engine, projects=frozenset({"project-a"}))) as client:
        body = client.get(f"{REPORTS_URL}?project_id=project-a", headers=_headers()).json()

    assert body["error_code"] == "control_surface_resolver_unavailable"


def test_reports_carry_both_forms_of_every_entry() -> None:
    engine = ControlSurfaceEngine()
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({"project-a"}))
    context = WorkspaceContext(WORKSPACE, "project-a", None, 1)
    engine.dispatch(
        surface=Surface.BROWSER,
        identity=identity,
        context=context,
        command="report.request",
        report_period=ReportPeriod.DAILY,
        request_id="rep-api-1",
    )

    with _client(_ReportResolver(engine, projects=frozenset({"project-a"}))) as client:
        body = client.get(f"{REPORTS_URL}?project_id=project-a", headers=_headers()).json()

    assert body["authorized"] is True
    entry = body["items"][0]
    assert entry["headline"]
    assert entry["lines"] and entry["explained_lines"]
    assert len(entry["explained_lines"]) >= len(entry["lines"])


def test_reports_outside_the_callers_scope_are_refused() -> None:
    engine = ControlSurfaceEngine()
    with _client(_ReportResolver(engine, projects=frozenset({"project-a"}))) as client:
        body = client.get(f"{REPORTS_URL}?project_id=project-secret", headers=_headers()).json()

    assert body["authorized"] is False
    assert body["error_code"] == "not_authorized"
    assert body["items"] == []


# --- fleet ---------------------------------------------------------------------


class _FleetResolver(_EngineResolver):
    def __init__(self, engine, account_fleet, *, projects, role=Role.OWNER):
        super().__init__(engine, projects=projects, role=role)
        self.account_fleet = account_fleet

    async def fleet(
        self, *, workspace_id: str, project_id: str, cursor, limit, auth_user: Any, trace_id: str
    ) -> ControlSurfaceFleetResponse:
        from ubt_os.core.control_surfaces_core import fleet_view

        identity = Identity.server_principal(auth_user.id, self.role, self.projects)
        view = fleet_view(
            self.account_fleet,
            identity=identity,
            workspace_id=workspace_id,
            project_id=project_id,
            cursor=cursor,
            limit=limit,
        )
        return ControlSurfaceFleetResponse(
            authorized=view.authorized,
            trace_id=trace_id,
            workspace_id=workspace_id,
            project_id=project_id,
            accounts=tuple(
                ProjectedAccount(
                    account_id=account.account_id,
                    project_id=account.project_id,
                    health=str(account.health),
                    safety=str(account.safety),
                    publishable=account.publishable,
                    reasons=account.health_reasons,
                )
                for account in view.accounts
            ),
            summary=(
                FleetSummaryEntry(
                    total=view.summary.total,
                    publishable=view.summary.publishable,
                    needs_attention=view.summary.needs_attention,
                    warming=view.summary.warming,
                )
                if view.summary
                else None
            ),
            next_cursor=view.next_cursor,
            error_code=view.error.code if view.error else None,
            error_message=view.error.message if view.error else None,
        )


def _register_account(account_fleet, account_id, *, project="project-a"):
    from ubt_os.core.publication_core import AccountRecord

    account_fleet.register(
        AccountRecord(
            account_id=account_id,
            workspace_id=WORKSPACE,
            project_id=project,
            subproject_id=None,
            capabilities=frozenset({"publish"}),
        )
    )


FLEET_URL = f"/api/v1/workspaces/{WORKSPACE}/control-surfaces/fleet"


def test_fleet_without_a_resolver_denies_instead_of_an_empty_page() -> None:
    with _client() as client:
        body = client.get(f"{FLEET_URL}?project_id=project-a", headers=_headers()).json()

    assert body["authorized"] is False
    assert body["error_code"] == "control_surface_resolver_unavailable"
    assert body["accounts"] == []


def test_a_resolver_without_a_fleet_method_does_not_serve_one() -> None:
    engine = ControlSurfaceEngine()
    with _client(_EngineResolver(engine, projects=frozenset({"project-a"}))) as client:
        body = client.get(f"{FLEET_URL}?project_id=project-a", headers=_headers()).json()

    assert body["error_code"] == "control_surface_resolver_unavailable"


def test_fleet_returns_accounts_and_a_summary_over_the_whole_scope() -> None:
    from ubt_os.core.publication_core import AccountFleet

    account_fleet = AccountFleet()
    _register_account(account_fleet, "acc-1")
    _register_account(account_fleet, "acc-2")

    engine = ControlSurfaceEngine()
    resolver = _FleetResolver(engine, account_fleet, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        body = client.get(f"{FLEET_URL}?project_id=project-a", headers=_headers()).json()

    assert body["authorized"] is True
    assert len(body["accounts"]) == 2
    assert body["summary"]["total"] == 2


def test_fleet_outside_the_callers_scope_is_refused_not_emptied() -> None:
    from ubt_os.core.publication_core import AccountFleet

    account_fleet = AccountFleet()
    engine = ControlSurfaceEngine()
    resolver = _FleetResolver(engine, account_fleet, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        body = client.get(f"{FLEET_URL}?project_id=project-secret", headers=_headers()).json()

    assert body["authorized"] is False
    assert body["error_code"] == "not_authorized"


# --- content pipeline -----------------------------------------------------------


class _PipelineResolver(_EngineResolver):
    def __init__(self, engine, content_pipeline, *, projects, role=Role.OWNER):
        super().__init__(engine, projects=projects, role=role)
        self.content_pipeline = content_pipeline

    async def pipeline(
        self, *, workspace_id: str, project_id: str, limit: int, auth_user: Any, trace_id: str
    ) -> ControlSurfacePipelineResponse:
        from ubt_os.core.control_surfaces_core import content_pipeline_view

        identity = Identity.server_principal(auth_user.id, self.role, self.projects)
        view = content_pipeline_view(
            self.content_pipeline,
            identity=identity,
            workspace_id=workspace_id,
            project_id=project_id,
            limit=limit,
        )
        return ControlSurfacePipelineResponse(
            authorized=view.authorized,
            trace_id=trace_id,
            workspace_id=workspace_id,
            project_id=project_id,
            items=tuple(
                ProjectedArtifact(
                    artifact_id=item.artifact_id,
                    stage=str(item.stage),
                    moderation=str(item.moderation),
                    project_id=item.project_id,
                )
                for item in view.items
            ),
            by_stage=dict(view.by_stage),
            error_code=view.error.code if view.error else None,
            error_message=view.error.message if view.error else None,
        )


def _make_content_pipeline():
    from ubt_os.core.content_production_core import (
        ContentProductionPipeline,
        DeterministicTextProvider,
        DeterministicVideoProvider,
        DeterministicStringProvider,
        FakeProviderRegistry,
        InMemoryContentStorage,
    )

    return ContentProductionPipeline(
        FakeProviderRegistry(
            text=DeterministicTextProvider(),
            video=DeterministicVideoProvider(),
            image=DeterministicStringProvider("image"),
            tts=DeterministicStringProvider("tts"),
            caption=DeterministicStringProvider("caption"),
            storage=InMemoryContentStorage(),
        )
    )


def _make_blueprint():
    from ubt_os.core.content_production_core import Claim, ContentBlueprint

    return ContentBlueprint(
        blueprint_id="bp-1",
        workspace_id=WORKSPACE,
        project_id="project-a",
        subproject_id="sub-a",
        title="A safe campaign",
        brief="Explain the verified product benefit in a concise, useful way.",
        claims=(Claim("The product reduces setup time", ("evidence-1",)),),
        platform="short-video",
        account_ids=("account-a",),
    )


PIPELINE_URL = f"/api/v1/workspaces/{WORKSPACE}/control-surfaces/pipeline"


def test_pipeline_without_a_resolver_denies_instead_of_an_empty_page() -> None:
    with _client() as client:
        body = client.get(f"{PIPELINE_URL}?project_id=project-a", headers=_headers()).json()

    assert body["authorized"] is False
    assert body["error_code"] == "control_surface_resolver_unavailable"
    assert body["items"] == []


def test_a_resolver_without_a_pipeline_method_does_not_serve_one() -> None:
    engine = ControlSurfaceEngine()
    with _client(_EngineResolver(engine, projects=frozenset({"project-a"}))) as client:
        body = client.get(f"{PIPELINE_URL}?project_id=project-a", headers=_headers()).json()

    assert body["error_code"] == "control_surface_resolver_unavailable"


def test_pipeline_returns_artifacts_and_stage_counts() -> None:
    content_pipeline = _make_content_pipeline()
    content_pipeline.produce(_make_blueprint(), idempotency_key="job-1")

    engine = ControlSurfaceEngine()
    resolver = _PipelineResolver(engine, content_pipeline, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        body = client.get(f"{PIPELINE_URL}?project_id=project-a", headers=_headers()).json()

    assert body["authorized"] is True
    assert len(body["items"]) > 0
    assert sum(body["by_stage"].values()) == len(body["items"])


def test_pipeline_outside_the_callers_scope_is_refused() -> None:
    content_pipeline = _make_content_pipeline()
    engine = ControlSurfaceEngine()
    resolver = _PipelineResolver(engine, content_pipeline, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        body = client.get(f"{PIPELINE_URL}?project_id=project-secret", headers=_headers()).json()

    assert body["authorized"] is False
    assert body["error_code"] == "not_authorized"


# --- calendar ----------------------------------------------------------------


class _CalendarResolver(_EngineResolver):
    def __init__(self, engine, calendar_core, publications, content_pipeline, *, projects, role=Role.OWNER):
        super().__init__(engine, projects=projects, role=role)
        self.calendar_core = calendar_core
        self.publications = publications
        self.content_pipeline = content_pipeline

    async def calendar(
        self, *, workspace_id: str, project_id: str, limit: int, auth_user: Any, trace_id: str
    ) -> ControlSurfaceCalendarResponse:
        from ubt_os.core.control_surfaces_core import calendar_view

        identity = Identity.server_principal(auth_user.id, self.role, self.projects)
        view = calendar_view(
            self.calendar_core,
            self.publications,
            self.content_pipeline,
            identity=identity,
            workspace_id=workspace_id,
            project_id=project_id,
            limit=limit,
        )
        return ControlSurfaceCalendarResponse(
            authorized=view.authorized,
            trace_id=trace_id,
            workspace_id=workspace_id,
            project_id=project_id,
            slots=tuple(
                CalendarEntry(
                    slot_id=item.slot_id,
                    publication_id=item.publication_id,
                    account_id=item.account_id,
                    scheduled_at=item.scheduled_for.isoformat(),
                    state=item.state,
                    platform=item.platform,
                    artifact_id=item.artifact_id,
                )
                for item in view.items
            ),
            error_code=view.error.code if view.error else None,
            error_message=view.error.message if view.error else None,
        )


def _make_scheduled_calendar():
    import hashlib
    from datetime import UTC as _UTC, datetime as _datetime

    from ubt_os.core.content_production_core import ContentArtifact, LineageStage
    from ubt_os.core.publication_core import (
        AccountFleet,
        AccountRecord,
        CalendarCore,
        CalendarPolicy,
        CorePublicationRegistry,
        FakePublicationAdapter,
        PublicationCore,
        PublicationRequest,
    )

    fleet = AccountFleet()
    fleet.register(
        AccountRecord(
            account_id="account-1",
            workspace_id=WORKSPACE,
            project_id="project-a",
            subproject_id=None,
            capabilities=frozenset({"publish", "schedule"}),
        )
    )
    registry = CorePublicationRegistry()
    registry.register(FakePublicationAdapter())
    calendar = CalendarCore()
    core = PublicationCore(fleet=fleet, calendar=calendar, adapters=registry)
    request = PublicationRequest(
        publication_id="publication-1",
        workspace_id=WORKSPACE,
        project_id="project-a",
        subproject_id=None,
        account_id="account-1",
        content_ref="artifact-1",
        adapter_key="fake",
        idempotency_key="job-1",
    )
    core.create_draft(request)
    core.schedule(
        request.publication_id,
        workspace_id=WORKSPACE,
        project_id="project-a",
        subproject_id=None,
        desired_for=_datetime(2026, 8, 7, 12, 0, tzinfo=_UTC),
        policy=CalendarPolicy(daily_cap=5),
    )

    content_pipeline = _make_content_pipeline()
    content_pipeline.artifacts["artifact-1"] = ContentArtifact(
        artifact_id="artifact-1",
        stage=LineageStage.MASTER,
        parent_id=None,
        workspace_id=WORKSPACE,
        project_id="project-a",
        subproject_id="sub-a",
        content_hash=hashlib.sha256(b"payload").hexdigest(),
        payload="payload",
        claims=(),
        provenance=(),
        platform="tiktok",
    )
    return calendar, core, content_pipeline


CALENDAR_URL = f"/api/v1/workspaces/{WORKSPACE}/control-surfaces/calendar"


def test_calendar_without_a_resolver_denies_instead_of_an_empty_page() -> None:
    with _client() as client:
        body = client.get(f"{CALENDAR_URL}?project_id=project-a", headers=_headers()).json()

    assert body["authorized"] is False
    assert body["error_code"] == "control_surface_resolver_unavailable"
    assert body["slots"] == []


def test_a_resolver_without_a_calendar_method_does_not_serve_one() -> None:
    engine = ControlSurfaceEngine()
    with _client(_EngineResolver(engine, projects=frozenset({"project-a"}))) as client:
        body = client.get(f"{CALENDAR_URL}?project_id=project-a", headers=_headers()).json()

    assert body["error_code"] == "control_surface_resolver_unavailable"


def test_calendar_returns_joined_platform_artifact_and_state() -> None:
    calendar, publications, content_pipeline = _make_scheduled_calendar()
    engine = ControlSurfaceEngine()
    resolver = _CalendarResolver(engine, calendar, publications, content_pipeline, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        body = client.get(f"{CALENDAR_URL}?project_id=project-a", headers=_headers()).json()

    assert body["authorized"] is True
    assert len(body["slots"]) == 1
    slot = body["slots"][0]
    assert slot["account_id"] == "account-1"
    assert slot["platform"] == "tiktok"
    assert slot["artifact_id"] == "artifact-1"
    assert slot["state"] == "scheduled"


def test_calendar_outside_the_callers_scope_is_refused() -> None:
    calendar, publications, content_pipeline = _make_scheduled_calendar()
    engine = ControlSurfaceEngine()
    resolver = _CalendarResolver(engine, calendar, publications, content_pipeline, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        body = client.get(f"{CALENDAR_URL}?project_id=project-secret", headers=_headers()).json()

    assert body["authorized"] is False
    assert body["error_code"] == "not_authorized"


# --- thread (Strategy Lab / Project Thread) -----------------------------------


class _ThreadResolver(_EngineResolver):
    async def thread(
        self, *, workspace_id: str, kind: str, project_id: str | None, auth_user: Any, trace_id: str
    ) -> ControlSurfaceThreadResponse:
        from ubt_os.core.control_surfaces_core import ThreadKind

        identity = Identity.server_principal(auth_user.id, self.role, self.projects)
        try:
            thread_kind = ThreadKind(kind)
        except ValueError:
            return ControlSurfaceThreadResponse(
                authorized=False, trace_id=trace_id, workspace_id=workspace_id, kind=kind, project_id=project_id,
                error_code="invalid_kind", error_message="unrecognized thread kind",
            )
        view = self.engine.thread_messages_view(
            identity=identity, kind=thread_kind, workspace_id=workspace_id, project_id=project_id
        )
        return ControlSurfaceThreadResponse(
            authorized=view.authorized,
            trace_id=trace_id,
            workspace_id=workspace_id,
            kind=kind,
            project_id=project_id,
            messages=tuple(
                ProjectedMessage(sequence=m.sequence, author=m.author, text=m.text, occurred_at=m.occurred_at.isoformat())
                for m in view.messages
            ),
            error_code=view.error.code if view.error else None,
            error_message=view.error.message if view.error else None,
        )

    async def post_thread_message(self, *, body: Any, auth_user: Any, trace_id: str) -> ControlSurfaceThreadResponse:
        from datetime import UTC, datetime

        from ubt_os.core.control_surfaces_core import ThreadKind

        identity = Identity.server_principal(auth_user.id, self.role, self.projects)
        try:
            thread_kind = ThreadKind(body.kind)
        except ValueError:
            return ControlSurfaceThreadResponse(
                authorized=False, trace_id=trace_id, workspace_id=body.workspace_id, kind=body.kind, project_id=body.project_id,
                error_code="invalid_kind", error_message="unrecognized thread kind",
            )
        view = self.engine.post_thread_message(
            identity=identity,
            kind=thread_kind,
            workspace_id=body.workspace_id,
            project_id=body.project_id,
            text=body.text,
            request_id=body.idempotency_key,
            occurred_at=datetime.now(UTC),
        )
        return ControlSurfaceThreadResponse(
            authorized=view.authorized,
            trace_id=trace_id,
            workspace_id=body.workspace_id,
            kind=body.kind,
            project_id=body.project_id,
            messages=tuple(
                ProjectedMessage(sequence=m.sequence, author=m.author, text=m.text, occurred_at=m.occurred_at.isoformat())
                for m in view.messages
            ),
            error_code=view.error.code if view.error else None,
            error_message=view.error.message if view.error else None,
        )


THREAD_URL = f"/api/v1/workspaces/{WORKSPACE}/control-surfaces/thread"
THREAD_MESSAGES_URL = f"/api/v1/workspaces/{WORKSPACE}/control-surfaces/thread/messages"


def test_thread_without_a_resolver_denies_instead_of_an_empty_log() -> None:
    with _client() as client:
        body = client.get(f"{THREAD_URL}?kind=strategy_lab", headers=_headers()).json()

    assert body["authorized"] is False
    assert body["error_code"] == "control_surface_resolver_unavailable"
    assert body["messages"] == []


def test_posting_a_strategy_lab_message_and_reading_it_back() -> None:
    engine = ControlSurfaceEngine()
    resolver = _ThreadResolver(engine, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        post_body = client.post(
            THREAD_MESSAGES_URL,
            headers=_headers(),
            json={
                "workspace_id": WORKSPACE,
                "kind": "strategy_lab",
                "text": "What should we try next?",
                "idempotency_key": "msg-request-1",
                "trace_id": "trace-1",
            },
        ).json()
        assert post_body["authorized"] is True
        assert len(post_body["messages"]) == 1
        assert post_body["messages"][0]["author"] == "user"

        read_body = client.get(f"{THREAD_URL}?kind=strategy_lab", headers=_headers()).json()
        assert read_body["authorized"] is True
        assert [m["text"] for m in read_body["messages"]] == ["What should we try next?"]


def test_a_strategy_lab_message_never_appears_in_the_project_thread() -> None:
    engine = ControlSurfaceEngine()
    resolver = _ThreadResolver(engine, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        client.post(
            THREAD_MESSAGES_URL,
            headers=_headers(),
            json={
                "workspace_id": WORKSPACE,
                "kind": "strategy_lab",
                "text": "lab-only message",
                "idempotency_key": "msg-request-1",
                "trace_id": "trace-1",
            },
        )
        project_body = client.get(
            f"{THREAD_URL}?kind=project_thread&project_id=project-a", headers=_headers()
        ).json()
        assert project_body["messages"] == []


def test_thread_message_request_body_context_mismatch_is_refused() -> None:
    with _client() as client:
        body = client.post(
            THREAD_MESSAGES_URL,
            headers=_headers(),
            json={
                "workspace_id": "22222222-2222-4222-8222-222222222222",
                "kind": "strategy_lab",
                "text": "hello",
                "idempotency_key": "msg-request-1",
                "trace_id": "trace-1",
            },
        ).json()
    assert body["authorized"] is False
    assert body["error_code"] == "context_mismatch"


# --- profit center ---------------------------------------------------------------


class _ProfitCenterResolver(_EngineResolver):
    def __init__(self, engine, economics_ledger, attribution_ledger, *, projects, role=Role.OWNER):
        super().__init__(engine, projects=projects, role=role)
        self.economics_ledger = economics_ledger
        self.attribution_ledger = attribution_ledger

    async def profit_center(
        self, *, workspace_id: str, project_id: str, auth_user: Any, trace_id: str
    ) -> ControlSurfaceProfitCenterResponse:
        from ubt_os.core.control_surfaces_core import profit_center_view

        identity = Identity.server_principal(auth_user.id, self.role, self.projects)
        view = profit_center_view(
            economics_ledger=self.economics_ledger,
            attribution_ledger=self.attribution_ledger,
            identity=identity,
            workspace_id=workspace_id,
            project_id=project_id,
        )
        return ControlSurfaceProfitCenterResponse(
            authorized=view.authorized,
            trace_id=trace_id,
            workspace_id=workspace_id,
            project_id=project_id,
            profit_by_currency=tuple(
                ProfitByCurrency(currency=item.currency, revenue=item.revenue, cost=item.cost, profit=item.profit)
                for item in view.profit_by_currency
            ),
            attribution=(
                AttributionSummaryEntry(
                    conversions=view.attribution.conversions,
                    unattributed=view.attribution.unattributed,
                    coverage=view.attribution.coverage,
                )
                if view.attribution
                else None
            ),
            error_code=view.error.code if view.error else None,
            error_message=view.error.message if view.error else None,
        )


def _make_economics_ledger():
    from ubt_os.core.attribution_economics_core import EconomicsLedger, EconomicsEvent

    ledger = EconomicsLedger()
    ledger.append(
        EconomicsEvent(
            "rev-1", "project-a", datetime.now(UTC), Money(amount=500, scale=0, currency="USD"), "revenue",
            workspace_id=WORKSPACE, market_id="m1", campaign_id="c1", source_id="s1", offer_id="o1",
        )
    )
    return ledger


def _make_attribution_ledger():
    from ubt_os.core.attribution_economics_core import AttributionLedger

    return AttributionLedger(signing_key=b"test-signing-key-at-least-32-bytes!")


PROFIT_CENTER_URL = f"/api/v1/workspaces/{WORKSPACE}/control-surfaces/profit-center"


def test_profit_center_without_a_resolver_denies_instead_of_an_empty_page() -> None:
    with _client() as client:
        body = client.get(f"{PROFIT_CENTER_URL}?project_id=project-a", headers=_headers()).json()

    assert body["authorized"] is False
    assert body["error_code"] == "control_surface_resolver_unavailable"
    assert body["profit_by_currency"] == []


def test_a_resolver_without_a_profit_center_method_does_not_serve_one() -> None:
    engine = ControlSurfaceEngine()
    with _client(_EngineResolver(engine, projects=frozenset({"project-a"}))) as client:
        body = client.get(f"{PROFIT_CENTER_URL}?project_id=project-a", headers=_headers()).json()

    assert body["error_code"] == "control_surface_resolver_unavailable"


def test_profit_center_returns_revenue_by_currency_and_coverage() -> None:
    engine = ControlSurfaceEngine()
    resolver = _ProfitCenterResolver(
        engine, _make_economics_ledger(), _make_attribution_ledger(), projects=frozenset({"project-a"})
    )
    with _client(resolver) as client:
        body = client.get(f"{PROFIT_CENTER_URL}?project_id=project-a", headers=_headers()).json()

    assert body["authorized"] is True
    assert body["profit_by_currency"][0]["revenue"]["amount"] == 500
    assert body["attribution"]["coverage"] is None


def test_profit_center_outside_the_callers_scope_is_refused() -> None:
    engine = ControlSurfaceEngine()
    resolver = _ProfitCenterResolver(
        engine, _make_economics_ledger(), _make_attribution_ledger(), projects=frozenset({"project-a"})
    )
    with _client(resolver) as client:
        body = client.get(f"{PROFIT_CENTER_URL}?project_id=project-secret", headers=_headers()).json()

    assert body["authorized"] is False
    assert body["error_code"] == "not_authorized"


# --- mutations: the full HTTP path, not just engine.mutate() in isolation -----


class _MutationResolver(_EngineResolver):
    """A realistic resolver: delegates straight to engine.mutate().

    This is what closed the gap that let the decision flow ship broken —
    every other test exercised either the HTTP layer with a resolver that
    never implemented `mutate`, or `engine.mutate()` directly with no HTTP
    layer in front of it. Neither ever proved the two sides fit together.
    """

    async def mutate(self, *, body: ControlSurfaceMutationRequest, auth_user: Any, trace_id: str) -> ControlSurfaceMutationResponse:
        identity = Identity.server_principal(auth_user.id, self.role, self.projects)
        context = WorkspaceContext(body.workspace_id, body.project_id, None, 1)
        result = self.engine.mutate(body, surface=Surface.BROWSER, identity=identity, context=context)
        return ControlSurfaceMutationResponse(
            state=str(result.lifecycle),
            trace_id=trace_id,
            idempotent=False,
            error_code=result.error.code if result.error else None,
            error_message=result.error.message if result.error else None,
        )


MUTATIONS_URL = f"/api/v1/workspaces/{WORKSPACE}/control-surfaces/mutations"


def test_approving_through_the_full_http_path_names_the_proposal_by_id() -> None:
    """This is the exact shape V4Root sends: an id in the payload, no token.

    It is also the test that would have caught the mutate() gap: every
    other decision test in this codebase either calls engine.mutate()
    directly, or exercises the HTTP layer against a resolver that never
    implements mutate at all.
    """
    engine = ControlSurfaceEngine()
    identity = Identity.server_principal("user-1", Role.OWNER, frozenset({"project-a"}))
    context = WorkspaceContext(WORKSPACE, "project-a", None, 1)
    proposed = engine.dispatch(
        surface=Surface.BROWSER, identity=identity, context=context,
        command="action.propose", action_type="report.preview", request_id="http-mutate-1",
    )
    assert proposed.action is not None

    resolver = _MutationResolver(engine, projects=frozenset({"project-a"}))
    with _client(resolver) as client:
        response = client.post(
            MUTATIONS_URL,
            headers=_headers(),
            json={
                "workspace_id": WORKSPACE,
                "project_id": "project-a",
                "command": "action.confirm",
                "idempotency_key": "http-approve-key-1",
                "trace_id": "trace-http-1",
                "payload": {"action_id": proposed.action.action_id},
            },
        )

    body = response.json()
    assert body["state"] == "approved"
    assert body["error_code"] is None
