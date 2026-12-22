"""Jinja2 environment, LaTeX escaping, and invoice template context."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.domain.enums import TEMPLATE_FILENAMES, InvoiceFormat
from app.domain.numbers import amount_in_words

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "templates" / "latex"

LATEX_ESCAPE_MAP = str.maketrans(
    {
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
        "\\": r"\textbackslash{}",
    }
)


def escape_latex(value: object) -> str:
    """Escape a dynamic value for use in LaTeX text."""
    return str(value).translate(LATEX_ESCAPE_MAP)


def escape_latex_address(value: object) -> str:
    """Escape a multi-line address and join lines with a LaTeX line break."""
    return r"\\".join(escape_latex(line) for line in str(value).splitlines())


def _as_mapping(value: object) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if hasattr(value, "__dict__"):
        return vars(value).copy()
    raise TypeError(f"expected a mapping or object, got {type(value).__name__}")


def _get(value: object, key: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default)


def _split_address(value: object) -> list[str]:
    return str(value).splitlines() if value is not None else []


def _decimal(value: object, default: Decimal = Decimal("0")) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None:
        return default
    return Decimal(str(value))


def _normalize_company(company: object) -> dict[str, Any]:
    source = _as_mapping(company)
    address = _get(source, "address", "")
    address_lines = _get(source, "address_lines")
    if address_lines is None:
        address_lines = _split_address(address)

    bank_source = _get(source, "bank", {})
    bank = _as_mapping(bank_source) if bank_source else {}
    bank_name = _get(bank, "bank_name", _get(source, "bank_name", ""))
    account_name = _get(
        bank,
        "account_name",
        _get(source, "bank_account_name", _get(source, "name", "")),
    )
    account_no = _get(
        bank,
        "account_no",
        _get(source, "bank_account", _get(source, "bank_account_number", "")),
    )
    ifsc = _get(bank, "ifsc", _get(source, "bank_ifsc", ""))
    bank_address = _get(bank, "address", _get(source, "bank_address", ""))

    return {
        **source,
        "name": _get(source, "name", ""),
        "gstin": _get(source, "gstin", ""),
        "state_code": _get(source, "state_code", ""),
        "address": address,
        "address_lines": address_lines,
        "phone": _get(source, "phone", ""),
        "email": _get(source, "email", ""),
        "terms": _get(source, "terms", []) or [],
        "signatory": _get(source, "signatory", ""),
        "bank": {
            "account_name": account_name,
            "bank_name": bank_name,
            "ifsc": ifsc,
            "account_no": account_no,
            "address": bank_address,
        },
    }


def _normalize_distributor(distributor_snapshot: object) -> dict[str, Any]:
    source = _as_mapping(distributor_snapshot)
    billing_address = _get(source, "billing_address", "")
    shipping_address = _get(source, "shipping_address", "")
    billing_lines = _get(source, "billing_lines")
    shipping_lines = _get(source, "shipping_lines")
    if billing_lines is None:
        billing_lines = _split_address(billing_address)
    if shipping_lines is None:
        shipping_lines = _split_address(shipping_address)

    return {
        **source,
        "name": _get(source, "name", ""),
        "gstin": _get(source, "gstin", ""),
        "state_code": _get(source, "state_code", ""),
        "billing_address": billing_address,
        "billing_lines": billing_lines,
        "shipping_address": shipping_address,
        "shipping_lines": shipping_lines,
    }


def _normalize_invoice(invoice_meta: object) -> dict[str, Any]:
    source = _as_mapping(invoice_meta)
    return {
        **source,
        "number": _get(source, "number", _get(source, "invoice_number", "")),
        "date": _get(source, "date", _get(source, "invoice_date", "")),
        "po_number": _get(source, "po_number", ""),
    }


def _normalize_item(item: object) -> dict[str, Any]:
    source = _as_mapping(item)
    quantity = _get(source, "quantity", Decimal("0"))
    unit_price = _get(source, "unit_price", Decimal("0"))
    gst_rate = _get(source, "gst_rate", Decimal("0"))
    taxable_value = _get(source, "taxable_value", _get(source, "amount", Decimal("0")))
    cgst = _get(source, "cgst", _get(source, "cgst_amount", Decimal("0")))
    sgst = _get(source, "sgst", _get(source, "sgst_amount", Decimal("0")))
    igst = _get(source, "igst", _get(source, "igst_amount", Decimal("0")))
    total = _get(
        source,
        "total",
        _decimal(taxable_value) + _decimal(cgst) + _decimal(sgst) + _decimal(igst),
    )

    return {
        **source,
        "description": _get(source, "description", ""),
        "hsn": _get(source, "hsn", _get(source, "hsn_sac", "")),
        "quantity": quantity,
        "unit": _get(source, "unit", "Nos"),
        "unit_price": unit_price,
        "amount": taxable_value,
        "taxable_value": taxable_value,
        "cgst_rate": _get(source, "cgst_rate", _decimal(gst_rate) / Decimal("2")),
        "cgst_amount": cgst,
        "sgst_rate": _get(source, "sgst_rate", _decimal(gst_rate) / Decimal("2")),
        "sgst_amount": sgst,
        "igst_rate": _get(source, "igst_rate", gst_rate),
        "igst_amount": igst,
        "total": total,
    }


def _normalize_totals(totals: object, is_intra_state: bool) -> dict[str, Any]:
    source = _as_mapping(totals)
    subtotal = _get(source, "subtotal", Decimal("0"))
    cgst = _get(source, "cgst", Decimal("0"))
    sgst = _get(source, "sgst", Decimal("0"))
    igst = _get(source, "igst", Decimal("0"))
    round_off = _get(source, "round_off", Decimal("0"))
    grand_total = _get(source, "grand_total", Decimal("0"))

    return {
        **source,
        "subtotal": subtotal,
        "cgst": cgst,
        "sgst": sgst,
        "igst": igst,
        "round_off": round_off,
        "grand_total": grand_total,
        "is_intra_state": _get(source, "is_intra_state", is_intra_state),
    }


def build_context(
    company: object,
    distributor_snapshot: object,
    invoice_meta: object,
    items: object,
    totals: object,
) -> dict[str, Any]:
    """Build the normalized context consumed by every LaTeX template."""
    normalized_company = _normalize_company(company)
    normalized_distributor = _normalize_distributor(distributor_snapshot)
    normalized_items = [_normalize_item(item) for item in items]
    normalized_totals = _as_mapping(totals)

    company_state = str(normalized_company["state_code"])
    distributor_state = str(normalized_distributor["state_code"])
    if company_state and distributor_state:
        is_intra_state = company_state == distributor_state
    else:
        is_intra_state = bool(
            _decimal(_get(normalized_totals, "cgst"))
            or _decimal(_get(normalized_totals, "sgst"))
        )

    normalized_totals = _normalize_totals(totals, is_intra_state)
    grand_total = _decimal(normalized_totals["grand_total"])
    words = _get(normalized_totals, "amount_in_words") or amount_in_words(grand_total)
    normalized_totals["amount_in_words"] = words

    return {
        "company": normalized_company,
        "distributor": normalized_distributor,
        "invoice": _normalize_invoice(invoice_meta),
        "items": normalized_items,
        "totals": normalized_totals,
        "amount_in_words": words,
    }


def create_environment() -> Environment:
    """Create the strict Jinja2 environment used for LaTeX templates."""
    environment = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=False,
        undefined=StrictUndefined,
        block_start_string=r"\BLOCK{",
        block_end_string="}",
        variable_start_string=r"\VAR{",
        variable_end_string="}",
        comment_start_string=r"\#{",
        comment_end_string="}",
        line_statement_prefix="%%",
        line_comment_prefix="%#",
        keep_trailing_newline=True,
    )
    environment.filters["escape_latex"] = escape_latex
    environment.filters["tex"] = escape_latex
    environment.filters["escape_latex_address"] = escape_latex_address
    environment.filters["latex_address"] = escape_latex_address
    return environment


ENVIRONMENT = create_environment()


def render_template(format: InvoiceFormat | str, context: Mapping[str, Any]) -> str:
    """Render a format to a complete LaTeX document."""
    invoice_format = format if isinstance(format, InvoiceFormat) else InvoiceFormat(format)
    template = ENVIRONMENT.get_template(TEMPLATE_FILENAMES[invoice_format])
    return template.render(**context)
