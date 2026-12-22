"""Docker integration test for PDF compilation."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKER_IMAGE = "invox-pdf-test"


def test_format_1_compiles_inside_docker() -> None:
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
distributor = {
    "name": "Sample Distributor",
    "gstin": "29BBBBB0000B1Z5",
    "state_code": "29",
    "billing_address": "2 Distributor Road\\nBengaluru, Karnataka 560002",
    "shipping_address": "",
}
invoice = {"number": "INV-2026-27-0001", "date": "22 Dec 2026", "po_number": "PO-123"}
items = [LineItemInput(
    description="Consulting Services",
    hsn_sac="998311",
    quantity=Decimal("2"),
    unit_price=Decimal("12500"),
    gst_rate=Decimal("18"),
)]
totals = calculate_invoice(
    items,
    seller_state_code="29",
    buyer_state_code="29",
    allowed_rates=(Decimal("18"),),
    round_off_to_rupee=True,
)
context = build_context(company, distributor, invoice, totals.lines, totals)
pdf = compile_pdf(InvoiceFormat.STANDARD, context)
assert pdf.startswith(b"%PDF")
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
