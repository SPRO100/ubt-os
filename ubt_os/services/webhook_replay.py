"""Redis-backed one-time reservations for signed webhook requests."""
from __future__ import annotations

import logging
from typing import Protocol

from redis import Redis
from redis.asyncio import Redis as AsyncRedis
from redis.exceptions import RedisError

logger = logging.getLogger("ubt_os.services.webhook_replay")


class WebhookReplayUnavailable(RuntimeError):
    """Replay safety cannot be established, so the request must fail closed."""


class AsyncWebhookReplayStore(Protocol):
    async def reserve(self, key: str, ttl_seconds: int) -> bool: ...


class RedisWebhookReplayStore:
    """Synchronous replay store for the threaded legacy HTTP server."""

    def __init__(
        self,
        redis_url: str | None,
        *,
        client: Redis | None = None,
    ) -> None:
        self._redis = (
            client
            if client is not None
            else Redis.from_url(redis_url, decode_responses=True)
            if redis_url
            else None
        )

    def reserve(self, key: str, ttl_seconds: int) -> bool:
        if self._redis is None:
            raise WebhookReplayUnavailable("Webhook replay store is unavailable")
        try:
            return bool(
                self._redis.set(
                    key,
                    "reserved",
                    ex=ttl_seconds,
                    nx=True,
                )
            )
        except RedisError:
            logger.warning("Unable to reserve webhook nonce", exc_info=True)
            raise WebhookReplayUnavailable(
                "Webhook replay store is unavailable"
            ) from None

    def close(self) -> None:
        if self._redis is not None:
            self._redis.close()


class AsyncRedisWebhookReplayStore:
    """Async replay store for the FastAPI gateway."""

    def __init__(
        self,
        redis_url: str | None,
        *,
        client: AsyncRedis | None = None,
    ) -> None:
        self._redis = (
            client
            if client is not None
            else AsyncRedis.from_url(redis_url, decode_responses=True)
            if redis_url
            else None
        )

    async def reserve(self, key: str, ttl_seconds: int) -> bool:
        if self._redis is None:
            raise WebhookReplayUnavailable("Webhook replay store is unavailable")
        try:
            return bool(
                await self._redis.set(
                    key,
                    "reserved",
                    ex=ttl_seconds,
                    nx=True,
                )
            )
        except RedisError:
            logger.warning("Unable to reserve webhook nonce", exc_info=True)
            raise WebhookReplayUnavailable(
                "Webhook replay store is unavailable"
            ) from None

    async def aclose(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
