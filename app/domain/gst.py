"""Pure Decimal GST calculator."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Iterable

CENT = Decimal("0.01")
RUPEE = Decimal("1")
ZERO = Decimal("0")
ZERO_MONEY = Decimal("0.00")


@dataclass(frozen=True)
class LineItemInput:
    description: str
    hsn_sac: str
    quantity: Decimal
    unit_price: Decimal
    gst_rate: Decimal


@dataclass(frozen=True)
class LineItemTotals:
    description: str
    hsn_sac: str
    quantity: Decimal
    unit_price: Decimal
    gst_rate: Decimal
    taxable_value: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal


@dataclass(frozen=True)
class InvoiceTotals:
    lines: tuple[LineItemTotals, ...]
    subtotal: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    round_off: Decimal
    grand_total: Decimal


def _is_decimal(value: object) -> bool:
    return isinstance(value, Decimal)


def _multiply(left: Decimal, right: Decimal) -> Decimal:
    precision = max(28, len(left.as_tuple().digits) + len(right.as_tuple().digits) + 2)
    with localcontext() as context:
        context.prec = precision
        return left * right


def _divide(value: Decimal, divisor: Decimal) -> Decimal:
    precision = max(28, len(value.as_tuple().digits) + len(divisor.as_tuple().digits) + 10)
    with localcontext() as context:
        context.prec = precision
        return value / divisor


def _quantize(value: Decimal, quantum: Decimal) -> Decimal:
    required_precision = max(
        28,
        len(value.as_tuple().digits),
        value.adjusted() + abs(quantum.as_tuple().exponent) + 2,
    )
    with localcontext() as context:
        context.prec = required_precision
        return value.quantize(quantum, rounding=ROUND_HALF_UP)


def _sum_money(values: Iterable[Decimal]) -> Decimal:
    amounts = tuple(values)
    required_precision = max(
        28,
        max((amount.adjusted() for amount in amounts), default=0) + 4 + len(str(len(amounts))),
    )
    with localcontext() as context:
        context.prec = required_precision
        return sum(amounts, ZERO_MONEY)


def calculate_invoice(
    items: Iterable[LineItemInput],
    seller_state_code: str,
    buyer_state_code: str,
    allowed_rates: Iterable[Decimal],
    round_off_to_rupee: bool,
    is_intra_state: bool | None = None,
) -> InvoiceTotals:
    """Calculate invoice totals using per-line GST rounding."""
    item_list = tuple(items)
    if not item_list:
        raise ValueError("at least one invoice line is required")

    rates = tuple(allowed_rates)
    line_totals: list[LineItemTotals] = []

    for item in item_list:
        values = (item.quantity, item.unit_price, item.gst_rate)
        if not all(_is_decimal(value) for value in values):
            raise ValueError("quantity, unit_price and gst_rate must be Decimal")
        if not all(value.is_finite() for value in values):
            raise ValueError("quantity, unit_price and gst_rate must be finite")
        if item.quantity <= ZERO:
            raise ValueError("quantity must be greater than zero")
        if item.unit_price < ZERO:
            raise ValueError("unit_price must be non-negative")
        if item.gst_rate not in rates:
            raise ValueError("gst_rate is not allowed")

        taxable = _quantize(_multiply(item.quantity, item.unit_price), CENT)
        intra_state = (
            seller_state_code == buyer_state_code
            if is_intra_state is None
            else is_intra_state
        )
        if intra_state:
            tax = _quantize(_divide(_multiply(taxable, item.gst_rate), Decimal("200")), CENT)
            cgst = sgst = tax
            igst = ZERO_MONEY
        else:
            cgst = sgst = ZERO_MONEY
            igst = _quantize(
                _divide(_multiply(taxable, item.gst_rate), Decimal("100")),
                CENT,
            )

        line_totals.append(
            LineItemTotals(
                description=item.description,
                hsn_sac=item.hsn_sac,
                quantity=item.quantity,
                unit_price=item.unit_price,
                gst_rate=item.gst_rate,
                taxable_value=taxable,
                cgst=cgst,
                sgst=sgst,
                igst=igst,
            )
        )

    subtotal = _quantize(_sum_money(line.taxable_value for line in line_totals), CENT)
    cgst = _quantize(_sum_money(line.cgst for line in line_totals), CENT)
    sgst = _quantize(_sum_money(line.sgst for line in line_totals), CENT)
    igst = _quantize(_sum_money(line.igst for line in line_totals), CENT)

    grand_total = _quantize(
        _sum_money((subtotal, cgst, sgst, igst)),
        CENT,
    )
    round_off = ZERO_MONEY
    if round_off_to_rupee:
        rounded_grand_total = _quantize(grand_total, RUPEE)
        round_off = _quantize(rounded_grand_total - grand_total, CENT)
        grand_total = _quantize(_sum_money((grand_total, round_off)), CENT)

    return InvoiceTotals(
        lines=tuple(line_totals),
        subtotal=subtotal,
        cgst=cgst,
        sgst=sgst,
        igst=igst,
        round_off=round_off,
        grand_total=grand_total,
    )
