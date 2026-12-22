"""Docker integration test for PDF compilation."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKER_IMAGE = "invox-pdf-test"


def test_every_format_compiles_inside_docker() -> None:
    if shutil.which("docker") is None:
        pytest.skip("Docker is unavailable")

    docker_info = subprocess.run(
        ["docker", "info"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if docker_info.returncode != 0:
        pytest.skip("Docker daemon is unavailable")

    build = subprocess.run(
        ["docker", "build", "-t", DOCKER_IMAGE, "."],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert build.returncode == 0, build.stdout + build.stderr

    code = """
from decimal import Decimal
from app.domain.enums import InvoiceFormat
from app.domain.gst import LineItemInput, calculate_invoice
from app.services.latex_renderer import build_context
from app.services.pdf_compiler import compile_pdf

company = {
    "name": "Example Private Limited",
    "gstin": "29AAAAA0000A1Z5",
    "state_code": "29",
    "address": "1 Example Street\\nBengaluru, Karnataka 560001",
    "phone": "+91 80 1234 5678",
    "email": "accounts@example.test",
    "bank_account_name": "Example Private Limited",
    "bank_name": "Example Bank",
    "bank_ifsc": "EXAM0000001",
    "bank_account": "000000000000",
    "bank_address": "Bengaluru",
    "signatory": "Authorised Signatory",
    "terms": ["Payment due within 30 days."],
}
invoice = {"number": "INV-2026-27-0001", "date": "22 Dec 2026", "po_number": "PO-123"}

def make_context(buyer_state, item_count):
    distributor = {
        "name": "Sample Distributor",
        "gstin": buyer_state + "BBBBB0000B1Z5",
        "state_code": buyer_state,
        "billing_address": "2 Distributor Road\\nBengaluru, Karnataka 560002",
        "shipping_address": "3 Warehouse Lane\\nBengaluru, Karnataka 560003",
    }
    items = [
        LineItemInput(
            description="Unloading charges" if index == 0 else "Consulting Services",
            hsn_sac="998311",
            quantity=Decimal("1"),
            unit_price=Decimal("12500") if index == 0 else Decimal("100"),
            gst_rate=Decimal("18"),
        )
        for index in range(item_count)
    ]
    totals = calculate_invoice(
        items,
        seller_state_code="29",
        buyer_state_code=buyer_state,
        allowed_rates=(Decimal("18"),),
        round_off_to_rupee=True,
    )
    return build_context(company, distributor, invoice, totals.lines, totals)

for invoice_format in InvoiceFormat:
    for buyer_state in ("29", "27"):
        pdf = compile_pdf(invoice_format, make_context(buyer_state, 2))
        assert pdf.startswith(b"%PDF")

    long_pdf = compile_pdf(invoice_format, make_context("29", 25))
    assert long_pdf.startswith(b"%PDF")
    page_count = long_pdf.count(b"/Type /Page") - long_pdf.count(b"/Type /Pages")
    assert page_count >= 2, (invoice_format, page_count)
"""
    run = subprocess.run(
        ["docker", "run", "--rm", DOCKER_IMAGE, "python", "-c", code],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
