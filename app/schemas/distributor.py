"""Distributor request and response schemas."""

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import Gstin, StateCode


class _DistributorBase(BaseModel):
    @model_validator(mode="after")
    def validate_state_code_matches_gstin(self) -> Self:
        gstin = getattr(self, "gstin", None)
        state_code = getattr(self, "state_code", None)
        if gstin is not None and state_code is not None and gstin[:2] != state_code:
            raise ValueError("GSTIN state code must match state_code")
        return self


class DistributorCreate(_DistributorBase):
    """Payload for creating a distributor."""

    name: str = Field(min_length=1)
    gstin: Gstin
    state_code: StateCode
    billing_address: str = Field(min_length=1)
    shipping_address: str | None = None


class DistributorUpdate(_DistributorBase):
    """Payload for updating a distributor."""

    name: str | None = Field(default=None, min_length=1)
    gstin: Gstin | None = None
    state_code: StateCode | None = None
    billing_address: str | None = Field(default=None, min_length=1)
    shipping_address: str | None = None
    is_active: bool | None = None


class DistributorOut(_DistributorBase):
    """Distributor returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    gstin: Gstin
    state_code: StateCode
    billing_address: str
    shipping_address: str | None
    is_active: bool
    created_at: datetime
