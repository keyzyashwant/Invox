"""Invoice request and response schemas."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import InvoiceFormat
from app.schemas.common import Money


class LineItemIn(BaseModel):
    """One invoice line submitted by the client."""

    description: str
    hsn_sac: str
    quantity: Decimal = Field(gt=0)
    unit_price: Money = Field(ge=0)
    gst_rate: Decimal


class InvoiceCreate(BaseModel):
    """Payload for creating the first version of an invoice."""

    distributor_id: UUID
    invoice_date: date
    po_number: str | None = Field(default=None, max_length=100)
    template_format: InvoiceFormat
    line_items: Annotated[list[LineItemIn], Field(min_length=1)]


class InvoiceRevise(BaseModel):
    """Payload for issuing a new version of an existing invoice."""

    invoice_date: date
    po_number: str | None = Field(default=None, max_length=100)
    template_format: InvoiceFormat
    line_items: Annotated[list[LineItemIn], Field(min_length=1)]


class InvoiceOut(BaseModel):
    """Invoice returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    invoice_number: str
    distributor_id: UUID
    latest_version: int
    created_at: datetime
