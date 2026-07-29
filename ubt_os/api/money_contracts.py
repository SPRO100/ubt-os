"""Shared money contracts for canonical UBT-OS API surfaces."""
from typing import Annotated

from pydantic import Field


CurrencyCode = Annotated[
    str,
    Field(
        min_length=3,
        max_length=12,
        pattern=r"^[A-Z0-9]{3,12}$",
        description="Uppercase bounded currency or settlement-asset code",
    ),
]
BASE_CURRENCY_CODES = ("USDT", "USD", "RUB")
