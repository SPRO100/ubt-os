"""Versioned FastAPI gateway for the incremental UBT OS migration."""
from __future__ import annotations

from typing import Any

__all__ = ["create_app"]


def __getattr__(name: str) -> Any:
    """Keep the convenience export without importing the whole app eagerly."""
    if name == "create_app":
        from ubt_os.api.app import create_app

        return create_app
    raise AttributeError(name)
