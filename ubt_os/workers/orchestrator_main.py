"""Process entry point for the feature-flagged Phase 3 worker."""
from __future__ import annotations

import asyncio
import logging
import os
import socket
from uuid import uuid4

from ubt_os.api.settings import GatewaySettings
from ubt_os.services.durable_jobs import DurableJobStore
from ubt_os.services.domain import DomainStore
from ubt_os.services.orchestrator_control import OrchestratorControlStore
from ubt_os.services.orchestrator_handlers import InternalOrchestratorHandlers
from ubt_os.services.project_brain import ProjectBrainStore
from ubt_os.services.supabase_data import SupabaseDataClient
from ubt_os.workers.orchestrator import OrchestratorWorker

logger = logging.getLogger("ubt_os.workers.orchestrator")


async def run() -> None:
    settings = GatewaySettings.from_env()
    if not settings.security.flags.orchestrator_v3:
        logger.info("ORCHESTRATOR_V3 is disabled; worker will not claim jobs")
        return
    data_client = SupabaseDataClient(settings.supabase_data)
    control_store = OrchestratorControlStore(data_client)
    handlers = InternalOrchestratorHandlers(
        control_store=control_store,
        domain_store=DomainStore(data_client),
        project_brain_store=ProjectBrainStore(data_client),
    )
    worker_id = os.getenv("ORCHESTRATOR_WORKER_ID") or (
        f"{socket.gethostname()}-{os.getpid()}"
    )
    worker = OrchestratorWorker(
        worker_id=worker_id,
        durable_jobs=DurableJobStore(data_client),
        control_store=control_store,
        handlers=handlers.registry(),
        lease_seconds=60,
    )
    poll_seconds = max(0.25, float(os.getenv("ORCHESTRATOR_POLL_SECONDS", "2")))
    while True:
        handled = await worker.run_once(trace_id=f"worker-{uuid4()}")
        if not handled:
            await asyncio.sleep(poll_seconds)


def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    asyncio.run(run())


if __name__ == "__main__":
    main()
