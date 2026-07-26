"""Точка входа durable reporting worker Phase 8."""
from __future__ import annotations

import asyncio
import logging
import os
import socket
from uuid import uuid4

from ubt_os.api.settings import GatewaySettings
from ubt_os.services.durable_jobs import DurableJobStore
from ubt_os.services.phase8 import Phase8Store
from ubt_os.services.supabase_data import SupabaseDataClient
from ubt_os.services.telegram_bot import TelegramApiClient
from ubt_os.workers.reporting import ReportingWorker

logger = logging.getLogger("ubt_os.workers.reporting")


class _UnavailableTelegramSender:
    async def send_message(self, _chat_id: int, _text: str) -> str:
        raise RuntimeError("Telegram delivery is disabled")


async def run() -> None:
    settings = GatewaySettings.from_env()
    flags = settings.security.flags
    if not (flags.telegram_v2 or flags.dashboard_v3):
        logger.info("Reporting worker is disabled by Phase 8 flags")
        return
    data_client = SupabaseDataClient(settings.supabase_data)
    sender = (
        TelegramApiClient(settings.telegram_bot)
        if settings.telegram_bot.configured
        else _UnavailableTelegramSender()
    )
    worker = ReportingWorker(
        worker_id=os.getenv("REPORTING_WORKER_ID")
        or f"{socket.gethostname()}:{os.getpid()}",
        durable_jobs=DurableJobStore(data_client),
        phase8_store=Phase8Store(
            data_client,
            white_pilots_v9=flags.white_pilots_v9,
        ),
        sender=sender,
        lease_seconds=max(
            5,
            min(3600, int(os.getenv("REPORTING_LEASE_SECONDS", "60"))),
        ),
    )
    poll_seconds = max(
        0.25,
        float(os.getenv("REPORTING_POLL_SECONDS", "2")),
    )
    while True:
        processed = await worker.run_once(trace_id=f"reporting-{uuid4()}")
        if not processed:
            await asyncio.sleep(poll_seconds)


def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    asyncio.run(run())


if __name__ == "__main__":
    main()
