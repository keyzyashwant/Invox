"""Distributor request and response schemas.

Fields are not defined yet.
"""

from pydantic import BaseModel


class DistributorCreate(BaseModel):
    """Payload for creating a distributor."""


class DistributorUpdate(BaseModel):
    """Payload for updating a distributor."""


class DistributorOut(BaseModel):
    """Distributor returned by the API."""
