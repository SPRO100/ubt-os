"""Server-only Supabase REST adapter for allowlisted dashboard data access."""
from __future__ import annotations

import json
import logging
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, TypeAlias

import httpx

from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import SupabaseDataSettings
from ubt_os.services.publication_calendar import calendar_rpc_problem

logger = logging.getLogger("ubt_os.services.supabase_data")

QueryValue: TypeAlias = str | int | float | bool | None
QueryParams: TypeAlias = list[tuple[str, QueryValue]]
_TABLE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,62}$")


class SupabaseDataClient:
    def __init__(
        self,
        settings: SupabaseDataSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport

    def _headers(self, *, count: bool = False) -> dict[str, str]:
        if not self.settings.configured:
            raise ApiProblem(
                503,
                "dashboard_data_not_configured",
                "Dashboard data service is not configured",
            )
        headers = {
            "apikey": self.settings.service_key,
            "Authorization": f"Bearer {self.settings.service_key}",
        }
        if count:
            headers["Prefer"] = "count=exact"
            headers["Range"] = "0-0"
        return headers

    async def _get(
        self,
        table: str,
        params: QueryParams,
        *,
        trace_id: str,
        count: bool = False,
    ) -> httpx.Response:
        if _TABLE_PATTERN.fullmatch(table) is None:
            raise ApiProblem(
                500,
                "dashboard_data_contract_error",
                "Dashboard data contract is invalid",
            )
        headers = {
            "X-Request-Id": trace_id,
            **self._headers(count=count),
        }
        try:
            async with httpx.AsyncClient(
                base_url=f"{self.settings.supabase_url}/rest/v1/",
                timeout=self.settings.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.get(
                    table,
                    params=params,
                    headers=headers,
                )
            response.raise_for_status()
        except ApiProblem:
            raise
        except httpx.HTTPError:
            logger.warning(
                "Supabase dashboard read failed",
                extra={"table": table, "trace_id": trace_id},
                exc_info=True,
            )
            raise ApiProblem(
                502,
                "dashboard_data_upstream_error",
                "Dashboard data service is unavailable",
            ) from None

        if len(response.content) > self.settings.max_response_bytes:
            raise ApiProblem(
                502,
                "dashboard_data_response_too_large",
                "Dashboard data response exceeded its limit",
            )
        return response

    async def _write(
        self,
        method: Literal["POST", "PATCH", "DELETE"],
        table: str,
        params: QueryParams,
        *,
        trace_id: str,
        body: dict[str, Any] | list[dict[str, Any]] | None = None,
        prefer: str = "return=minimal",
    ) -> None:
        if _TABLE_PATTERN.fullmatch(table) is None:
            raise ApiProblem(
                500,
                "dashboard_data_contract_error",
                "Dashboard data contract is invalid",
            )
        headers = {
            "X-Request-Id": trace_id,
            "Content-Type": "application/json",
            "Prefer": prefer,
            **self._headers(),
        }
        try:
            async with httpx.AsyncClient(
                base_url=f"{self.settings.supabase_url}/rest/v1/",
                timeout=self.settings.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.request(
                    method,
                    table,
                    params=params,
                    headers=headers,
                    json=body,
                )
            response.raise_for_status()
        except ApiProblem:
            raise
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            logger.warning(
                "Supabase dashboard mutation rejected",
                extra={
                    "method": method,
                    "table": table,
                    "status_code": status_code,
                    "trace_id": trace_id,
                },
            )
            if status_code == 409:
                raise ApiProblem(
                    409,
                    "dashboard_data_conflict",
                    "Dashboard data conflicts with an existing record",
                ) from None
            if status_code in {400, 404, 422}:
                raise ApiProblem(
                    422,
                    "dashboard_data_mutation_rejected",
                    "Dashboard data mutation was rejected",
                ) from None
            raise ApiProblem(
                502,
                "dashboard_data_upstream_error",
                "Dashboard data service is unavailable",
            ) from None
        except httpx.HTTPError:
            logger.warning(
                "Supabase dashboard mutation failed",
                extra={
                    "method": method,
                    "table": table,
                    "trace_id": trace_id,
                },
                exc_info=True,
            )
            raise ApiProblem(
                502,
                "dashboard_data_upstream_error",
                "Dashboard data service is unavailable",
            ) from None

        if len(response.content) > self.settings.max_response_bytes:
            raise ApiProblem(
                502,
                "dashboard_data_response_too_large",
                "Dashboard data response exceeded its limit",
            )

    async def insert_rows(
        self,
        table: str,
        rows: dict[str, Any] | list[dict[str, Any]],
        *,
        trace_id: str,
        ignore_duplicates: bool = False,
        on_conflict: str | None = None,
    ) -> None:
        if (
            on_conflict is not None
            and _TABLE_PATTERN.fullmatch(on_conflict) is None
        ):
            raise ApiProblem(
                500,
                "dashboard_data_contract_error",
                "Dashboard data contract is invalid",
            )
        if on_conflict is not None and not ignore_duplicates:
            raise ApiProblem(
                500,
                "dashboard_data_contract_error",
                "Dashboard data contract is invalid",
            )
        prefer = "return=minimal"
        if ignore_duplicates:
            prefer += ",resolution=ignore-duplicates"
        params: QueryParams = []
        if on_conflict is not None:
            params.append(("on_conflict", on_conflict))
        await self._write(
            "POST",
            table,
            params,
            trace_id=trace_id,
            body=rows,
            prefer=prefer,
        )

    async def patch_rows(
        self,
        table: str,
        params: QueryParams,
        body: dict[str, Any],
        *,
        trace_id: str,
    ) -> None:
        await self._write(
            "PATCH",
            table,
            params,
            trace_id=trace_id,
            body=body,
        )

    async def delete_rows(
        self,
        table: str,
        params: QueryParams,
        *,
        trace_id: str,
    ) -> None:
        await self._write(
            "DELETE",
            table,
            params,
            trace_id=trace_id,
        )

    async def call_rpc(
        self,
        function_name: str,
        arguments: dict[str, Any],
        *,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        if _TABLE_PATTERN.fullmatch(function_name) is None:
            raise ApiProblem(
                500,
                "dashboard_data_contract_error",
                "Dashboard data contract is invalid",
            )
        headers = {
            "X-Request-Id": trace_id,
            "Content-Type": "application/json",
            "Prefer": "return=representation",
            **self._headers(),
        }
        try:
            async with httpx.AsyncClient(
                base_url=f"{self.settings.supabase_url}/rest/v1/",
                timeout=self.settings.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.post(
                    f"rpc/{function_name}",
                    headers=headers,
                    json=arguments,
                )
            response.raise_for_status()
        except ApiProblem:
            raise
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            logger.warning(
                "Supabase RPC rejected",
                extra={
                    "function": function_name,
                    "status_code": status_code,
                    "trace_id": trace_id,
                },
            )
            try:
                server_text = exc.response.text
            except UnicodeError:
                server_text = ""
            domain_problem = calendar_rpc_problem(
                function_name, status_code, server_text,
            )
            if domain_problem is not None:
                raise domain_problem from None
            if status_code == 409:
                raise ApiProblem(
                    409,
                    "dashboard_data_conflict",
                    "Dashboard data conflicts with an existing record",
                ) from None
            if status_code in {400, 404, 422}:
                raise ApiProblem(
                    422,
                    "dashboard_data_mutation_rejected",
                    "Dashboard data mutation was rejected",
                ) from None
            raise ApiProblem(
                502,
                "dashboard_data_upstream_error",
                "Dashboard data service is unavailable",
            ) from None
        except httpx.HTTPError:
            logger.warning(
                "Supabase RPC failed",
                extra={"function": function_name, "trace_id": trace_id},
                exc_info=True,
            )
            raise ApiProblem(
                502,
                "dashboard_data_upstream_error",
                "Dashboard data service is unavailable",
            ) from None

        if len(response.content) > self.settings.max_response_bytes:
            raise ApiProblem(
                502,
                "dashboard_data_response_too_large",
                "Dashboard data response exceeded its limit",
            )
        try:
            payload = response.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ApiProblem(
                502,
                "dashboard_data_invalid_response",
                "Dashboard data service returned an invalid response",
            ) from None
        if (
            not isinstance(payload, list)
            or len(payload) > 100
            or any(not isinstance(row, dict) for row in payload)
        ):
            raise ApiProblem(
                502,
                "dashboard_data_invalid_response",
                "Dashboard data service returned an invalid response",
            )
        return payload

    async def rows(
        self,
        table: str,
        params: QueryParams,
        *,
        trace_id: str,
    ) -> list[dict]:
        response = await self._get(table, params, trace_id=trace_id)
        try:
            payload = response.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ApiProblem(
                502,
                "dashboard_data_invalid_response",
                "Dashboard data service returned an invalid response",
            ) from None
        if (
            not isinstance(payload, list)
            or len(payload) > 10_000
            or any(not isinstance(row, dict) for row in payload)
        ):
            raise ApiProblem(
                502,
                "dashboard_data_invalid_response",
                "Dashboard data service returned an invalid response",
            )
        return payload

    async def count(
        self,
        table: str,
        params: QueryParams,
        *,
        trace_id: str,
    ) -> int:
        response = await self._get(
            table,
            [("select", "id"), *params],
            trace_id=trace_id,
            count=True,
        )
        content_range = response.headers.get("content-range", "")
        try:
            total = int(content_range.rsplit("/", 1)[1])
        except (IndexError, ValueError):
            raise ApiProblem(
                502,
                "dashboard_data_invalid_response",
                "Dashboard data service returned an invalid response",
            ) from None
        if total < 0:
            raise ApiProblem(
                502,
                "dashboard_data_invalid_response",
                "Dashboard data service returned an invalid response",
            )
        return total

    async def sum_decimal(
        self,
        table: str,
        column: str,
        *,
        trace_id: str,
    ) -> float:
        rows = await self.rows(
            table,
            [("select", column), ("limit", "10000")],
            trace_id=trace_id,
        )
        total = Decimal("0")
        for row in rows:
            value = row.get(column)
            if value is None:
                continue
            try:
                total += Decimal(str(value))
            except (InvalidOperation, ValueError):
                continue
        return float(total)
