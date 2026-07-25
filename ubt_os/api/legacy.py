"""Typed adapter for endpoints that still execute in the legacy server."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging

import httpx

from ubt_os.api.contracts import OrchestratorChatRequest
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings

logger = logging.getLogger("ubt_os.api.legacy")


class LegacyApiClient:
    def __init__(
        self,
        settings: GatewaySettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport

    def _auth_headers(self, raw_body: bytes) -> dict[str, str]:
        security = self.settings.security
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

    async def orchestrator_chat(
        self,
        request: OrchestratorChatRequest,
        *,
        trace_id: str,
    ) -> dict:
        payload = request.model_dump(mode="json", exclude_none=True)
        raw_body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
        headers = {
            "Content-Type": "application/json",
            "X-Request-Id": trace_id,
            **self._auth_headers(raw_body),
        }

        try:
            async with httpx.AsyncClient(
                base_url=self.settings.legacy_api_base_url,
                timeout=self.settings.legacy_timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.post(
                    "/orchestrator/chat",
                    content=raw_body,
                    headers=headers,
                )
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, json.JSONDecodeError):
            logger.warning("Legacy orchestrator request failed", exc_info=True)
            raise ApiProblem(
                502,
                "legacy_upstream_error",
                "Legacy orchestrator is unavailable",
            ) from None

        if not isinstance(data, dict):
            raise ApiProblem(
                502,
                "legacy_invalid_response",
                "Legacy orchestrator returned an invalid response",
            )
        return data
