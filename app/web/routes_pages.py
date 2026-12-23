"""HTML pages and HTMX partials for the Invox web UI."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import ConflictError, NotFoundError
from app.deps import get_db
from app.domain.enums import InvoiceFormat
from app.domain.gst import LineItemInput, calculate_invoice
from app.schemas.distributor import DistributorCreate, DistributorUpdate
from app.schemas.invoice import InvoiceCreate, InvoiceRevise, LineItemIn
from app.services.distributor_service import (
    create_distributor,
    delete_distributor,
    get_distributor,
    list_distributors,
    update_distributor,
)
from app.services.invoice_service import (
    create_invoice,
    get_invoice,
    list_invoices,
    list_versions,
    revise_invoice,
)
from app.services.pdf_compiler import PdfCompileError

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))

router = APIRouter(tags=["pages"])

FORMAT_CHOICES = (
    {
        "value": InvoiceFormat.STANDARD,
        "label": "Standard",
        "description": "Clean, single-page layout",
    },
    {
        "value": InvoiceFormat.DETAILED,
        "label": "Detailed",
        "description": "Expanded line-item detail",
    },
    {
        "value": InvoiceFormat.COMPACT,
        "label": "Compact",
        "description": "Space-efficient summary",
    },
)


def _template(
    request: Request,
    name: str,
    context: Mapping[str, Any],
    status_code: int = status.HTTP_200_OK,
) -> Response:
    return templates.TemplateResponse(
        request=request,
        name=name,
        context=dict(context),
        status_code=status_code,
    )


def _validation_message(error: ValidationError) -> str:
    messages = []
    for detail in error.errors():
        location = ".".join(str(part) for part in detail["loc"])
        messages.append(f"{location}: {detail['msg']}")
    return "Please check the form: " + "; ".join(messages)


def _raw_invoice_values(form: Mapping[str, Any]) -> dict[str, Any]:
    descriptions = form.getlist("description")
    hsn_sac = form.getlist("hsn_sac")
    quantities = form.getlist("quantity")
    unit_prices = form.getlist("unit_price")
    gst_rates = form.getlist("gst_rate")
    line_items = [
        {
            "description": descriptions[index] if index < len(descriptions) else "",
            "hsn_sac": hsn_sac[index] if index < len(hsn_sac) else "",
            "quantity": quantities[index] if index < len(quantities) else "",
            "unit_price": unit_prices[index] if index < len(unit_prices) else "",
            "gst_rate": gst_rates[index] if index < len(gst_rates) else "",
        }
        for index in range(
            max(
                len(descriptions),
                len(hsn_sac),
                len(quantities),
                len(unit_prices),
                len(gst_rates),
            )
        )
    ]
    return {
        "distributor_id": form.get("distributor_id"),
        "invoice_date": form.get("invoice_date"),
        "invoice_number": form.get("invoice_number"),
        "tax_mode": form.get("tax_mode"),
        "po_number": form.get("po_number"),
        "template_format": form.get("template_format"),
        "line_items": line_items,
    }


def _line_items(form: Mapping[str, Any]) -> list[LineItemIn]:
    raw = _raw_invoice_values(form)["line_items"]
    return [
        LineItemIn.model_validate(
            {
                "description": item["description"],
                "hsn_sac": item["hsn_sac"],
                "quantity": item["quantity"],
                "unit_price": item["unit_price"],
                "gst_rate": item["gst_rate"],
            }
        )
        for item in raw
    ]


def _invoice_payload(
    form: Mapping[str, Any],
    *,
    revision: bool,
) -> InvoiceCreate | InvoiceRevise:
    values = _raw_invoice_values(form)
    values["invoice_number"] = values["invoice_number"] or None
    values["tax_mode"] = (
        None
        if values["tax_mode"] in (None, "", "auto")
        else values["tax_mode"]
    )
    values["po_number"] = values["po_number"] or None
    values["line_items"] = [
        item.model_dump()
        for item in _line_items(form)
    ]
    if revision:
        values.pop("distributor_id", None)
        return InvoiceRevise.model_validate(values)
    return InvoiceCreate.model_validate(values)


def _default_invoice_values() -> dict[str, Any]:
    return {
        "distributor_id": None,
        "invoice_date": date.today().isoformat(),
        "invoice_number": "",
        "tax_mode": "auto",
        "po_number": "",
        "template_format": InvoiceFormat.STANDARD,
        "line_items": [
            {
                "description": "",
                "hsn_sac": "",
                "quantity": "",
                "unit_price": "",
                "gst_rate": "",
            }
        ],
    }


def _version_values(version: Any) -> dict[str, Any]:
    return {
        "distributor_id": version.distributor_snapshot["id"],
        "invoice_date": version.invoice_date.isoformat(),
        "tax_mode": (
            "intra_state"
            if any(
                Decimal(str(item.get("cgst", "0"))) != 0
                or Decimal(str(item.get("sgst", "0"))) != 0
                for item in version.line_items
            )
            else "inter_state"
        ),
        "po_number": version.po_number or "",
        "template_format": version.template_format,
        "line_items": [
            {
                "description": item["description"],
                "hsn_sac": item["hsn_sac"],
                "quantity": item["quantity"],
                "unit_price": item["unit_price"],
                "gst_rate": item["gst_rate"],
            }
            for item in version.line_items
        ],
    }


async def _active_distributors(session: AsyncSession) -> list[Any]:
    distributors = await list_distributors(session)
    return [distributor for distributor in distributors if distributor.is_active]


async def _render_invoice_form(
    request: Request,
    session: AsyncSession,
    *,
    form_data: dict[str, Any],
    action: str,
    revision: bool,
    invoice_id: UUID | None = None,
    error_message: str | None = None,
    status_code: int = status.HTTP_200_OK,
) -> Response:
    distributors = await _active_distributors(session)
    context = {
        "formats": FORMAT_CHOICES,
        "distributors": distributors,
        "gst_rates": get_settings().allowed_gst_rates,
        "form_data": form_data,
        "action": action,
        "revision": revision,
        "invoice_id": invoice_id,
        "error_message": error_message,
    }
    return _template(request, "invoices/form.html", context, status_code)


@router.get("/", include_in_schema=False)
async def index() -> RedirectResponse:
    return RedirectResponse(url="/invoices", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/distributors")
async def distributor_list(
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> Response:
    distributors = await list_distributors(session)
    return _template(
        request,
        "distributors/list.html",
        {"distributors": distributors},
    )


@router.get("/distributors/new")
async def distributor_new(request: Request) -> Response:
    return _template(
        request,
        "distributors/form.html",
        {
            "action": "/distributors",
            "form_data": {
                "name": "",
                "gstin": "",
                "state_code": "",
                "billing_address": "",
                "shipping_address": "",
            },
            "editing": False,
            "error_message": None,
        },
    )


@router.get("/distributors/{distributor_id}/edit")
async def distributor_edit(
    request: Request,
    distributor_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> Response:
    distributor = await get_distributor(session, distributor_id)
    return _template(
        request,
        "distributors/form.html",
        {
            "action": f"/distributors/{distributor_id}",
            "form_data": {
                "name": distributor.name,
                "gstin": distributor.gstin,
                "state_code": distributor.state_code,
                "billing_address": distributor.billing_address,
                "shipping_address": distributor.shipping_address or "",
            },
            "editing": True,
            "error_message": None,
        },
    )


@router.post("/distributors")
async def distributor_create(
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> Response:
    form = await request.form()
    values = {
        "name": form.get("name"),
        "gstin": form.get("gstin"),
        "state_code": form.get("state_code"),
        "billing_address": form.get("billing_address"),
        "shipping_address": form.get("shipping_address") or None,
    }
    try:
        payload = DistributorCreate.model_validate(values)
        await create_distributor(session, payload)
    except ValidationError as error:
        return _template(
            request,
            "distributors/form.html",
            {
                "action": "/distributors",
                "form_data": values,
                "editing": False,
                "error_message": _validation_message(error),
            },
            status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    except (ConflictError, ValueError) as error:
        return _template(
            request,
            "distributors/form.html",
            {
                "action": "/distributors",
                "form_data": values,
                "editing": False,
                "error_message": str(error),
            },
            status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    return RedirectResponse(url="/distributors", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/distributors/{distributor_id}")
async def distributor_update_page(
    request: Request,
    distributor_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> Response:
    form = await request.form()
    values = {
        "name": form.get("name"),
        "gstin": form.get("gstin"),
        "state_code": form.get("state_code"),
        "billing_address": form.get("billing_address"),
        "shipping_address": form.get("shipping_address") or None,
    }
    try:
        payload = DistributorUpdate.model_validate(values)
        await update_distributor(session, distributor_id, payload)
    except ValidationError as error:
        return _template(
            request,
            "distributors/form.html",
            {
                "action": f"/distributors/{distributor_id}",
                "form_data": values,
                "editing": True,
                "error_message": _validation_message(error),
            },
            status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    except (ConflictError, ValueError) as error:
        return _template(
            request,
            "distributors/form.html",
            {
                "action": f"/distributors/{distributor_id}",
                "form_data": values,
                "editing": True,
                "error_message": str(error),
            },
            status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    return RedirectResponse(url="/distributors", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/distributors/{distributor_id}/delete")
async def distributor_delete(
    distributor_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    await delete_distributor(session, distributor_id)
    return RedirectResponse(url="/distributors", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/invoices")
async def invoice_list(
    request: Request,
    q: str | None = None,
    distributor_id: UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    session: AsyncSession = Depends(get_db),
) -> Response:
    invoices = await list_invoices(session)
    distributors = await list_distributors(session)
    distributor_map = {str(item.id): item for item in distributors}
    rows = []
    query = (q or "").strip().lower()

    for invoice in invoices:
        versions = await list_versions(session, invoice.id)
        if not versions:
            continue
        latest = versions[-1]
        distributor = distributor_map.get(str(invoice.distributor_id))
        if distributor_id is not None and invoice.distributor_id != distributor_id:
            continue
        if date_from is not None and latest.invoice_date < date_from:
            continue
        if date_to is not None and latest.invoice_date > date_to:
            continue
        searchable = f"{invoice.invoice_number} {distributor.name if distributor else ''}".lower()
        if query and query not in searchable:
            continue
        rows.append(
            {
                "invoice": invoice,
                "distributor": distributor,
                "latest": latest,
            }
        )

    return _template(
        request,
        "invoices/list.html",
        {
            "rows": rows,
            "distributors": distributors,
            "filters": {
                "q": q or "",
                "distributor_id": str(distributor_id) if distributor_id else "",
                "date_from": date_from.isoformat() if date_from else "",
                "date_to": date_to.isoformat() if date_to else "",
            },
        },
    )


@router.get("/invoices/new")
async def invoice_new(
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> Response:
    return await _render_invoice_form(
        request,
        session,
        form_data=_default_invoice_values(),
        action="/web/invoices",
        revision=False,
    )


@router.get("/invoices/{invoice_id}/revisions/new")
async def invoice_revision_new(
    request: Request,
    invoice_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> Response:
    invoice = await get_invoice(session, invoice_id)
    versions = await list_versions(session, invoice_id)
    if not versions:
        raise NotFoundError(f"Invoice {invoice_id} has no versions")
    latest = versions[-1]
    distributor = await get_distributor(session, invoice.distributor_id)
    form_data = _version_values(latest)
    form_data["distributor_id"] = str(distributor.id)
    return await _render_invoice_form(
        request,
        session,
        form_data=form_data,
        action=f"/web/invoices/{invoice_id}/revisions",
        revision=True,
        invoice_id=invoice_id,
    )


@router.post("/web/invoices")
async def invoice_create(
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> Response:
    form = await request.form()
    form_data = _raw_invoice_values(form)
    try:
        payload = _invoice_payload(form, revision=False)
        invoice = await create_invoice(session, payload)
    except ValidationError as error:
        return await _render_invoice_form(
            request,
            session,
            form_data=form_data,
            action="/web/invoices",
            revision=False,
            error_message=_validation_message(error),
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    except PdfCompileError as error:
        return await _render_invoice_form(
            request,
            session,
            form_data=form_data,
            action="/web/invoices",
            revision=False,
            error_message=f"PDF could not be compiled: {error}",
            status_code=status.HTTP_502_BAD_GATEWAY,
        )
    except (ValueError, NotFoundError) as error:
        return await _render_invoice_form(
            request,
            session,
            form_data=form_data,
            action="/web/invoices",
            revision=False,
            error_message=str(error),
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    return RedirectResponse(
        url=f"/invoices/{invoice.id}/versions",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/web/invoices/{invoice_id}/revisions")
async def invoice_revision(
    request: Request,
    invoice_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> Response:
    form = await request.form()
    form_data = _raw_invoice_values(form)
    try:
        payload = _invoice_payload(form, revision=True)
        await revise_invoice(session, invoice_id, payload)
    except ValidationError as error:
        return await _render_invoice_form(
            request,
            session,
            form_data=form_data,
            action=f"/web/invoices/{invoice_id}/revisions",
            revision=True,
            invoice_id=invoice_id,
            error_message=_validation_message(error),
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    except PdfCompileError as error:
        return await _render_invoice_form(
            request,
            session,
            form_data=form_data,
            action=f"/web/invoices/{invoice_id}/revisions",
            revision=True,
            invoice_id=invoice_id,
            error_message=f"PDF could not be compiled: {error}",
            status_code=status.HTTP_502_BAD_GATEWAY,
        )
    except (ValueError, NotFoundError) as error:
        return await _render_invoice_form(
            request,
            session,
            form_data=form_data,
            action=f"/web/invoices/{invoice_id}/revisions",
            revision=True,
            invoice_id=invoice_id,
            error_message=str(error),
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    return RedirectResponse(
        url=f"/invoices/{invoice_id}/versions",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/web/invoices/line-items")
async def invoice_line_item_partial(request: Request) -> Response:
    form = await request.form()
    indices = [
        int(value)
        for value in form.getlist("line_item_index")
        if str(value).isdigit()
    ]
    index = max(indices, default=-1) + 1
    return _template(
        request,
        "invoices/_line_item_row.html",
        {
            "index": index,
            "item": {},
            "gst_rates": get_settings().allowed_gst_rates,
        },
    )


@router.delete("/web/invoices/line-items/{index}")
async def invoice_line_item_delete(index: int) -> Response:
    del index
    return Response(status_code=status.HTTP_200_OK)


@router.post("/web/invoices/totals")
async def invoice_totals(
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> Response:
    form = await request.form()
    distributor_value = str(form.get("distributor_id") or "").strip()
    if not distributor_value:
        return _template(
            request,
            "invoices/_totals_preview.html",
            {"totals": None, "tax_mode": None, "error_message": None},
        )

    try:
        distributor_id = UUID(distributor_value)
        distributor = await get_distributor(session, distributor_id)
        items = _line_items(form)
        settings = get_settings()
        selected_tax_mode = form.get("tax_mode")
        totals = calculate_invoice(
            (
                LineItemInput(
                    description=item.description,
                    hsn_sac=item.hsn_sac,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    gst_rate=item.gst_rate,
                )
                for item in items
            ),
            seller_state_code=settings.company_state_code,
            buyer_state_code=distributor.state_code,
            allowed_rates=settings.allowed_gst_rates,
            round_off_to_rupee=settings.round_off_to_rupee,
            is_intra_state=(
                True
                if selected_tax_mode == "intra_state"
                else False
                if selected_tax_mode == "inter_state"
                else None
            ),
        )
    except (ValidationError, ValueError, NotFoundError) as error:
        message = (
            _validation_message(error)
            if isinstance(error, ValidationError)
            else str(error)
        )
        return _template(
            request,
            "invoices/_totals_preview.html",
            {"totals": None, "tax_mode": None, "error_message": message},
            status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    tax_mode = (
        selected_tax_mode
        if selected_tax_mode in ("intra_state", "inter_state")
        else (
            "intra_state"
            if get_settings().company_state_code == distributor.state_code
            else "inter_state"
        )
    )
    return _template(
        request,
        "invoices/_totals_preview.html",
        {
            "totals": totals,
            "tax_mode": tax_mode,
            "error_message": None,
        },
    )


@router.get("/invoices/{invoice_id}/versions")
async def invoice_versions(
    request: Request,
    invoice_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> Response:
    invoice = await get_invoice(session, invoice_id)
    versions = await list_versions(session, invoice_id)
    distributor = await get_distributor(session, invoice.distributor_id)
    return _template(
        request,
        "invoices/versions.html",
        {
            "invoice": invoice,
            "distributor": distributor,
            "versions": versions,
        },
    )
