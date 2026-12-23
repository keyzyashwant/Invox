"""Invoice request and response schemas."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from app.domain.enums import InvoiceFormat
from app.schemas.common import Money

JsonDecimal = Annotated[
    Decimal,
    PlainSerializer(str, return_type=str, when_used="json"),
]


class LineItemIn(BaseModel):
    """One invoice line submitted by the client."""

    description: str = Field(min_length=1)
    hsn_sac: str = Field(min_length=1)
    quantity: Decimal = Field(gt=0, allow_inf_nan=False)
    unit_price: Money = Field(ge=0, allow_inf_nan=False)
    gst_rate: Decimal = Field(ge=0, allow_inf_nan=False)


class InvoiceCreate(BaseModel):
    """Payload for creating the first version of an invoice."""

    distributor_id: UUID
    invoice_date: date
    invoice_number: str | None = Field(default=None, max_length=20)
    tax_mode: Literal["intra_state", "inter_state"] | None = None
    po_number: str | None = Field(default=None, max_length=100)
    template_format: InvoiceFormat
    line_items: Annotated[list[LineItemIn], Field(min_length=1)]


class InvoiceRevise(BaseModel):
    """Payload for issuing a new version of an existing invoice."""

    invoice_date: date
    tax_mode: Literal["intra_state", "inter_state"] | None = None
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


class InvoiceVersionOut(BaseModel):
    """One immutable invoice version returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    invoice_id: UUID
    version_number: int
    template_format: InvoiceFormat
    invoice_date: date
    po_number: str | None
    distributor_snapshot: dict[str, Any]
    line_items: list[dict[str, Any]]
    subtotal: JsonDecimal
    cgst: JsonDecimal
    sgst: JsonDecimal
    igst: JsonDecimal
    round_off: JsonDecimal
    grand_total: JsonDecimal
    pdf_object_key: str
    created_at: datetime
