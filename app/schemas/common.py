"""Shared schema types: GSTIN, state code, and money.

GSTIN and state-code validators are not implemented yet.
"""

from decimal import Decimal
from typing import Annotated

from pydantic import Field

Gstin = Annotated[str, Field(description="15-character GSTIN")]
StateCode = Annotated[str, Field(min_length=2, max_length=2, description="GST state code")]
Money = Annotated[Decimal, Field(description="Currency amount with paise precision")]
