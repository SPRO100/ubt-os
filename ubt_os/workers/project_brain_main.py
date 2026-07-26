"""Точка входа feature-flagged воркера обучения Phase 4."""
from __future__ import annotations

import asyncio
import logging
import os
import socket
from uuid import uuid4

from ubt_os.api.settings import GatewaySettings
from ubt_os.services.durable_jobs import DurableJobStore
from ubt_os.services.project_brain import ProjectBrainStore
from ubt_os.services.supabase_data import SupabaseDataClient
from ubt_os.workers.project_brain import (
    ProjectBrainWorker,
    inspect_internal_snapshot,
)

logger = logging.getLogger("ubt_os.workers.project_brain")


async def run() -> None:
    settings = GatewaySettings.from_env()
    if (
        not settings.security.flags.orchestrator_v3
        or not settings.security.flags.project_brain_v4
    ):
        logger.info(
            "Флаги Phase 3/4 выключены; воркер Project Brain остаётся неактивным"
        )
        return
    data_client = SupabaseDataClient(settings.supabase_data)
    worker_id = os.getenv("PROJECT_BRAIN_WORKER_ID") or (
        f"{socket.gethostname()}-{os.getpid()}"
    )
    store = ProjectBrainStore(data_client)
    worker = ProjectBrainWorker(
        worker_id=worker_id,
        project_brain=store,
        durable_jobs=DurableJobStore(data_client),
        handlers={
            "offer": inspect_internal_snapshot,
            "source": inspect_internal_snapshot,
            "project_state": inspect_internal_snapshot,
        },
        lease_seconds=max(
            5,
            min(3600, int(os.getenv("PROJECT_BRAIN_LEASE_SECONDS", "60"))),
        ),
    )
    poll_seconds = max(
        0.25,
        float(os.getenv("PROJECT_BRAIN_POLL_SECONDS", "30")),
    )
    while True:
        handled = await worker.run_once(trace_id=f"brain-worker-{uuid4()}")
        if not handled:
            await asyncio.sleep(poll_seconds)


def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    asyncio.run(run())


if __name__ == "__main__":
    main()
