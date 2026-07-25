"""Closed read-only data contracts for the dashboard BFF."""
from __future__ import annotations

import re
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, Request

from ubt_os.api.contracts import (
    DashboardCountMetric,
    DashboardCountResponse,
    DashboardRowsResponse,
    DashboardRowsView,
    DashboardSumMetric,
    DashboardSumResponse,
)
from ubt_os.api.dependencies import (
    require_dashboard_bff_enabled,
    require_dashboard_session,
)
from ubt_os.api.errors import ApiProblem, trace_id_for
from ubt_os.services.supabase_auth import AuthenticatedUser
from ubt_os.services.supabase_data import QueryParams

router = APIRouter(
    dependencies=[Depends(require_dashboard_bff_enabled)],
)

_IDENTIFIER = re.compile(r"^[A-Za-z0-9_.:-]{1,200}$")

COUNT_SPECS: Final[
    dict[DashboardCountMetric, tuple[str, QueryParams]]
] = {
    DashboardCountMetric.ACCOUNTS: ("accounts", []),
    DashboardCountMetric.VIDEOS: ("videos", []),
    DashboardCountMetric.REVENUE_EVENTS: ("revenue_events", []),
    DashboardCountMetric.KB_CURRENT: (
        "kb_entries",
        [("is_current", "eq.true")],
    ),
    DashboardCountMetric.STRATEGY_BRIEFS: ("strategy_briefs", []),
    DashboardCountMetric.ACCOUNTS_TIKTOK: (
        "accounts",
        [("platform", "eq.tiktok")],
    ),
    DashboardCountMetric.ACCOUNTS_FACEBOOK: (
        "accounts",
        [("platform", "eq.facebook")],
    ),
    DashboardCountMetric.ACCOUNTS_INSTAGRAM: (
        "accounts",
        [("platform", "eq.instagram")],
    ),
    DashboardCountMetric.ACCOUNTS_PINTEREST: (
        "accounts",
        [("platform", "eq.pinterest")],
    ),
    DashboardCountMetric.VIDEOS_ORIGINAL: (
        "videos",
        [("parent_video_id", "is.null")],
    ),
}

ROW_SPECS: Final[
    dict[DashboardRowsView, tuple[str, QueryParams]]
] = {
    DashboardRowsView.KB_CURRENT_CATALOG: (
        "kb_entries",
        [
            (
                "select",
                "entry_key,title,category,vertical,tags,version,"
                "changed_by,created_at",
            ),
            ("is_current", "eq.true"),
            ("order", "category.asc,entry_key.asc"),
            ("limit", "200"),
        ],
    ),
    DashboardRowsView.VIDEOS_ORIGINAL_RECENT: (
        "videos",
        [
            (
                "select",
                "id,status,storage_url,duration_sec,created_at,"
                "content_plan_id,account_id",
            ),
            ("parent_video_id", "is.null"),
            ("order", "created_at.desc"),
            ("limit", "60"),
        ],
    ),
    DashboardRowsView.CONTENT_PLANS_RECENT: (
        "content_plans",
        [
            ("select", "id,title,vertical,format"),
            ("order", "created_at.desc"),
            ("limit", "200"),
        ],
    ),
    DashboardRowsView.ACCOUNTS_PROJECT_MAP: (
        "accounts",
        [("select", "id,platform,project_id")],
    ),
    DashboardRowsView.PROJECT_OPTIONS: (
        "vertical_configs",
        [("select", "id,name"), ("order", "name.asc")],
    ),
    DashboardRowsView.PROJECTS: (
        "vertical_configs",
        [
            ("select", "id,name,category,config_yaml"),
            ("order", "created_at.asc"),
        ],
    ),
    DashboardRowsView.PLATFORM_ENGAGEMENT: (
        "v_platform_engagement",
        [("select", "*"), ("order", "total_impressions.desc")],
    ),
    DashboardRowsView.POST_METRICS_RECENT: (
        "v_post_metrics_latest",
        [
            ("select", "*"),
            ("order", "fetched_at.desc"),
            ("limit", "20"),
        ],
    ),
    DashboardRowsView.REVENUE_NET: (
        "revenue_events",
        [("select", "net_amount"), ("limit", "10000")],
    ),
    DashboardRowsView.ACCOUNTS_RECENT: (
        "accounts",
        [
            (
                "select",
                "id,platform,status,proxy,publer_profile_id,project_id,"
                "account_type,warming_day,warming_phase,created_at",
            ),
            ("order", "created_at.desc"),
            ("limit", "50"),
        ],
    ),
}

ROW_FIELDS: Final[dict[DashboardRowsView, tuple[str, ...]]] = {
    DashboardRowsView.KB_CURRENT_CATALOG: (
        "entry_key",
        "title",
        "category",
        "vertical",
        "tags",
        "version",
        "changed_by",
        "created_at",
    ),
    DashboardRowsView.VIDEOS_ORIGINAL_RECENT: (
        "id",
        "status",
        "storage_url",
        "duration_sec",
        "created_at",
        "content_plan_id",
        "account_id",
    ),
    DashboardRowsView.CONTENT_PLANS_RECENT: (
        "id",
        "title",
        "vertical",
        "format",
    ),
    DashboardRowsView.ACCOUNTS_PROJECT_MAP: (
        "id",
        "platform",
        "project_id",
    ),
    DashboardRowsView.PROJECT_OPTIONS: ("id", "name"),
    DashboardRowsView.PROJECTS: (
        "id",
        "name",
        "category",
        "config_yaml",
    ),
    DashboardRowsView.ACCOUNTS_BY_PROJECT: ("id", "platform", "status"),
    DashboardRowsView.VIDEOS_BY_ACCOUNTS: (
        "id",
        "status",
        "storage_url",
        "duration_sec",
        "account_id",
        "parent_video_id",
        "expires_at",
        "created_at",
    ),
    DashboardRowsView.KB_BY_VERTICAL: (
        "entry_key",
        "title",
        "category",
        "vertical",
    ),
    DashboardRowsView.KB_RECENT: (
        "entry_key",
        "title",
        "category",
        "vertical",
    ),
    DashboardRowsView.CHAT_BY_PROJECT: (
        "role",
        "content",
        "created_at",
    ),
    DashboardRowsView.PLATFORM_ENGAGEMENT: (
        "platform",
        "posts_tracked",
        "total_impressions",
        "total_reach",
        "total_views",
        "total_likes",
        "total_comments",
        "total_shares",
        "avg_engagement_rate",
    ),
    DashboardRowsView.POST_METRICS_RECENT: (
        "id",
        "publication_id",
        "direct_job_id",
        "account_id",
        "platform",
        "platform_post_id",
        "impressions",
        "reach",
        "views",
        "likes",
        "comments",
        "shares",
        "saves",
        "engagement_rate",
        "fetched_at",
    ),
    DashboardRowsView.REVENUE_NET: ("net_amount",),
    DashboardRowsView.ACCOUNTS_RECENT: (
        "id",
        "platform",
        "status",
        "proxy",
        "publer_profile_id",
        "project_id",
        "account_type",
        "warming_day",
        "warming_phase",
        "created_at",
    ),
}


def _invalid_query() -> ApiProblem:
    return ApiProblem(
        422,
        "dashboard_data_query_invalid",
        "Dashboard data query is invalid",
    )


def _validated_identifier(value: str | None) -> str:
    if value is None or _IDENTIFIER.fullmatch(value) is None:
        raise _invalid_query()
    return value


def _row_spec(
    view: DashboardRowsView,
    *,
    project_id: str | None,
    vertical: str | None,
    account_ids: list[str] | None,
) -> tuple[str, QueryParams]:
    supplied = {
        "project_id": project_id is not None,
        "vertical": vertical is not None,
        "account_ids": bool(account_ids),
    }
    if view in ROW_SPECS:
        if any(supplied.values()):
            raise _invalid_query()
        return ROW_SPECS[view]

    if view is DashboardRowsView.ACCOUNTS_BY_PROJECT:
        if supplied != {
            "project_id": True,
            "vertical": False,
            "account_ids": False,
        }:
            raise _invalid_query()
        identifier = _validated_identifier(project_id)
        return (
            "accounts",
            [
                ("select", "id,platform,status"),
                ("project_id", f"eq.{identifier}"),
                ("order", "created_at.asc"),
            ],
        )

    if view is DashboardRowsView.VIDEOS_BY_ACCOUNTS:
        if supplied != {
            "project_id": False,
            "vertical": False,
            "account_ids": True,
        }:
            raise _invalid_query()
        identifiers = account_ids or []
        if (
            not 1 <= len(identifiers) <= 200
            or len(set(identifiers)) != len(identifiers)
        ):
            raise _invalid_query()
        validated = [_validated_identifier(value) for value in identifiers]
        in_filter = ",".join(f'"{identifier}"' for identifier in validated)
        return (
            "videos",
            [
                (
                    "select",
                    "id,status,storage_url,duration_sec,account_id,"
                    "parent_video_id,expires_at,created_at",
                ),
                ("account_id", f"in.({in_filter})"),
                ("order", "created_at.desc"),
                ("limit", "200"),
            ],
        )

    if view is DashboardRowsView.KB_BY_VERTICAL:
        if supplied != {
            "project_id": False,
            "vertical": True,
            "account_ids": False,
        }:
            raise _invalid_query()
        identifier = _validated_identifier(vertical)
        return (
            "kb_entries",
            [
                ("select", "entry_key,title,category,vertical"),
                ("is_current", "eq.true"),
                ("vertical", f"eq.{identifier}"),
                ("order", "category.asc,entry_key.asc"),
                ("limit", "100"),
            ],
        )

    if view is DashboardRowsView.KB_RECENT:
        if any(supplied.values()):
            raise _invalid_query()
        return (
            "kb_entries",
            [
                ("select", "entry_key,title,category,vertical"),
                ("is_current", "eq.true"),
                ("order", "created_at.desc"),
                ("limit", "30"),
            ],
        )

    if view is DashboardRowsView.CHAT_BY_PROJECT:
        if supplied != {
            "project_id": True,
            "vertical": False,
            "account_ids": False,
        }:
            raise _invalid_query()
        identifier = _validated_identifier(project_id)
        return (
            "chat_messages",
            [
                ("select", "role,content,created_at"),
                ("vertical_id", f"eq.{identifier}"),
                ("order", "created_at.asc"),
                ("limit", "30"),
            ],
        )

    raise _invalid_query()


@router.get(
    "/counts/{metric}",
    response_model=DashboardCountResponse,
    summary="Read one allowlisted dashboard count",
)
async def dashboard_count(
    metric: DashboardCountMetric,
    request: Request,
    _user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DashboardCountResponse:
    table, params = COUNT_SPECS[metric]
    count = await request.app.state.supabase_data_client.count(
        table,
        params,
        trace_id=trace_id_for(request),
    )
    return DashboardCountResponse(count=count)


@router.get(
    "/rows/{view}",
    response_model=DashboardRowsResponse,
    summary="Read one allowlisted dashboard row view",
)
async def dashboard_rows(
    view: DashboardRowsView,
    request: Request,
    _user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    project_id: Annotated[str | None, Query(max_length=200)] = None,
    vertical: Annotated[str | None, Query(max_length=200)] = None,
    account_id: Annotated[list[str] | None, Query()] = None,
) -> DashboardRowsResponse:
    table, params = _row_spec(
        view,
        project_id=project_id,
        vertical=vertical,
        account_ids=account_id,
    )
    rows = await request.app.state.supabase_data_client.rows(
        table,
        params,
        trace_id=trace_id_for(request),
    )
    allowed_fields = ROW_FIELDS[view]
    sanitized = [
        {
            field: row[field]
            for field in allowed_fields
            if field in row
        }
        for row in rows
    ]
    return DashboardRowsResponse(rows=sanitized)


@router.get(
    "/sums/{metric}",
    response_model=DashboardSumResponse,
    summary="Read one allowlisted dashboard sum",
)
async def dashboard_sum(
    metric: DashboardSumMetric,
    request: Request,
    _user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
) -> DashboardSumResponse:
    if metric is not DashboardSumMetric.REVENUE_NET:
        raise _invalid_query()
    total = await request.app.state.supabase_data_client.sum_decimal(
        "revenue_events",
        "net_amount",
        trace_id=trace_id_for(request),
    )
    return DashboardSumResponse(total=total)
