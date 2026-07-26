"""Server-only Telegram identity binding lookup foundation."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from ubt_os.api.errors import ApiProblem


class TelegramIdentityUnavailable(RuntimeError):
    """The identity store returned an invalid or unavailable response."""


@dataclass(frozen=True, slots=True)
class TelegramIdentity:
    telegram_user_id: int
    auth_user_id: str


class TelegramIdentityStore:
    def __init__(self, data_client: Any) -> None:
        self._data_client = data_client

    async def resolve(
        self,
        telegram_user_id: int,
        *,
        trace_id: str,
    ) -> TelegramIdentity | None:
        if (
            isinstance(telegram_user_id, bool)
            or telegram_user_id <= 0
            or telegram_user_id > 9_223_372_036_854_775_807
        ):
            raise ValueError("Telegram user ID must be a positive 64-bit integer")
        try:
            result = await self._data_client.rows(
                "telegram_identity_bindings",
                [
                    ("select", "telegram_user_id,auth_user_id"),
                    ("telegram_user_id", f"eq.{telegram_user_id}"),
                    ("status", "eq.active"),
                    ("limit", "1"),
                ],
                trace_id=trace_id,
            )
        except ApiProblem:
            raise TelegramIdentityUnavailable(
                "Telegram identity service is unavailable"
            ) from None
        if not result:
            return None
        if len(result) != 1:
            raise TelegramIdentityUnavailable(
                "Telegram identity service is unavailable"
            )
        row = result[0]
        try:
            stored_telegram_id = int(row["telegram_user_id"])
            auth_user_id = str(uuid.UUID(str(row["auth_user_id"])))
        except (KeyError, TypeError, ValueError, AttributeError):
            raise TelegramIdentityUnavailable(
                "Telegram identity service is unavailable"
            ) from None
        if stored_telegram_id != telegram_user_id:
            raise TelegramIdentityUnavailable(
                "Telegram identity service is unavailable"
            )
        return TelegramIdentity(
            telegram_user_id=stored_telegram_id,
            auth_user_id=auth_user_id,
        )
