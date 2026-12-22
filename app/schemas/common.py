"""Shared schema types: GSTIN, state code, and money."""

from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, Field

GSTIN_PATTERN = r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$"


def _validate_gstin(value: str) -> str:
    import re

    if re.fullmatch(GSTIN_PATTERN, value) is None:
        raise ValueError("invalid GSTIN")
    return value


Gstin = Annotated[
    str,
    Field(description="15-character GSTIN"),
    AfterValidator(_validate_gstin),
]
StateCode = Annotated[
    str,
    Field(
        min_length=2,
        max_length=2,
        pattern=r"^[0-9]{2}$",
        description="GST state code",
    ),
]
Money = Annotated[
    Decimal,
    Field(
        max_digits=12,
        decimal_places=2,
        description="Currency amount with paise precision",
    ),
]
