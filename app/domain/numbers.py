"""Indian-system amount in words."""

from decimal import ROUND_HALF_UP, Decimal, localcontext

CENT = Decimal("0.01")

_ONES = (
    "Zero",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
)
_TENS = (
    "",
    "",
    "Twenty",
    "Thirty",
    "Forty",
    "Fifty",
    "Sixty",
    "Seventy",
    "Eighty",
    "Ninety",
)


def _under_one_thousand(value: int) -> str:
    words: list[str] = []
    if value >= 100:
        words.extend((_ONES[value // 100], "Hundred"))
        value %= 100
    if value >= 20:
        words.append(_TENS[value // 10])
        if value % 10:
            words.append(_ONES[value % 10])
    elif value:
        words.append(_ONES[value])
    return " ".join(words)


def _indian_words(value: int) -> str:
    if value == 0:
        return "Zero"

    parts: list[str] = []
    crores, remainder = divmod(value, 10_000_000)
    if crores:
        # The crore count is itself read in the Indian system,
        # e.g. 10**12 is "One Lakh Crore".
        parts.append(f"{_indian_words(crores)} Crore")

    lakhs, remainder = divmod(remainder, 100_000)
    if lakhs:
        parts.append(f"{_under_one_thousand(lakhs)} Lakh")

    thousands, remainder = divmod(remainder, 1000)
    if thousands:
        parts.append(f"{_under_one_thousand(thousands)} Thousand")

    if remainder:
        parts.append(_under_one_thousand(remainder))

    return " ".join(parts)


def amount_in_words(amount: Decimal) -> str:
    """Convert a Decimal amount to Indian-system words with paise."""
    if not isinstance(amount, Decimal):
        raise ValueError("amount must be a Decimal")
    if not amount.is_finite() or amount < Decimal("0"):
        raise ValueError("amount must be a finite non-negative Decimal")

    required_precision = max(28, len(amount.as_tuple().digits) + 4, amount.adjusted() + 4)
    with localcontext() as context:
        context.prec = required_precision
        rounded = amount.quantize(CENT, rounding=ROUND_HALF_UP)

    rupees = int(rounded)
    paise = int((rounded - Decimal(rupees)) * 100)

    rupee_words = _indian_words(rupees)
    if paise == 0:
        return f"Rupees {rupee_words} Only"

    paise_word = "Paisa" if paise == 1 else "Paise"
    return f"Rupees {rupee_words} and {_under_one_thousand(paise)} {paise_word} Only"