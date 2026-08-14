"""Phase 8 Telegram webhook, reports, alerts and Dashboard V3 snapshots."""
from __future__ import annotations

import hmac
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, Body, Depends, Header, Query, Request

from ubt_os.api.dependencies import (
    require_dashboard_session,
    require_dashboard_v3_enabled,
    require_orchestrator_v3_enabled,
    require_telegram_v2_enabled,
    require_trusted_origin,
)
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.api.pagination import decode_cursor, encode_cursor
from ubt_os.api.phase8_contracts import (
    AlertDecisionRequest,
    AlertPage,
    AlertResponse,
    Project360Response,
    ProjectListItem,
    ProjectPage,
    ReportPage,
    ReportResponse,
    ReportScheduleRequest,
    TelegramWebhookResponse,
    TodayResponse,
)
from ubt_os.api.today_contracts import (
    ProjectTodayResponse,
    TodayDecisionAuditBlock,
    TodayDecisionAuditContract,
    TodayEvidenceBlock,
    TodayEvidenceContract,
    TodayKpiBlock,
    TodayKpiContract,
    TodayKpiMoneyContract,
    TodayRecommendationBlock,
    TodayRecommendationContract,
    TodayRiskAlertContract,
    TodayRiskAlertsBlock,
    TodayUnavailableContract,
)
from ubt_os.core.today_read_model import TodayKpi
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.supabase_auth import AuthenticatedUser
from ubt_os.services.telegram_identity import TelegramIdentityUnavailable

_PHASE8_NAMESPACE = UUID("e115f883-091c-4c37-96f0-e4eb3d7d0d49")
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

telegram_router = APIRouter(
    dependencies=[Depends(require_telegram_v2_enabled)],
)
read_router = APIRouter(
    dependencies=[Depends(require_dashboard_v3_enabled)],
)
mutation_router = APIRouter(
    dependencies=[
        Depends(require_dashboard_v3_enabled),
        Depends(require_trusted_origin),
    ],
)


def _resource_id(
    kind: str,
    *,
    workspace_id: UUID,
    actor_id: str,
    idempotency_key: str,
) -> UUID:
    return uuid5(
        _PHASE8_NAMESPACE,
        f"{kind}\0{workspace_id}\0{actor_id}\0{idempotency_key}",
    )


async def _require_role(
    request: Request,
    user: AuthenticatedUser,
    workspace_id: UUID,
    *,
    write: bool,
) -> None:
    await request.app.state.domain_store.require_workspace_role(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
        write=write,
    )


def _normalize_alert(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "workspace_id": row.get("workspace_id"),
        "project_id": row.get("project_id"),
        "severity": row.get("severity"),
        "category": row.get("category"),
        "entity_type": row.get("entity_type"),
        "entity_id": row.get("entity_id"),
        "reason_code": row.get("reason_code"),
        "message": row.get("message"),
        "details": row.get("details") or {},
        "status": row.get("status"),
        "dedupe_key": row.get("dedupe_key"),
        "cause": row.get("cause") or row.get("message"),
        "recommended_action": (
            row.get("recommended_action")
            or "Review alert details and project policy"
        ),
        "version": row.get("version") or 1,
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at") or row.get("created_at"),
        "acknowledged_at": row.get("acknowledged_at"),
        "resolved_at": row.get("resolved_at"),
    }


async def _audited_mutation(
    *,
    request: Request,
    user: AuthenticatedUser,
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
        route=f"/api/v1/phase8/{operation_name}/users/{user.id}",
        key=key,
        payload=payload,
        operation=operation,
        event_type=f"phase8.{operation_name}",
        actor_id=user.id,
        trace_id=trace_id_for(request),
        resource_type=resource_type,
        resource_id=str(resource_id),
    )


@telegram_router.post(
    "/telegram/webhook",
    response_model=TelegramWebhookResponse,
    summary="Receive one secret-bound Telegram Bot API update",
)
async def telegram_webhook(
    request: Request,
    payload: Annotated[dict[str, Any], Body()],
    webhook_secret: Annotated[
        str | None,
        Header(alias="X-Telegram-Bot-Api-Secret-Token"),
    ] = None,
) -> TelegramWebhookResponse:
    expected = request.app.state.gateway_settings.telegram_bot.webhook_secret
    if (
        not webhook_secret
        or not expected
        or not hmac.compare_digest(webhook_secret, expected)
    ):
        raise ApiProblem(
            401,
            "telegram_webhook_unauthorized",
            "Telegram webhook authentication failed",
        )
    try:
        duplicate = await request.app.state.telegram_bot_service.handle_update(
            payload
        )
    except TelegramIdentityUnavailable:
        raise ApiProblem(
            503,
            "telegram_identity_unavailable",
            "Telegram identity service is unavailable",
        ) from None
    except ValueError as exc:
        raise ApiProblem(
            422,
            "telegram_update_invalid",
            str(exc),
        ) from None
    return TelegramWebhookResponse(duplicate=duplicate)


@read_router.get(
    "/workspaces/{workspace_id}/today",
    response_model=TodayResponse,
    summary="Read the canonical Today operational snapshot",
)
async def get_today(
    workspace_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> TodayResponse:
    await _require_role(request, user, workspace_id, write=False)
    snapshot = await request.app.state.phase8_store.today(
        workspace_id=workspace_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
    )
    return TodayResponse.model_validate(snapshot)


@read_router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/today",
    response_model=ProjectTodayResponse,
    dependencies=[Depends(require_orchestrator_v3_enabled)],
    summary="Read one project-scoped Today read model",
)
async def get_project_today(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ProjectTodayResponse:
    await _require_role(request, user, workspace_id, write=False)
    model = await request.app.state.phase8_store.project_today(
        workspace_id=workspace_id,
        project_id=project_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
    )
    recommendation = (
        TodayRecommendationContract(
            action_id=model.recommendation.action_id,
            workspace_id=model.recommendation.workspace_id,
            project_id=model.recommendation.project_id,
            action_type=model.recommendation.action_type,
            intent=model.recommendation.intent,
            status=model.recommendation.status,
            risk_score=model.recommendation.risk_score,
            policy_decision=model.recommendation.policy_decision,
            created_at=model.recommendation.created_at,
        )
        if model.recommendation is not None
        else None
    )
    recommendation_block = TodayRecommendationBlock(
        item=recommendation,
        unavailable=(
            TodayUnavailableContract(
                reason_code=model.recommendation_unavailable.reason_code,
            )
            if model.recommendation_unavailable is not None
            else None
        ),
    )
    risk_items = tuple(
        TodayRiskAlertContract(
            id=observation.alert_id,
            workspace_id=observation.alert.workspace_id,
            project_id=observation.alert.project_id,
            severity=observation.alert.severity.value,
            kind=observation.alert.kind.value,
            category=observation.alert.kind.value,
            message=observation.alert.reason,
            status=observation.status,
            uncertainty=observation.alert.uncertainty,
            occurred_at=observation.occurred_at,
        )
        for observation in model.risk_alerts
    )
    audit_items = tuple(
        TodayDecisionAuditContract(
            id=event.event_id,
            workspace_id=event.workspace_id,
            project_id=event.project_id,
            event_type=event.event_type,
            actor_type=event.actor_type,
            actor_id=event.actor_id,
            explanation=event.explanation,
            occurred_at=event.occurred_at,
        )
        for event in model.decision_audit
    )
    return ProjectTodayResponse(
        authorized=True,
        workspace_id=workspace_id,
        project_id=project_id,
        generated_at=datetime.now(UTC),
        recommendation=recommendation_block,
        risk_alerts=TodayRiskAlertsBlock(
            items=risk_items,
            unavailable=(
                TodayUnavailableContract(
                    reason_code=model.risk_alerts_unavailable.reason_code,
                )
                if model.risk_alerts_unavailable is not None
                else None
            ),
        ),
        decision_audit=TodayDecisionAuditBlock(
            items=audit_items,
            unavailable=(
                TodayUnavailableContract(
                    reason_code=model.decision_audit_unavailable.reason_code,
                )
                if model.decision_audit_unavailable is not None
                else None
            ),
        ),
        kpi=(
            TodayKpiBlock(
                item=TodayKpiContract.model_validate({
                    "state": model.kpi.status,
                    "workspace_id": model.kpi.workspace_id,
                    "project_id": model.kpi.project_id,
                    "period_start": model.kpi.period_start,
                    "period_end": model.kpi.period_end,
                    "timezone": model.kpi.timezone,
                    "metrics": model.kpi.metrics,
                    "money_by_currency": tuple(
                        TodayKpiMoneyContract(
                            currency=money.currency,
                            revenue_minor=money.revenue_minor,
                            cost_minor=money.cost_minor,
                            net_minor=money.net_minor,
                            scale=money.scale,
                            source_count=money.source_count,
                        )
                        for money in model.kpi.money_by_currency
                    ),
                    "captured_at": model.kpi.captured_at,
                    "latest_source_at": model.kpi.latest_source_at,
                    "freshness": model.kpi.freshness,
                    "completeness": model.kpi.completeness,
                    "missing_sources": model.kpi.missing_sources,
                    "unavailable_reasons": model.kpi.unavailable_reasons,
                })
            )
            if isinstance(model.kpi, TodayKpi)
            else TodayKpiBlock(unavailable=TodayUnavailableContract(reason_code=model.kpi.reason_code))
        ),
        evidence=(
            TodayEvidenceBlock(
                items=tuple(
                    TodayEvidenceContract(
                        evidence_id=item.evidence_id,
                        source_kind=item.source_kind,
                        source_id=item.source_id,
                        source_field=item.source_field,
                        workspace_id=item.workspace_id,
                        project_id=item.project_id,
                        provenance=item.provenance,
                        occurred_at=item.occurred_at,
                        captured_at=item.captured_at,
                        freshness=item.freshness,
                        completeness=item.completeness,
                        status=item.status,
                        reason=item.reason,
                    )
                    for item in model.evidence
                )
            )
            if isinstance(model.evidence, tuple)
            else TodayEvidenceBlock(
                unavailable=TodayUnavailableContract(reason_code=model.evidence.reason_code)
            )
        ),
    )


@read_router.get(
    "/workspaces/{workspace_id}/projects",
    response_model=ProjectPage,
    summary="List canonical projects for Dashboard V3",
)
async def list_projects(
    workspace_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> ProjectPage:
    await _require_role(request, user, workspace_id, write=False)
    rows = await request.app.state.phase8_store.list_projects(
        workspace_id=workspace_id,
        limit=limit,
        trace_id=trace_id_for(request),
    )
    return ProjectPage(
        items=[ProjectListItem.model_validate(row) for row in rows],
        next_cursor=None,
    )


@read_router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/overview",
    response_model=Project360Response,
    summary="Read the server-composed Project 360 snapshot",
)
async def get_project_360(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> Project360Response:
    await _require_role(request, user, workspace_id, write=False)
    snapshot = await request.app.state.phase8_store.project_360(
        workspace_id=workspace_id,
        project_id=project_id,
        auth_user_id=user.id,
        trace_id=trace_id_for(request),
    )
    return Project360Response.model_validate(snapshot)


@read_router.get(
    "/workspaces/{workspace_id}/alerts",
    response_model=AlertPage,
    summary="List understandable tenant-scoped alerts with cursor pagination",
)
async def list_alerts(
    workspace_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    project_id: UUID | None = None,
    status: Literal["open", "acknowledged", "resolved"] | None = None,
    cursor: Annotated[str | None, Query(max_length=500)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
) -> AlertPage:
    await _require_role(request, user, workspace_id, write=False)
    position = decode_cursor(cursor)
    rows = await request.app.state.phase8_store.list_alerts(
        workspace_id=workspace_id,
        project_id=project_id,
        status=status,
        cursor_created_at=position.created_at if position else None,
        cursor_id=position.resource_id if position else None,
        limit=limit + 1,
        trace_id=trace_id_for(request),
    )
    items = [
        AlertResponse.model_validate(_normalize_alert(row))
        for row in rows[:limit]
    ]
    next_cursor = None
    if len(rows) > limit and items:
        next_cursor = encode_cursor(items[-1].created_at, items[-1].id)
    return AlertPage(items=items, next_cursor=next_cursor)


async def _transition_alert(
    *,
    workspace_id: UUID,
    alert_id: UUID,
    body: AlertDecisionRequest,
    target_status: Literal["acknowledged", "resolved"],
    request: Request,
    key: str,
    user: AuthenticatedUser,
) -> AlertResponse:
    await _require_role(request, user, workspace_id, write=True)
    payload = {
        "workspace_id": str(workspace_id),
        "alert_id": str(alert_id),
        "expected_version": body.expected_version,
        "target_status": target_status,
    }

    async def execute() -> dict[str, Any]:
        row = await request.app.state.phase8_store.transition_alert(
            alert_id=alert_id,
            workspace_id=workspace_id,
            auth_user_id=user.id,
            expected_version=body.expected_version,
            target_status=target_status,
            trace_id=trace_id_for(request),
        )
        return AlertResponse.model_validate(
            _normalize_alert(row)
        ).model_dump(mode="json")

    result = await _audited_mutation(
        request=request,
        user=user,
        key=key,
        operation_name=f"alert-{target_status}",
        payload=payload,
        resource_type="alert",
        resource_id=alert_id,
        operation=execute,
    )
    return AlertResponse.model_validate(result)


@mutation_router.post(
    "/workspaces/{workspace_id}/alerts/{alert_id}/acknowledge",
    response_model=AlertResponse,
    summary="Acknowledge one alert with optimistic concurrency",
)
async def acknowledge_alert(
    workspace_id: UUID,
    alert_id: UUID,
    body: AlertDecisionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AlertResponse:
    return await _transition_alert(
        workspace_id=workspace_id,
        alert_id=alert_id,
        body=body,
        target_status="acknowledged",
        request=request,
        key=key,
        user=user,
    )


@mutation_router.post(
    "/workspaces/{workspace_id}/alerts/{alert_id}/resolve",
    response_model=AlertResponse,
    summary="Resolve one alert with optimistic concurrency",
)
async def resolve_alert(
    workspace_id: UUID,
    alert_id: UUID,
    body: AlertDecisionRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> AlertResponse:
    return await _transition_alert(
        workspace_id=workspace_id,
        alert_id=alert_id,
        body=body,
        target_status="resolved",
        request=request,
        key=key,
        user=user,
    )


@read_router.get(
    "/workspaces/{workspace_id}/reports",
    response_model=ReportPage,
    summary="List canonical reports with cursor pagination",
)
async def list_reports(
    workspace_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    project_id: UUID | None = None,
    cursor: Annotated[str | None, Query(max_length=500)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
) -> ReportPage:
    await _require_role(request, user, workspace_id, write=False)
    position = decode_cursor(cursor)
    rows = await request.app.state.phase8_store.list_reports(
        workspace_id=workspace_id,
        project_id=project_id,
        cursor_created_at=position.created_at if position else None,
        cursor_id=position.resource_id if position else None,
        limit=limit + 1,
        trace_id=trace_id_for(request),
    )
    items = [ReportResponse.model_validate(row) for row in rows[:limit]]
    next_cursor = None
    if len(rows) > limit and items:
        next_cursor = encode_cursor(items[-1].created_at, items[-1].id)
    return ReportPage(items=items, next_cursor=next_cursor)


@read_router.get(
    "/workspaces/{workspace_id}/reports/{report_id}",
    response_model=ReportResponse,
    summary="Read one canonical report",
)
async def get_report(
    workspace_id: UUID,
    report_id: UUID,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ReportResponse:
    await _require_role(request, user, workspace_id, write=False)
    row = await request.app.state.phase8_store.get_report(
        report_id=report_id,
        workspace_id=workspace_id,
        trace_id=trace_id_for(request),
    )
    return ReportResponse.model_validate(row)


@mutation_router.post(
    "/workspaces/{workspace_id}/reports",
    response_model=ReportResponse,
    summary="Schedule a durable daily, weekly or on-demand report",
)
async def schedule_report(
    workspace_id: UUID,
    body: ReportScheduleRequest,
    request: Request,
    key: IdempotencyKey,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> ReportResponse:
    await _require_role(request, user, workspace_id, write=True)
    report_id = _resource_id(
        "report",
        workspace_id=workspace_id,
        actor_id=user.id,
        idempotency_key=key,
    )
    job_id = _resource_id(
        "report-job",
        workspace_id=workspace_id,
        actor_id=user.id,
        idempotency_key=key,
    )
    payload = body.model_dump(mode="json")

    async def execute() -> dict[str, Any]:
        row = await request.app.state.phase8_store.schedule_report(
            report_id=report_id,
            job_id=job_id,
            delivery_id=None,
            workspace_id=workspace_id,
            project_id=body.project_id,
            auth_user_id=user.id,
            report_type=body.report_type,
            period_start=body.period_start,
            period_end=body.period_end,
            timezone=body.timezone,
            requested_channel="dashboard",
            idempotency_key=key,
            delivery={},
            trace_id=trace_id_for(request),
        )
        return ReportResponse.model_validate(row).model_dump(mode="json")

    result = await _audited_mutation(
        request=request,
        user=user,
        key=key,
        operation_name="report-schedule",
        payload=payload,
        resource_type="report",
        resource_id=report_id,
        operation=execute,
    )
    return ReportResponse.model_validate(result)
