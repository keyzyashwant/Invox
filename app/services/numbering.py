"""Atomic financial-year invoice number allocation."""

from __future__ import annotations

from datetime import date

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.invoice_counter import InvoiceCounter


def financial_year(invoice_date: date) -> str:
    """Return the April-March financial year containing ``invoice_date``."""
    start_year = invoice_date.year if invoice_date.month >= 4 else invoice_date.year - 1
    return f"{start_year}-{str(start_year + 1)[-2:]}"


async def allocate_invoice_number(session: AsyncSession, invoice_date: date) -> str:
    """Atomically allocate the next invoice number for the invoice's financial year."""
    year = financial_year(invoice_date)
    statement = (
        insert(InvoiceCounter)
        .values(financial_year=year, last_number=1)
        .on_conflict_do_update(
            index_elements=[InvoiceCounter.financial_year],
            set_={"last_number": InvoiceCounter.last_number + 1},
        )
        .returning(InvoiceCounter.last_number)
    )
    result = await session.execute(statement)
    sequence = result.scalar_one()
    return f"INV-{year}-{sequence:04d}"
