"""GST totals: intra-state CGST/SGST, inter-state IGST, and rupee round-off."""

from decimal import Decimal

import pytest

from app.domain.gst import LineItemInput, calculate_invoice

ALLOWED = (Decimal("0"), Decimal("5"), Decimal("12"), Decimal("18"), Decimal("28"))


def _item(
    price: str,
    rate: str,
    quantity: str = "1",
    description: str = "Item",
    hsn_sac: str = "9983",
) -> LineItemInput:
    return LineItemInput(
        description=description,
        hsn_sac=hsn_sac,
        quantity=Decimal(quantity),
        unit_price=Decimal(price),
        gst_rate=Decimal(rate),
    )


def _assert_money_scale(total) -> None:
    money = [total.subtotal, total.cgst, total.sgst, total.igst, total.round_off, total.grand_total]
    for line in total.lines:
        money.extend([line.taxable_value, line.cgst, line.sgst, line.igst])
    for amount in money:
        assert isinstance(amount, Decimal)
        assert amount.as_tuple().exponent == -2


def test_intra_state_splits_tax_equally_between_cgst_and_sgst() -> None:
    total = calculate_invoice([_item("100", "18", quantity="2")], "29", "29", ALLOWED, False)

    assert len(total.lines) == 1
    line = total.lines[0]
    assert line.taxable_value == Decimal("200.00")
    assert line.cgst == Decimal("18.00")
    assert line.sgst == Decimal("18.00")
    assert line.igst == Decimal("0.00")
    assert total.subtotal == Decimal("200.00")
    assert total.cgst == Decimal("18.00")
    assert total.sgst == Decimal("18.00")
    assert total.igst == Decimal("0.00")
    assert total.round_off == Decimal("0.00")
    assert total.grand_total == Decimal("236.00")
    assert total.cgst == total.sgst
    _assert_money_scale(total)


def test_inter_state_charges_igst_only() -> None:
    total = calculate_invoice([_item("100", "18", quantity="2")], "29", "27", ALLOWED, False)

    line = total.lines[0]
    assert line.taxable_value == Decimal("200.00")
    assert line.cgst == Decimal("0.00")
    assert line.sgst == Decimal("0.00")
    assert line.igst == Decimal("36.00")
    assert total.cgst == Decimal("0.00")
    assert total.sgst == Decimal("0.00")
    assert total.igst == Decimal("36.00")
    assert total.grand_total == Decimal("236.00")
    assert total.cgst == total.sgst


def test_half_up_quantizes_taxable_value_and_split_tax() -> None:
    """1.005 rounds to 1.01, and 0.025 of tax rounds to 0.03 (not banker's even)."""
    taxable = calculate_invoice([_item("1.005", "0")], "29", "29", ALLOWED, False)
    assert taxable.lines[0].taxable_value == Decimal("1.01")
    assert taxable.grand_total == Decimal("1.01")

    split = calculate_invoice([_item("1", "5")], "29", "29", ALLOWED, False)
    assert split.lines[0].taxable_value == Decimal("1.00")
    assert split.lines[0].cgst == Decimal("0.03")
    assert split.lines[0].sgst == Decimal("0.03")
    assert split.lines[0].igst == Decimal("0.00")
    assert split.cgst == split.sgst == Decimal("0.03")
    assert split.grand_total == Decimal("1.06")

    interstate = calculate_invoice([_item("1", "5")], "29", "07", ALLOWED, False)
    assert interstate.lines[0].igst == Decimal("0.05")
    assert interstate.cgst == interstate.sgst == Decimal("0.00")
    assert interstate.grand_total == Decimal("1.05")


def test_multiple_rates_sum_line_taxes_including_zero_rated() -> None:
    items = [
        _item("100", "18", description="Standard"),
        _item("100", "5", description="Reduced"),
        _item("50", "0", description="Nil rated"),
    ]
    total = calculate_invoice(items, "29", "29", ALLOWED, False)

    assert [line.taxable_value for line in total.lines] == [
        Decimal("100.00"),
        Decimal("100.00"),
        Decimal("50.00"),
    ]
    assert [(line.cgst, line.sgst, line.igst) for line in total.lines] == [
        (Decimal("9.00"), Decimal("9.00"), Decimal("0.00")),
        (Decimal("2.50"), Decimal("2.50"), Decimal("0.00")),
        (Decimal("0.00"), Decimal("0.00"), Decimal("0.00")),
    ]
    assert total.subtotal == Decimal("250.00")
    assert total.cgst == Decimal("11.50")
    assert total.sgst == Decimal("11.50")
    assert total.igst == Decimal("0.00")
    assert total.grand_total == Decimal("273.00")
    assert total.cgst == total.sgst


def test_zero_unit_price_is_allowed() -> None:
    total = calculate_invoice([_item("0", "18", quantity="3")], "29", "29", ALLOWED, False)

    assert total.subtotal == Decimal("0.00")
    assert total.cgst == total.sgst == total.igst == Decimal("0.00")
    assert total.grand_total == Decimal("0.00")


def test_round_off_to_nearest_rupee_both_directions() -> None:
    up = calculate_invoice([_item("10.50", "0")], "29", "29", ALLOWED, True)
    assert up.subtotal == Decimal("10.50")
    assert up.grand_total == Decimal("11.00")
    assert up.round_off == Decimal("0.50")

    down = calculate_invoice([_item("10.49", "0")], "29", "29", ALLOWED, True)
    assert down.grand_total == Decimal("10.00")
    assert down.round_off == Decimal("-0.49")

    exact = calculate_invoice([_item("10.49", "0")], "29", "29", ALLOWED, False)
    assert exact.grand_total == Decimal("10.49")
    assert exact.round_off == Decimal("0.00")

    combined = calculate_invoice(
        [_item("10.20", "0"), _item("10.20", "0")],
        "29",
        "29",
        ALLOWED,
        True,
    )
    assert combined.subtotal == Decimal("20.40")
    assert combined.grand_total == Decimal("20.00")
    assert combined.round_off == Decimal("-0.40")
    assert combined.grand_total == combined.subtotal + combined.cgst + combined.sgst + combined.igst + combined.round_off


def test_large_taxable_value_stays_exact() -> None:
    total = calculate_invoice(
        [_item("99999.99", "18", quantity="100000")],
        "29",
        "27",
        ALLOWED,
        False,
    )

    assert total.subtotal == Decimal("9999999000.00")
    assert total.igst == Decimal("1799999820.00")
    assert total.cgst == total.sgst == Decimal("0.00")
    assert total.grand_total == Decimal("11799998820.00")
    _assert_money_scale(total)


@pytest.mark.parametrize(
    ("quantity", "price", "rate"),
    [
        ("0", "10", "18"),
        ("-1", "10", "18"),
        ("1", "-0.01", "18"),
        ("1", "10", "19"),
    ],
)
def test_rejects_invalid_line(quantity: str, price: str, rate: str) -> None:
    with pytest.raises(ValueError):
        calculate_invoice([_item(price, rate, quantity=quantity)], "29", "29", ALLOWED, False)


def test_tax_mode_override_can_force_intra_state() -> None:
    total = calculate_invoice(
        [_item("100", "18")],
        "29",
        "27",
        ALLOWED,
        False,
        is_intra_state=True,
    )

    assert total.cgst == Decimal("9.00")
    assert total.sgst == Decimal("9.00")
    assert total.igst == Decimal("0.00")


def test_rejects_empty_invoice_and_float_inputs() -> None:
    with pytest.raises(ValueError):
        calculate_invoice([], "29", "29", ALLOWED, False)

    floated = LineItemInput("Item", "9983", 1.5, Decimal("10"), Decimal("18"))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        calculate_invoice([floated], "29", "29", ALLOWED, False)
