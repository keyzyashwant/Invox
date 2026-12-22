from datetime import date

from app.services.numbering import financial_year


def test_financial_year_boundary() -> None:
    assert financial_year(date(2026, 3, 31)) == "2025-26"
    assert financial_year(date(2026, 4, 1)) == "2026-27"
