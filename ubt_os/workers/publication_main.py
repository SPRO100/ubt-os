"""Точка входа feature-flagged worker Publication Service Phase 6."""
from __future__ import annotations

import asyncio
import logging
import os
import socket
from uuid import uuid4

import httpx

from ubt_os.api.settings import GatewaySettings
from ubt_os.core.feature_flags import env_flag
from ubt_os.services.publication import PublicationStore
from ubt_os.services.publication_adapters import PublicationAdapterRegistry
from ubt_os.services.supabase_data import SupabaseDataClient
from ubt_os.workers.publication import PublicationWorker

logger = logging.getLogger("ubt_os.workers.publication")


async def _telegram_alert(message: str) -> None:
    token = os.getenv("TELEGRAM_ALERT_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    if not token or not chat_id:
        logger.error("Telegram alert is not configured")
        return
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat_id, "text": message},
            )
            response.raise_for_status()
    except httpx.HTTPError:
        logger.error("Telegram publication alert failed")


async def run() -> None:
    if not env_flag("PUBLICATION_V6"):
        logger.info("Publication worker is disabled by PUBLICATION_V6")
        return
    settings = GatewaySettings.from_env()
    store = PublicationStore(SupabaseDataClient(settings.supabase_data))
    registry = PublicationAdapterRegistry()
    worker = PublicationWorker(
        worker_id=os.getenv("PUBLICATION_WORKER_ID")
        or f"{socket.gethostname()}:{os.getpid()}",
        store=store,
        adapters=registry,
        lease_seconds=max(
            5,
            min(3600, int(os.getenv("PUBLICATION_LEASE_SECONDS", "60"))),
        ),
        alert_sender=_telegram_alert,
    )
    poll_seconds = max(
        0.25,
        float(os.getenv("PUBLICATION_POLL_SECONDS", "2")),
    )
    while True:
        processed = await worker.run_once(trace_id=f"publication-{uuid4()}")
        if not processed:
            await asyncio.sleep(poll_seconds)


def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    asyncio.run(run())


if __name__ == "__main__":
    main()
