"""Server-side n8n API adapter for the dashboard BFF."""
from __future__ import annotations

import json
import logging
from typing import TypedDict

import httpx

from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import N8nSettings

logger = logging.getLogger("ubt_os.services.n8n_api")


class N8nWorkflowData(TypedDict):
    id: str
    name: str
    active: bool


class N8nApiClient:
    def __init__(
        self,
        settings: N8nSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport

    def _headers(self) -> dict[str, str]:
        if not self.settings.configured:
            raise ApiProblem(
                503,
                "n8n_not_configured",
                "n8n integration is not configured",
            )
        return {"X-N8N-API-KEY": self.settings.api_key}

    async def _request(
        self,
        method: str,
        path: str,
        *,
        trace_id: str,
    ) -> httpx.Response:
        try:
            async with httpx.AsyncClient(
                base_url=f"{self.settings.api_base_url}/",
                timeout=self.settings.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.request(
                    method,
                    path.lstrip("/"),
                    headers={
                        "X-Request-Id": trace_id,
                        **self._headers(),
                    },
                )
            response.raise_for_status()
            return response
        except ApiProblem:
            raise
        except httpx.HTTPError:
            logger.warning(
                "n8n API request failed",
                extra={"upstream_path": path, "trace_id": trace_id},
                exc_info=True,
            )
            raise ApiProblem(
                502,
                "n8n_upstream_error",
                "n8n integration is unavailable",
            ) from None

    async def list_workflows(self, *, trace_id: str) -> list[N8nWorkflowData]:
        response = await self._request("GET", "workflows", trace_id=trace_id)
        try:
            payload = response.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ApiProblem(
                502,
                "n8n_invalid_response",
                "n8n integration returned an invalid response",
            ) from None

        items = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(items, list) or len(items) > 500:
            raise ApiProblem(
                502,
                "n8n_invalid_response",
                "n8n integration returned an invalid response",
            )

        workflows: list[N8nWorkflowData] = []
        for item in items:
            if not isinstance(item, dict):
                raise ApiProblem(
                    502,
                    "n8n_invalid_response",
                    "n8n integration returned an invalid response",
                )
            identifier = item.get("id")
            name = item.get("name")
            active = item.get("active")
            if (
                isinstance(identifier, bool)
                or not isinstance(identifier, (str, int))
                or not 1 <= len(str(identifier)) <= 200
                or not isinstance(name, str)
                or not 1 <= len(name) <= 500
                or not isinstance(active, bool)
            ):
                raise ApiProblem(
                    502,
                    "n8n_invalid_response",
                    "n8n integration returned an invalid response",
                )
            workflows.append(
                {
                    "id": str(identifier),
                    "name": name,
                    "active": active,
                }
            )
        return workflows

    async def set_workflow_active(
        self,
        workflow_id: str,
        *,
        active: bool,
        trace_id: str,
    ) -> None:
        operation = "activate" if active else "deactivate"
        await self._request(
            "POST",
            f"workflows/{workflow_id}/{operation}",
            trace_id=trace_id,
        )
