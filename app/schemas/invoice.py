"""Invoice request and response schemas.

Fields are not defined yet.
"""

from pydantic import BaseModel


class LineItemIn(BaseModel):
    """One invoice line submitted by the client."""


class InvoiceCreate(BaseModel):
    """Payload for creating the first version of an invoice."""


class InvoiceRevise(BaseModel):
    """Payload for issuing a new version of an existing invoice."""


class InvoiceOut(BaseModel):
    """Invoice returned by the API."""
