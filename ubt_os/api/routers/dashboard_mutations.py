"""Closed mutation contracts for the dashboard BFF."""
from __future__ import annotations

import hashlib
import logging
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Path, Request

from ubt_os.api.contracts import (
    DASHBOARD_IDENTIFIER_PATTERN,
    DashboardAccountAssignmentRequest,
    DashboardAccountImportRequest,
    DashboardAccountInput,
    DashboardDataMutationResponse,
    DashboardProjectCreateRequest,
    DashboardProjectRenameRequest,
)
from ubt_os.api.dependencies import (
    require_dashboard_bff_enabled,
    require_dashboard_session,
    require_trusted_origin,
)
from ubt_os.api.errors import trace_id_for
from ubt_os.services.security_audit import execute_audited_idempotent
from ubt_os.services.supabase_auth import AuthenticatedUser

logger = logging.getLogger("ubt_os.api.dashboard_mutations")

router = APIRouter(
    dependencies=[
        Depends(require_dashboard_bff_enabled),
        Depends(require_trusted_origin),
    ],
)

IdentifierPath = Annotated[
    str,
    Path(
        min_length=1,
        max_length=200,
        pattern=DASHBOARD_IDENTIFIER_PATTERN,
    ),
]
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


async def _execute_idempotent(
    *,
    request: Request,
    user: AuthenticatedUser,
    key: str,
    operation_name: str,
    payload: dict[str, Any],
    operation: Mutation,
) -> DashboardDataMutationResponse:
    resource_type = operation_name.split("-", 1)[0]
    resource_id = next(
        (
            str(payload[field])
            for field in ("account_id", "project_id", "id")
            if isinstance(payload.get(field), str)
        ),
        None,
    )
    data = await execute_audited_idempotent(
        writer=request.app.state.security_audit_writer,
        idempotency_store=request.app.state.idempotency_store,
        route=(
            f"/api/v1/dashboard/data/mutations/{operation_name}"
            f"/users/{user.id}"
        ),
        key=key,
        payload=payload,
        operation=operation,
        event_type=f"dashboard.{operation_name}",
        actor_id=user.id,
        trace_id=trace_id_for(request),
        resource_type=resource_type,
        resource_id=resource_id,
    )
    logger.info(
        "dashboard_data_mutation_succeeded",
        extra={
            "operation": operation_name,
            "user_id": user.id,
            "trace_id": trace_id_for(request),
            "submitted": data.get("submitted"),
        },
    )
    return DashboardDataMutationResponse.model_validate(data)


def _account_rows(
    accounts: list[DashboardAccountInput],
) -> list[dict[str, Any]]:
    return [
        account.model_dump(mode="json", exclude_none=True)
        for account in accounts
    ]


def _ids_filter(account_ids: list[str]) -> str:
    return "in.(" + ",".join(f'"{account_id}"' for account_id in account_ids) + ")"


@router.post(
    "/accounts",
    response_model=DashboardDataMutationResponse,
    summary="Create one dashboard account",
)
async def create_account(
    body: DashboardAccountInput,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    idempotency_key: IdempotencyKey,
) -> DashboardDataMutationResponse:
    payload = body.model_dump(mode="json")

    async def execute() -> dict[str, Any]:
        await request.app.state.supabase_data_client.insert_rows(
            "accounts",
            body.model_dump(mode="json", exclude_none=True),
            trace_id=trace_id_for(request),
        )
        return {"status": "ok", "submitted": 1, "resource_id": body.id}

    return await _execute_idempotent(
        request=request,
        user=user,
        key=idempotency_key,
        operation_name="account-create",
        payload=payload,
        operation=execute,
    )


@router.post(
    "/accounts/import",
    response_model=DashboardDataMutationResponse,
    summary="Import a bounded account batch",
)
async def import_accounts(
    body: DashboardAccountImportRequest,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    idempotency_key: IdempotencyKey,
) -> DashboardDataMutationResponse:
    payload = body.model_dump(mode="json")

    async def execute() -> dict[str, Any]:
        await request.app.state.supabase_data_client.insert_rows(
            "accounts",
            _account_rows(body.accounts),
            trace_id=trace_id_for(request),
            ignore_duplicates=True,
        )
        return {"status": "ok", "submitted": len(body.accounts)}

    return await _execute_idempotent(
        request=request,
        user=user,
        key=idempotency_key,
        operation_name="account-import",
        payload=payload,
        operation=execute,
    )


@router.patch(
    "/accounts/assignment",
    response_model=DashboardDataMutationResponse,
    summary="Assign accounts to one dashboard project",
)
async def assign_accounts(
    body: DashboardAccountAssignmentRequest,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    idempotency_key: IdempotencyKey,
) -> DashboardDataMutationResponse:
    account_ids = list(dict.fromkeys(body.account_ids))
    payload = {
        **body.model_dump(mode="json"),
        "account_ids": account_ids,
    }

    async def execute() -> dict[str, Any]:
        await request.app.state.supabase_data_client.patch_rows(
            "accounts",
            [("id", _ids_filter(account_ids))],
            {"project_id": body.project_id},
            trace_id=trace_id_for(request),
        )
        return {"status": "ok", "submitted": len(account_ids)}

    return await _execute_idempotent(
        request=request,
        user=user,
        key=idempotency_key,
        operation_name="account-assignment",
        payload=payload,
        operation=execute,
    )


@router.delete(
    "/accounts/{account_id}",
    response_model=DashboardDataMutationResponse,
    summary="Delete one dashboard account",
)
async def delete_account(
    account_id: IdentifierPath,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    idempotency_key: IdempotencyKey,
) -> DashboardDataMutationResponse:
    payload = {"account_id": account_id}

    async def execute() -> dict[str, Any]:
        await request.app.state.supabase_data_client.delete_rows(
            "accounts",
            [("id", f"eq.{account_id}")],
            trace_id=trace_id_for(request),
        )
        return {"status": "ok", "submitted": 1, "resource_id": account_id}

    return await _execute_idempotent(
        request=request,
        user=user,
        key=idempotency_key,
        operation_name="account-delete",
        payload=payload,
        operation=execute,
    )


@router.post(
    "/projects",
    response_model=DashboardDataMutationResponse,
    summary="Create one dashboard project",
)
async def create_project(
    body: DashboardProjectCreateRequest,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    idempotency_key: IdempotencyKey,
) -> DashboardDataMutationResponse:
    payload = body.model_dump(mode="json")
    digest = hashlib.sha256(
        f"{user.id}\0{idempotency_key}".encode()
    ).hexdigest()
    project_id = f"project_{digest[:20]}"

    async def execute() -> dict[str, Any]:
        await request.app.state.supabase_data_client.insert_rows(
            "vertical_configs",
            {
                "id": project_id,
                "name": body.name,
                "category": body.category,
                "config_yaml": {},
            },
            trace_id=trace_id_for(request),
            ignore_duplicates=True,
        )
        return {"status": "ok", "submitted": 1, "resource_id": project_id}

    return await _execute_idempotent(
        request=request,
        user=user,
        key=idempotency_key,
        operation_name="project-create",
        payload=payload,
        operation=execute,
    )


@router.patch(
    "/projects/{project_id}",
    response_model=DashboardDataMutationResponse,
    summary="Rename one dashboard project",
)
async def rename_project(
    project_id: IdentifierPath,
    body: DashboardProjectRenameRequest,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    idempotency_key: IdempotencyKey,
) -> DashboardDataMutationResponse:
    payload = {"project_id": project_id, **body.model_dump(mode="json")}

    async def execute() -> dict[str, Any]:
        await request.app.state.supabase_data_client.patch_rows(
            "vertical_configs",
            [("id", f"eq.{project_id}")],
            {"name": body.name},
            trace_id=trace_id_for(request),
        )
        return {"status": "ok", "submitted": 1, "resource_id": project_id}

    return await _execute_idempotent(
        request=request,
        user=user,
        key=idempotency_key,
        operation_name="project-rename",
        payload=payload,
        operation=execute,
    )


@router.delete(
    "/projects/{project_id}",
    response_model=DashboardDataMutationResponse,
    summary="Delete one dashboard project",
)
async def delete_project(
    project_id: IdentifierPath,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(require_dashboard_session)],
    idempotency_key: IdempotencyKey,
) -> DashboardDataMutationResponse:
    payload = {"project_id": project_id}

    async def execute() -> dict[str, Any]:
        await request.app.state.supabase_data_client.delete_rows(
            "vertical_configs",
            [("id", f"eq.{project_id}")],
            trace_id=trace_id_for(request),
        )
        return {"status": "ok", "submitted": 1, "resource_id": project_id}

    return await _execute_idempotent(
        request=request,
        user=user,
        key=idempotency_key,
        operation_name="project-delete",
        payload=payload,
        operation=execute,
    )
