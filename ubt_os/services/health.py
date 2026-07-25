"""Sanitized dependency readiness checks."""
from __future__ import annotations

import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from ubt_os.core.database import get_db

logger = logging.getLogger("ubt_os.services.health")

DependencyState = Literal["ok", "error"]


@dataclass(frozen=True, slots=True)
class DependencyHealth:
    supabase: DependencyState
    redis: DependencyState

    @property
    def ready(self) -> bool:
        return self.supabase == "ok" and self.redis == "ok"

    def as_dict(self) -> dict[str, DependencyState]:
        return {"supabase": self.supabase, "redis": self.redis}


def check_dependencies(
    *,
    environ: Mapping[str, str] | None = None,
    db_factory: Callable[[], Any] | None = None,
    redis_factory: Callable[[str], Any] | None = None,
) -> DependencyHealth:
    """Check dependencies without returning raw connection errors."""
    source = os.environ if environ is None else environ
    create_db = get_db if db_factory is None else db_factory

    supabase_state: DependencyState = "error"
    redis_state: DependencyState = "error"

    try:
        db = create_db()
        db.table("accounts").select("id").limit(1).execute()
        supabase_state = "ok"
    except Exception:
        logger.warning("Health check: Supabase unavailable", exc_info=True)

    try:
        if redis_factory is None:
            import redis

            client = redis.from_url(source["REDIS_URL"])
        else:
            client = redis_factory(source["REDIS_URL"])
        client.ping()
        redis_state = "ok"
    except Exception:
        logger.warning("Health check: Redis unavailable", exc_info=True)

    return DependencyHealth(supabase=supabase_state, redis=redis_state)
