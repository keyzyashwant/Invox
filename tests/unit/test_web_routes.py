"""Focused tests for the HTMX web route behavior."""

from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from app.web import routes_pages


@pytest.mark.parametrize(
    ("seller_state", "shown_tax", "hidden_tax"),
    [
        ("29", ("CGST", "SGST"), "IGST"),
        ("27", ("IGST",), ("CGST", "SGST")),
    ],
)
@pytest.mark.asyncio
async def test_totals_preview_uses_distributor_state(
    monkeypatch: pytest.MonkeyPatch,
    seller_state: str,
    shown_tax: tuple[str, ...],
    hidden_tax: tuple[str, ...] | str,
) -> None:
    async def fake_get_distributor(session: object, distributor_id: object) -> object:
        del session, distributor_id
        return SimpleNamespace(state_code="29")

    monkeypatch.setattr(routes_pages, "get_distributor", fake_get_distributor)
    monkeypatch.setattr(
        routes_pages,
        "get_settings",
        lambda: SimpleNamespace(
            company_state_code=seller_state,
            allowed_gst_rates=(Decimal("18"),),
            round_off_to_rupee=False,
        ),
    )

    app = FastAPI()
    app.include_router(routes_pages.router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/web/invoices/totals",
            data={
                "distributor_id": "00000000-0000-0000-0000-000000000001",
                "description": "Consulting",
                "hsn_sac": "9983",
                "quantity": "2",
                "unit_price": "100",
                "gst_rate": "18",
            },
        )

    assert response.status_code == 200
    for tax_label in shown_tax:
        assert tax_label in response.text
    hidden_labels = (hidden_tax,) if isinstance(hidden_tax, str) else hidden_tax
    for tax_label in hidden_labels:
        assert tax_label not in response.text
