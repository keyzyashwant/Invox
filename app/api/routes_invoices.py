"""Invoice JSON API."""

from uuid import UUID

from fastapi import APIRouter, Depends, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import get_db
from app.schemas.invoice import (
    InvoiceCreate,
    InvoiceOut,
    InvoiceRevise,
    InvoiceVersionOut,
)
from app.services.invoice_service import (
    create_invoice,
    get_download_url,
    get_invoice,
    list_invoices,
    list_versions,
    revise_invoice,
)

router = APIRouter(prefix="/api/invoices", tags=["invoices"])


@router.post("", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
async def create(
    payload: InvoiceCreate,
    session: AsyncSession = Depends(get_db),
) -> InvoiceOut:
    return InvoiceOut.model_validate(await create_invoice(session, payload))


@router.post(
    "/{invoice_id}/revisions",
    response_model=InvoiceVersionOut,
    status_code=status.HTTP_201_CREATED,
)
async def revise(
    invoice_id: UUID,
    payload: InvoiceRevise,
    session: AsyncSession = Depends(get_db),
) -> InvoiceVersionOut:
    return InvoiceVersionOut.model_validate(
        await revise_invoice(session, invoice_id, payload)
    )


@router.get("", response_model=list[InvoiceOut])
async def list_all(
    session: AsyncSession = Depends(get_db),
) -> list[InvoiceOut]:
    invoices = await list_invoices(session)
    return [InvoiceOut.model_validate(invoice) for invoice in invoices]


@router.get("/{invoice_id}", response_model=InvoiceOut)
async def get(
    invoice_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> InvoiceOut:
    return InvoiceOut.model_validate(await get_invoice(session, invoice_id))


@router.get("/{invoice_id}/versions", response_model=list[InvoiceVersionOut])
async def versions(
    invoice_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> list[InvoiceVersionOut]:
    version_list = await list_versions(session, invoice_id)
    return [
        InvoiceVersionOut.model_validate(version) for version in version_list
    ]


@router.get("/{invoice_id}/versions/{version_number}/pdf")
async def pdf(
    invoice_id: UUID,
    version_number: int,
    session: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    url = await get_download_url(session, invoice_id, version_number)
    return RedirectResponse(url=url, status_code=status.HTTP_302_FOUND)
