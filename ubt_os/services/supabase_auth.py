"""Supabase Auth adapter for the dashboard BFF session boundary."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import DashboardSessionSettings

logger = logging.getLogger("ubt_os.services.supabase_auth")


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    id: str
    email: str


@dataclass(frozen=True, slots=True)
class AuthenticatedSession:
    access_token: str
    refresh_token: str
    expires_in: int
    user: AuthenticatedUser


class DashboardAuthProvider(Protocol):
    async def sign_in(self, email: str, password: str) -> AuthenticatedSession: ...

    async def refresh(self, refresh_token: str) -> AuthenticatedSession: ...

    async def get_user(self, access_token: str) -> AuthenticatedUser: ...

    async def sign_out(self, access_token: str) -> None: ...


class SupabaseAuthClient:
    """Validate sessions through Supabase Auth without handling JWT keys locally."""

    def __init__(
        self,
        settings: DashboardSessionSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport

    def _base_url(self) -> str:
        if not self.settings.supabase_url or not self.settings.publishable_key:
            raise ApiProblem(
                503,
                "auth_not_configured",
                "Dashboard authentication is not configured",
            )
        return self.settings.supabase_url

    def _headers(self, access_token: str | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.settings.publishable_key,
            "Content-Type": "application/json",
        }
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        access_token: str | None = None,
        params: dict[str, str] | None = None,
        payload: dict[str, str] | None = None,
    ) -> httpx.Response:
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url(),
                timeout=self.settings.auth_timeout_seconds,
                transport=self.transport,
            ) as client:
                return await client.request(
                    method,
                    path,
                    headers=self._headers(access_token),
                    params=params,
                    json=payload,
                )
        except httpx.HTTPError:
            logger.warning("Supabase Auth request failed", exc_info=True)
            raise ApiProblem(
                503,
                "auth_provider_unavailable",
                "Authentication provider is unavailable",
            ) from None

    @staticmethod
    def _json_object(response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except json.JSONDecodeError:
            raise ApiProblem(
                503,
                "auth_provider_invalid_response",
                "Authentication provider returned an invalid response",
            ) from None
        if not isinstance(data, dict):
            raise ApiProblem(
                503,
                "auth_provider_invalid_response",
                "Authentication provider returned an invalid response",
            )
        return data

    @staticmethod
    def _rate_limit_problem(response: httpx.Response) -> ApiProblem:
        retry_after_raw = response.headers.get("Retry-After", "60")
        retry_after = (
            retry_after_raw
            if retry_after_raw.isdigit() and 0 < int(retry_after_raw) <= 3600
            else "60"
        )
        return ApiProblem(
            429,
            "auth_rate_limited",
            "Too many authentication attempts",
            headers={"Retry-After": retry_after},
        )

    @staticmethod
    def _user(data: dict[str, Any]) -> AuthenticatedUser:
        user_id = data.get("id")
        email = data.get("email")
        if not isinstance(user_id, str) or not user_id:
            raise ApiProblem(
                503,
                "auth_provider_invalid_response",
                "Authentication provider returned an invalid response",
            )
        if not isinstance(email, str) or not email:
            raise ApiProblem(
                403,
                "email_identity_required",
                "An email identity is required for dashboard access",
            )
        return AuthenticatedUser(id=user_id, email=email)

    @classmethod
    def _session(cls, data: dict[str, Any]) -> AuthenticatedSession:
        access_token = data.get("access_token")
        refresh_token = data.get("refresh_token")
        expires_in = data.get("expires_in")
        user = data.get("user")
        if (
            not isinstance(access_token, str)
            or not access_token
            or not isinstance(refresh_token, str)
            or not refresh_token
            or not isinstance(expires_in, int)
            or expires_in <= 0
            or not isinstance(user, dict)
        ):
            raise ApiProblem(
                503,
                "auth_provider_invalid_response",
                "Authentication provider returned an invalid response",
            )
        return AuthenticatedSession(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=expires_in,
            user=cls._user(user),
        )

    async def sign_in(self, email: str, password: str) -> AuthenticatedSession:
        response = await self._request(
            "POST",
            "/auth/v1/token",
            params={"grant_type": "password"},
            payload={"email": email, "password": password},
        )
        if response.status_code == 429:
            raise self._rate_limit_problem(response)
        if response.status_code in {400, 401, 422}:
            raise ApiProblem(
                401,
                "invalid_credentials",
                "Invalid email or password",
            )
        if response.status_code >= 500:
            raise ApiProblem(
                503,
                "auth_provider_unavailable",
                "Authentication provider is unavailable",
            )
        if not response.is_success:
            raise ApiProblem(401, "authentication_failed", "Authentication failed")
        return self._session(self._json_object(response))

    async def refresh(self, refresh_token: str) -> AuthenticatedSession:
        response = await self._request(
            "POST",
            "/auth/v1/token",
            params={"grant_type": "refresh_token"},
            payload={"refresh_token": refresh_token},
        )
        if response.status_code == 429:
            raise self._rate_limit_problem(response)
        if response.status_code in {400, 401, 422}:
            raise ApiProblem(
                401,
                "session_expired",
                "Dashboard session has expired",
            )
        if response.status_code >= 500:
            raise ApiProblem(
                503,
                "auth_provider_unavailable",
                "Authentication provider is unavailable",
            )
        if not response.is_success:
            raise ApiProblem(401, "session_expired", "Dashboard session has expired")
        return self._session(self._json_object(response))

    async def get_user(self, access_token: str) -> AuthenticatedUser:
        response = await self._request(
            "GET",
            "/auth/v1/user",
            access_token=access_token,
        )
        if response.status_code in {401, 403}:
            raise ApiProblem(
                401,
                "session_invalid",
                "Dashboard session is invalid",
            )
        if response.status_code >= 500:
            raise ApiProblem(
                503,
                "auth_provider_unavailable",
                "Authentication provider is unavailable",
            )
        if not response.is_success:
            raise ApiProblem(401, "session_invalid", "Dashboard session is invalid")
        return self._user(self._json_object(response))

    async def sign_out(self, access_token: str) -> None:
        try:
            response = await self._request(
                "POST",
                "/auth/v1/logout",
                access_token=access_token,
                params={"scope": "local"},
            )
            if response.status_code >= 500:
                logger.warning(
                    "Supabase Auth sign-out failed with status %s",
                    response.status_code,
                )
        except ApiProblem:
            # Local cookies must still be cleared if the provider is unavailable.
            logger.warning("Supabase Auth sign-out failed", exc_info=True)
