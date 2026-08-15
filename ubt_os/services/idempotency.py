"""Redis-backed idempotency for API mutations."""
from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from redis.asyncio import Redis
from redis.exceptions import RedisError

from ubt_os.api.errors import ApiProblem

logger = logging.getLogger("ubt_os.services.idempotency")

Mutation = Callable[[], Awaitable[dict[str, Any]]]


class IdempotencyStore(Protocol):
    async def execute(
        self,
        *,
        route: str,
        key: str,
        payload: dict[str, Any],
        operation: Mutation,
    ) -> dict[str, Any]: ...


class RedisIdempotencyStore:
    """Claim a mutation key before execution and cache its successful response."""

    def __init__(
        self,
        redis_url: str | None,
        ttl_seconds: int,
        *,
        client: Redis | None = None,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self._redis = (
            client
            if client is not None
            else Redis.from_url(redis_url, decode_responses=True)
            if redis_url
            else None
        )

    async def aclose(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()

    @staticmethod
    def _storage_key(route: str, key: str) -> str:
        digest = hashlib.sha256(f"{route}\0{key}".encode()).hexdigest()
        return f"ubt:idempotency:v1:{digest}"

    @staticmethod
    def _fingerprint(payload: dict[str, Any]) -> str:
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
        return hashlib.sha256(canonical).hexdigest()

    async def execute(
        self,
        *,
        route: str,
        key: str,
        payload: dict[str, Any],
        operation: Mutation,
    ) -> dict[str, Any]:
        if self._redis is None:
            raise ApiProblem(
                503,
                "idempotency_unavailable",
                "Mutation safety service is unavailable",
            )

        storage_key = self._storage_key(route, key)
        fingerprint = self._fingerprint(payload)
        pending = json.dumps(
            {"fingerprint": fingerprint, "state": "pending"},
            separators=(",", ":"),
        )

        try:
            claimed = await self._redis.set(
                storage_key,
                pending,
                ex=self.ttl_seconds,
                nx=True,
            )
            if not claimed:
                existing = await self._redis.get(storage_key)
                if existing is None:
                    claimed = await self._redis.set(
                        storage_key,
                        pending,
                        ex=self.ttl_seconds,
                        nx=True,
                    )
                    if not claimed:
                        existing = await self._redis.get(storage_key)
                if not claimed:
                    return self._existing_result(existing, fingerprint)
        except RedisError:
            logger.warning("Unable to reserve idempotency key", exc_info=True)
            raise ApiProblem(
                503,
                "idempotency_unavailable",
                "Mutation safety service is unavailable",
            ) from None

        try:
            result = await operation()
        except Exception:
            # Keep the reservation: an upstream timeout may be ambiguous and retrying
            # the same mutation could duplicate a completed legacy-side write.
            raise

        completed = json.dumps(
            {
                "fingerprint": fingerprint,
                "state": "completed",
                "response": result,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        try:
            stored = await self._redis.set(
                storage_key,
                completed,
                ex=self.ttl_seconds,
                xx=True,
            )
        except RedisError:
            logger.error("Unable to persist idempotent response", exc_info=True)
            raise ApiProblem(
                503,
                "idempotency_result_unavailable",
                "Mutation completed but its retry state could not be persisted",
            ) from None
        if not stored:
            raise ApiProblem(
                503,
                "idempotency_result_unavailable",
                "Mutation completed but its retry state could not be persisted",
            )
        return result

    @staticmethod
    def _existing_result(raw: str | bytes | None, fingerprint: str) -> dict[str, Any]:
        try:
            existing = json.loads(raw or "")
        except (json.JSONDecodeError, TypeError):
            raise ApiProblem(
                503,
                "idempotency_unavailable",
                "Mutation safety service is unavailable",
            ) from None

        if not isinstance(existing, dict) or existing.get("fingerprint") != fingerprint:
            raise ApiProblem(
                409,
                "idempotency_conflict",
                "Idempotency-Key was already used with a different request",
            )
        if existing.get("state") != "completed":
            raise ApiProblem(
                409,
                "request_in_progress",
                "A request with this Idempotency-Key is already in progress",
                headers={"Retry-After": "5"},
            )
        response = existing.get("response")
        if not isinstance(response, dict):
            raise ApiProblem(
                503,
                "idempotency_unavailable",
                "Mutation safety service is unavailable",
            )
        # Decision-only responses expose replay state explicitly. Preserve
        # existing mutation response shapes while marking cached decision
        # replays for callers that opted into the typed field.
        if "replayed" in response:
            response = {**response, "replayed": True}
        return response
