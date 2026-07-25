"""Run the API v1 gateway with Uvicorn."""
from __future__ import annotations

import os

import uvicorn

from ubt_os.core.logging_config import setup_logging


def main() -> None:
    setup_logging()
    uvicorn.run(
        "ubt_os.api.app:app",
        host=os.getenv("API_HOST", "0.0.0.0"),  # nosec B104 - internal Docker service behind nginx
        port=int(os.getenv("API_PORT", "8081")),
        proxy_headers=False,
        server_header=False,
    )


if __name__ == "__main__":
    main()
