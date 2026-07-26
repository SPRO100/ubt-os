"""Typed adapter for endpoints that still execute in the legacy server."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
from typing import Final

import httpx

from ubt_os.api.contracts import DashboardAction, OrchestratorChatRequest
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.core.security import signed_webhook_headers

logger = logging.getLogger("ubt_os.api.legacy")

DASHBOARD_ACTION_PATHS: Final[dict[DashboardAction, str]] = {
    DashboardAction.AGENTS_RUN: "/agents/run",
    DashboardAction.ACCOUNTS_PARSE_FILE: "/accounts/parse-file",
    DashboardAction.ACCOUNTS_DELETE_CASCADE: "/accounts/delete-cascade",
    DashboardAction.VIDEO_DELETE: "/video/delete",
    DashboardAction.VIDEO_UNIQUALIZE: "/video/uniqualize",
    DashboardAction.ORCHESTRATOR_CHAT: "/orchestrator/chat",
    DashboardAction.RUN_PIPELINE: "/run/pipeline",
    DashboardAction.RUN_NUTRA: "/run/nutra",
    DashboardAction.RUN_UBT: "/run/ubt",
    DashboardAction.TTS: "/tts",
    DashboardAction.CAPTION: "/caption",
}

DASHBOARD_ENVIRONMENT_KEYS: Final[tuple[str, ...]] = (
    "ANTHROPIC_API_KEY",
    "HIGGSFIELD_API_KEY",
    "PUBLER_API_KEY",
    "ELEVENLABS_API_KEY",
)


class LegacyApiClient:
    def __init__(
        self,
        settings: GatewaySettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport

    def _auth_headers(
        self,
        raw_body: bytes,
        *,
        method: str,
        target: str,
    ) -> dict[str, str]:
        security = self.settings.security
        if (
            security.flags.webhook_signature_v2
            and security.webhook_secret
        ):
            return signed_webhook_headers(
                security.webhook_secret,
                raw_body,
                method=method,
                target=target,
            )
        if security.agents_api_token:
            return {"Authorization": f"Bearer {security.agents_api_token}"}
        if security.webhook_secret:
            signature = hmac.new(
                security.webhook_secret.encode(),
                raw_body,
                hashlib.sha256,
            ).hexdigest()
            return {"X-Webhook-Signature": signature}
        return {}

    async def _post_json(
        self,
        path: str,
        payload: dict,
        *,
        trace_id: str,
    ) -> dict:
        raw_body = json.dumps(
            payload,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
        headers = {
            "Content-Type": "application/json",
            "X-Request-Id": trace_id,
            **self._auth_headers(raw_body, method="POST", target=path),
        }

        try:
            async with httpx.AsyncClient(
                base_url=self.settings.legacy_api_base_url,
                timeout=self.settings.legacy_timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.post(
                    path,
                    content=raw_body,
                    headers=headers,
                )
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, json.JSONDecodeError):
            logger.warning(
                "Legacy API request failed",
                extra={"upstream_path": path, "trace_id": trace_id},
                exc_info=True,
            )
            raise ApiProblem(
                502,
                "legacy_upstream_error",
                "Legacy API is unavailable",
            ) from None

        if not isinstance(data, dict):
            raise ApiProblem(
                502,
                "legacy_invalid_response",
                "Legacy API returned an invalid response",
            )
        return data

    async def _get_json(
        self,
        path: str,
        *,
        trace_id: str,
    ) -> dict:
        headers = {
            "X-Request-Id": trace_id,
            **self._auth_headers(b"", method="GET", target=path),
        }
        try:
            async with httpx.AsyncClient(
                base_url=self.settings.legacy_api_base_url,
                timeout=self.settings.legacy_timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.get(path, headers=headers)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, json.JSONDecodeError):
            logger.warning(
                "Legacy API request failed",
                extra={"upstream_path": path, "trace_id": trace_id},
                exc_info=True,
            )
            raise ApiProblem(
                502,
                "legacy_upstream_error",
                "Legacy API is unavailable",
            ) from None

        if not isinstance(data, dict):
            raise ApiProblem(
                502,
                "legacy_invalid_response",
                "Legacy API returned an invalid response",
            )
        return data

    async def orchestrator_chat(
        self,
        request: OrchestratorChatRequest,
        *,
        trace_id: str,
    ) -> dict:
        payload = request.model_dump(mode="json", exclude_none=True)
        return await self._post_json(
            "/orchestrator/chat",
            payload,
            trace_id=trace_id,
        )

    async def dashboard_action(
        self,
        action: DashboardAction,
        payload: dict,
        *,
        trace_id: str,
    ) -> dict:
        """Execute one explicitly allowlisted legacy dashboard operation."""
        return await self._post_json(
            DASHBOARD_ACTION_PATHS[action],
            payload,
            trace_id=trace_id,
        )

    async def dashboard_environment(self, *, trace_id: str) -> dict[str, bool]:
        """Return only the allowlisted presence bits needed by the dashboard."""
        data = await self._get_json("/health/env", trace_id=trace_id)
        return {
            key: data.get(key) is True
            for key in DASHBOARD_ENVIRONMENT_KEYS
        }
