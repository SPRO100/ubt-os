"""Versioned FastAPI gateway for the incremental UBT OS migration."""

from ubt_os.api.app import create_app

__all__ = ["create_app"]
