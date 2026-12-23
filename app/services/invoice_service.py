"""Create, revise, list, and fetch immutable invoice versions."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import NotFoundError
from app.db.models.distributor import Distributor
from app.db.models.invoice import Invoice
from app.db.models.invoice_version import InvoiceVersion
from app.domain.gst import InvoiceTotals, LineItemInput, calculate_invoice
from app.schemas.invoice import InvoiceCreate, InvoiceRevise, LineItemIn
from app.services.latex_renderer import build_context
from app.services.numbering import allocate_invoice_number
from app.services.pdf_compiler import compile_pdf
from app.services.storage import delete, presigned_url, upload_pdf


def _payload_model(payload: object, model: type[InvoiceCreate] | type[InvoiceRevise]) -> Any:
    if isinstance(payload, model):
        return payload
    if isinstance(payload, Mapping):
        return model.model_validate(payload)
    raise TypeError("invoice payload must be a mapping or Pydantic model")


def _company_context() -> dict[str, Any]:
    settings = get_settings()
    return {
        "name": settings.company_name,
        "gstin": settings.company_gstin,
        "state_code": settings.company_state_code,
        "address": settings.company_address,
        "bank_account_name": settings.company_name,
        "bank_name": settings.company_bank_name,
        "bank_account": settings.company_bank_account,
        "bank_ifsc": settings.company_bank_ifsc,
        "bank_address": settings.company_bank_branch,
        "signatory": settings.company_signatory,
    }


def _distributor_snapshot(distributor: Distributor) -> dict[str, Any]:
    return {
        "id": str(distributor.id),
        "name": distributor.name,
        "gstin": distributor.gstin,
        "state_code": distributor.state_code,
        "billing_address": distributor.billing_address,
        "shipping_address": distributor.shipping_address,
    }


def _line_item_inputs(line_items: list[LineItemIn]) -> tuple[LineItemInput, ...]:
    return tuple(
        LineItemInput(
            description=item.description,
            hsn_sac=item.hsn_sac,
            quantity=item.quantity,
            unit_price=item.unit_price,
            gst_rate=item.gst_rate,
        )
        for item in line_items
    )


def _calculate(
    line_items: list[LineItemIn],
    seller_state_code: str,
    buyer_state_code: str,
    tax_mode: str | None,
) -> InvoiceTotals:
    settings = get_settings()
    return calculate_invoice(
        _line_item_inputs(line_items),
        seller_state_code=seller_state_code,
        buyer_state_code=buyer_state_code,
        allowed_rates=settings.allowed_gst_rates,
        round_off_to_rupee=settings.round_off_to_rupee,
        is_intra_state=(
            True
            if tax_mode == "intra_state"
            else False
            if tax_mode == "inter_state"
            else None
        ),
    )


def _snapshot_line_items(totals: InvoiceTotals) -> list[dict[str, str]]:
    return [
        {
            "description": line.description,
            "hsn_sac": line.hsn_sac,
            "quantity": str(line.quantity),
            "unit_price": str(line.unit_price),
            "gst_rate": str(line.gst_rate),
            "taxable_value": str(line.taxable_value),
            "cgst": str(line.cgst),
            "sgst": str(line.sgst),
            "igst": str(line.igst),
        }
        for line in totals.lines
    ]


def _invoice_meta(invoice_number: str, payload: InvoiceCreate | InvoiceRevise) -> dict[str, Any]:
    return {
        "number": invoice_number,
        "date": payload.invoice_date.strftime("%d %b %Y"),
        "po_number": payload.po_number,
    }


async def _active_distributor(session: AsyncSession, distributor_id: UUID) -> Distributor:
    result = await session.execute(
        select(Distributor).where(Distributor.id == distributor_id)
    )
    distributor = result.scalar_one_or_none()
    if distributor is None:
        raise NotFoundError(f"Distributor {distributor_id} does not exist")
    if not distributor.is_active:
        raise ValueError(f"Distributor {distributor_id} is inactive")
    return distributor


async def _compile(
    invoice_number: str,
    payload: InvoiceCreate | InvoiceRevise,
    distributor: Distributor,
    totals: InvoiceTotals,
) -> bytes:
    context = build_context(
        _company_context(),
        _distributor_snapshot(distributor),
        _invoice_meta(invoice_number, payload),
        totals.lines,
        totals,
    )
    return compile_pdf(payload.template_format, context)


async def create_invoice(
    session: AsyncSession,
    payload: InvoiceCreate | Mapping[str, object],
) -> Invoice:
    """Create an invoice and its immutable v1 in one database transaction."""
    create_payload = _payload_model(payload, InvoiceCreate)

    uploaded_key: str | None = None
    try:
        async with session.begin():
            distributor = await _active_distributor(
                session,
                create_payload.distributor_id,
            )
            totals = _calculate(
                create_payload.line_items,
                get_settings().company_state_code,
                distributor.state_code,
                create_payload.tax_mode,
            )
            invoice_number = create_payload.invoice_number
            if invoice_number is None:
                invoice_number = await allocate_invoice_number(
                    session,
                    create_payload.invoice_date,
                )
            pdf = await _compile(
                invoice_number,
                create_payload,
                distributor,
                totals,
            )
            object_key = f"invoices/{invoice_number}_v1.pdf"
            await upload_pdf(object_key, pdf)
            uploaded_key = object_key

            invoice = Invoice(
                invoice_number=invoice_number,
                distributor_id=distributor.id,
                latest_version=1,
            )
            session.add(invoice)
            await session.flush()
            version = InvoiceVersion(
                invoice_id=invoice.id,
                version_number=1,
                template_format=create_payload.template_format,
                invoice_date=create_payload.invoice_date,
                po_number=create_payload.po_number,
                distributor_snapshot=_distributor_snapshot(distributor),
                line_items=_snapshot_line_items(totals),
                subtotal=totals.subtotal,
                cgst=totals.cgst,
                sgst=totals.sgst,
                igst=totals.igst,
                round_off=totals.round_off,
                grand_total=totals.grand_total,
                pdf_object_key=object_key,
            )
            session.add(version)
            await session.flush()
    except Exception:
        if uploaded_key is not None:
            try:
                await delete(uploaded_key)
            except Exception as cleanup_error:
                raise RuntimeError(
                    f"Invoice transaction failed and orphan cleanup failed for {uploaded_key}"
                ) from cleanup_error
        raise

    return invoice


async def revise_invoice(
    session: AsyncSession,
    invoice_id: UUID,
    payload: InvoiceRevise | Mapping[str, object],
) -> InvoiceVersion:
    """Create the next immutable version while locking the parent invoice row."""
    revise_payload = _payload_model(payload, InvoiceRevise)
    uploaded_key: str | None = None
    try:
        async with session.begin():
            result = await session.execute(
                select(Invoice)
                .where(Invoice.id == invoice_id)
                .with_for_update()
            )
            invoice = result.scalar_one_or_none()
            if invoice is None:
                raise NotFoundError(f"Invoice {invoice_id} does not exist")

            distributor = await _active_distributor(session, invoice.distributor_id)
            totals = _calculate(
                revise_payload.line_items,
                get_settings().company_state_code,
                distributor.state_code,
                revise_payload.tax_mode,
            )
            next_version = invoice.latest_version + 1
            object_key = f"invoices/{invoice.invoice_number}_v{next_version}.pdf"
            pdf = await _compile(
                invoice.invoice_number,
                revise_payload,
                distributor,
                totals,
            )
            await upload_pdf(object_key, pdf)
            uploaded_key = object_key

            version = InvoiceVersion(
                invoice_id=invoice.id,
                version_number=next_version,
                template_format=revise_payload.template_format,
                invoice_date=revise_payload.invoice_date,
                po_number=revise_payload.po_number,
                distributor_snapshot=_distributor_snapshot(distributor),
                line_items=_snapshot_line_items(totals),
                subtotal=totals.subtotal,
                cgst=totals.cgst,
                sgst=totals.sgst,
                igst=totals.igst,
                round_off=totals.round_off,
                grand_total=totals.grand_total,
                pdf_object_key=object_key,
            )
            session.add(version)
            invoice.latest_version = next_version
            await session.flush()
    except Exception:
        if uploaded_key is not None:
            try:
                await delete(uploaded_key)
            except Exception as cleanup_error:
                raise RuntimeError(
                    f"Invoice transaction failed and orphan cleanup failed for {uploaded_key}"
                ) from cleanup_error
        raise

    return version


async def list_invoices(session: AsyncSession) -> list[Invoice]:
    """List invoices newest first."""
    result = await session.execute(select(Invoice).order_by(Invoice.created_at.desc()))
    return list(result.scalars().all())


async def get_invoice(session: AsyncSession, invoice_id: UUID) -> Invoice:
    """Fetch an invoice header."""
    invoice = await session.get(Invoice, invoice_id)
    if invoice is None:
        raise NotFoundError(f"Invoice {invoice_id} does not exist")
    return invoice


async def list_versions(
    session: AsyncSession,
    invoice_id: UUID,
) -> list[InvoiceVersion]:
    """List all immutable versions for an invoice."""
    await get_invoice(session, invoice_id)
    result = await session.execute(
        select(InvoiceVersion)
        .where(InvoiceVersion.invoice_id == invoice_id)
        .order_by(InvoiceVersion.version_number)
    )
    return list(result.scalars().all())


async def get_version(
    session: AsyncSession,
    invoice_id: UUID,
    version_number: int,
) -> InvoiceVersion:
    """Fetch one immutable invoice version."""
    result = await session.execute(
        select(InvoiceVersion).where(
            InvoiceVersion.invoice_id == invoice_id,
            InvoiceVersion.version_number == version_number,
        )
    )
    version = result.scalar_one_or_none()
    if version is None:
        raise NotFoundError(
            f"Invoice {invoice_id} version {version_number} does not exist"
        )
    return version


async def get_download_url(
    session: AsyncSession,
    invoice_id: UUID,
    version_number: int | None = None,
) -> str:
    """Return a presigned download URL for one version."""
    if version_number is None:
        invoice_result = await session.execute(
            select(Invoice).where(Invoice.id == invoice_id)
        )
        invoice = invoice_result.scalar_one_or_none()
        if invoice is None:
            raise NotFoundError(f"Invoice {invoice_id} does not exist")
        version_number = invoice.latest_version

    version = await get_version(session, invoice_id, version_number)
    return await presigned_url(version.pdf_object_key)
