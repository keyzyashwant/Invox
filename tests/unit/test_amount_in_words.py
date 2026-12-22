"""Indian amount-in-words, including paise and crore-scale values."""

from decimal import Decimal

import pytest

from app.domain.numbers import amount_in_words


def test_example_lakh_and_paise() -> None:
    words = amount_in_words(Decimal("123456.50"))
    assert words == (
        "Rupees One Lakh Twenty Three Thousand Four Hundred Fifty Six and Fifty Paise Only"
    )


@pytest.mark.parametrize(
    ("amount", "words"),
    [
        (Decimal("0"), "Rupees Zero Only"),
        (Decimal("0.00"), "Rupees Zero Only"),
        (Decimal("0.50"), "Rupees Zero and Fifty Paise Only"),
        (Decimal("0.01"), "Rupees Zero and One Paisa Only"),
        (Decimal("1"), "Rupees One Only"),
        (Decimal("1.01"), "Rupees One and One Paisa Only"),
        (Decimal("21"), "Rupees Twenty One Only"),
        (Decimal("100"), "Rupees One Hundred Only"),
        (Decimal("101"), "Rupees One Hundred One Only"),
        (Decimal("1000"), "Rupees One Thousand Only"),
        (Decimal("100000"), "Rupees One Lakh Only"),
        (Decimal("101000"), "Rupees One Lakh One Thousand Only"),
        (Decimal("10000000"), "Rupees One Crore Only"),
        (
            Decimal("1234567"),
            "Rupees Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven Only",
        ),
        (
            Decimal("123456789.01"),
            "Rupees Twelve Crore Thirty Four Lakh Fifty Six Thousand Seven Hundred Eighty Nine and One Paisa Only",
        ),
        (Decimal("100000000000"), "Rupees Ten Thousand Crore Only"),
    ],
)
def test_indian_groups_zero_paise_and_large_values(amount: Decimal, words: str) -> None:
    assert amount_in_words(amount) == words


def test_half_up_paise_before_wording() -> None:
    assert amount_in_words(Decimal("1.005")) == "Rupees One and One Paisa Only"
    assert amount_in_words(Decimal("1.004")) == "Rupees One Only"


def test_rejects_negative_and_float() -> None:
    with pytest.raises(ValueError):
        amount_in_words(Decimal("-0.01"))
    with pytest.raises(ValueError):
        amount_in_words(1.5)  # type: ignore[arg-type]
