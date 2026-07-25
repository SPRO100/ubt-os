"""Shared server-side database client factory."""
from __future__ import annotations

import os
from typing import Any


def get_db() -> Any:
    """Create a Supabase service-role client lazily."""
    from supabase import create_client

    return create_client(
        os.environ["SUPABASE_URL"],
        os.environ["SUPABASE_SERVICE_KEY"],
    )
