"""Render a sample invoice for a selected format."""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.domain.enums import TEMPLATE_FILENAMES, InvoiceFormat  # noqa: E402
from app.domain.gst import LineItemInput, calculate_invoice  # noqa: E402
from app.services.latex_renderer import build_context  # noqa: E402
from app.services.pdf_compiler import compile_pdf  # noqa: E402


def _sample_context() -> dict[str, object]:
    company = {
        "name": "Example Private Limited",
        "gstin": "29AAAAA0000A1Z5",
        "state_code": "29",
        "address": "1 Example Street\nBengaluru, Karnataka 560001",
        "phone": "+91 80 1234 5678",
        "email": "accounts@example.test",
        "bank_account_name": "Example Private Limited",
        "bank_name": "Example Bank",
        "bank_ifsc": "EXAM0000001",
        "bank_account": "000000000000",
        "bank_address": "Bengaluru",
        "signatory": "Authorised Signatory",
        "terms": ["Payment due within 30 days.", "Please quote the invoice number."],
    }
    distributor = {
        "name": "Sample Distributor",
        "gstin": "29BBBBB0000B1Z5",
        "state_code": "29",
        "billing_address": "2 Distributor Road\nBengaluru, Karnataka 560002",
        "shipping_address": "3 Warehouse Lane\nBengaluru, Karnataka 560003",
    }
    invoice = {
        "number": "INV-2026-27-0001",
        "date": "22 Dec 2026",
        "po_number": "PO-123",
    }
    items = [
        LineItemInput(
            description="Consulting Services",
            hsn_sac="998311",
            quantity=Decimal("2"),
            unit_price=Decimal("12500.25"),
            gst_rate=Decimal("18"),
        ),
        LineItemInput(
            description="Annual Support",
            hsn_sac="998313",
            quantity=Decimal("1"),
            unit_price=Decimal("5000"),
            gst_rate=Decimal("18"),
        ),
    ]
    totals = calculate_invoice(
        items,
        seller_state_code="29",
        buyer_state_code="29",
        allowed_rates=(Decimal("18"),),
        round_off_to_rupee=True,
    )
    return build_context(company, distributor, invoice, totals.lines, totals)


def main() -> None:
    """Compile a sample invoice for a chosen format."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--format",
        choices=[item.value for item in InvoiceFormat],
        required=True,
        help="invoice format to render",
    )
    args = parser.parse_args()

    invoice_format = InvoiceFormat(args.format)
    output_dir = Path("./out")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / (
        TEMPLATE_FILENAMES[invoice_format].removesuffix(".tex") + ".pdf"
    )
    output_path.write_bytes(compile_pdf(invoice_format, _sample_context()))
    print(output_path)


if __name__ == "__main__":
    main()
