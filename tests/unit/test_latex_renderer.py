"""Unit tests for invoice LaTeX rendering."""

from decimal import Decimal

from app.domain.enums import InvoiceFormat
from app.services.latex_renderer import build_context, render_template


def _context(shipping_address: str | None) -> dict[str, object]:
    return build_context(
        {
            "name": "Seller",
            "gstin": "29AAAAA0000A1Z5",
            "state_code": "29",
            "address": "Seller address",
            "bank_account_name": "Seller",
            "bank_name": "Bank",
            "bank_account": "123456",
            "bank_ifsc": "BANK0001",
            "bank_address": "Bank address",
        },
        {
            "name": "Buyer",
            "gstin": "29BBBBB0000B1Z5",
            "state_code": "29",
            "billing_address": "Billing address",
            "shipping_address": shipping_address,
        },
        {"number": "INV-1", "date": "23 Dec 2026"},
        [],
        {
            "subtotal": Decimal("0"),
            "cgst": Decimal("0"),
            "sgst": Decimal("0"),
            "igst": Decimal("0"),
            "round_off": Decimal("0"),
            "grand_total": Decimal("0"),
        },
    )


def test_ship_to_is_hidden_when_address_is_null_or_empty() -> None:
    for invoice_format in InvoiceFormat:
        for shipping_address in (None, ""):
            rendered = render_template(invoice_format, _context(shipping_address))

            assert "Ship To:" not in rendered


def test_ship_to_is_rendered_below_bill_to_when_address_is_present() -> None:
    for invoice_format in InvoiceFormat:
        rendered = render_template(invoice_format, _context("Shipping address"))

        bill_to_index = rendered.index(r"\textbf{Bill To:}")
        ship_to_index = rendered.index(r"\textbf{Ship To:}")
        assert bill_to_index < ship_to_index
        assert r"\par\vspace{8pt}" in rendered
