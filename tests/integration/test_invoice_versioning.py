"""PostgreSQL integration tests for immutable invoice versioning."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import asyncpg
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db.base import Base
from app.db.models.distributor import Distributor
from app.db.models.invoice import Invoice
from app.db.models.invoice_counter import InvoiceCounter
from app.db.models.invoice_version import InvoiceVersion
from app.domain.enums import InvoiceFormat
from app.schemas.invoice import InvoiceCreate, InvoiceRevise
from app.services import invoice_service
from app.services.invoice_service import create_invoice, revise_invoice
from app.services.pdf_compiler import PdfCompileError

REPO_ROOT = Path(__file__).resolve().parents[2]


def _docker_ready() -> bool:
    if shutil.which("docker") is None:
        return False
    result = subprocess.run(
        ["docker", "info"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    return result.returncode == 0


async def _connect_to_postgres(database_url: str) -> None:
    connection = await asyncpg.connect(database_url.replace("+asyncpg", ""))
    await connection.close()


def _wait_for_postgres(database_url: str) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            asyncio.run(_connect_to_postgres(database_url))
            return
        except Exception:
            time.sleep(0.25)
    pytest.fail("PostgreSQL did not become ready")


@pytest.fixture(scope="module")
def postgres_url() -> Iterator[str]:
    if not _docker_ready():
        pytest.skip("Docker daemon is unavailable")

    container_name = f"invox-postgres-{uuid.uuid4().hex}"
    run = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-d",
            "--name",
            container_name,
            "-p",
            "127.0.0.1::5432",
            "-e",
            "POSTGRES_USER=invox",
            "-e",
            "POSTGRES_PASSWORD=invox",
            "-e",
            "POSTGRES_DB=invox",
            "postgres:16",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr

    try:
        port = subprocess.run(
            [
                "docker",
                "inspect",
                "--format",
                '{{(index (index .NetworkSettings.Ports "5432/tcp") 0).HostPort}}',
                container_name,
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert port.returncode == 0, port.stdout + port.stderr
        database_url = (
            f"postgresql+asyncpg://invox:invox@127.0.0.1:"
            f"{port.stdout.strip()}/invox"
        )
        _wait_for_postgres(database_url)
        yield database_url
    finally:
        subprocess.run(
            ["docker", "rm", "-f", container_name],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )


@pytest.fixture(autouse=True)
def reset_settings() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def _reset_database(database_url: str) -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine(database_url)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _create_distributor(session_factory: async_sessionmaker[AsyncSession]) -> uuid.UUID:
    async with session_factory() as session:
        distributor = Distributor(
            name="Test Distributor",
            gstin="29AAAAA0000A1Z5",
            state_code="29",
            billing_address="1 Test Street",
            shipping_address="2 Warehouse Road",
            is_active=True,
        )
        session.add(distributor)
        await session.commit()
        return distributor.id


def _create_payload(
    distributor_id: uuid.UUID,
    invoice_number: str | None = None,
) -> InvoiceCreate:
    return InvoiceCreate.model_validate(
        {
            "distributor_id": distributor_id,
            "invoice_date": "2026-04-01",
            "invoice_number": invoice_number,
            "po_number": "PO-1",
            "template_format": InvoiceFormat.STANDARD,
            "line_items": [
                {
                    "description": "Consulting",
                    "hsn_sac": "9983",
                    "quantity": "1",
                    "unit_price": "100",
                    "gst_rate": "18",
                }
            ],
        }
    )


def _revise_payload(
    template_format: InvoiceFormat,
    invoice_date: date,
) -> InvoiceRevise:
    return InvoiceRevise.model_validate(
        {
            "invoice_date": invoice_date,
            "po_number": f"PO-{template_format}",
            "template_format": template_format,
            "line_items": [
                {
                    "description": f"Revision {template_format}",
                    "hsn_sac": "9983",
                    "quantity": "2",
                    "unit_price": "50",
                    "gst_rate": "18",
                }
            ],
        }
    )


def _mock_pdf_and_storage(
    monkeypatch: pytest.MonkeyPatch,
    uploads: dict[str, bytes],
) -> None:
    def fake_compile(invoice_format: InvoiceFormat | str, context: dict[str, Any]) -> bytes:
        return (
            f"{invoice_format}:{context['invoice']['number']}:"
            f"{context['invoice']['date']}:{context['invoice']['po_number']}"
        ).encode()

    async def fake_upload(key: str, data: bytes) -> None:
        uploads[key] = data

    async def fake_delete(key: str) -> None:
        uploads.pop(key, None)

    monkeypatch.setattr(invoice_service, "compile_pdf", fake_compile)
    monkeypatch.setattr(invoice_service, "upload_pdf", fake_upload)
    monkeypatch.setattr(invoice_service, "delete", fake_delete)


@pytest.mark.asyncio
async def test_create_uses_supplied_invoice_number(
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = await _reset_database(postgres_url)
    distributor_id = await _create_distributor(session_factory)
    uploads: dict[str, bytes] = {}
    _mock_pdf_and_storage(monkeypatch, uploads)

    async with session_factory() as session:
        invoice = await create_invoice(
            session,
            _create_payload(distributor_id, "CUSTOM-001"),
        )

    assert invoice.invoice_number == "CUSTOM-001"
    assert "invoices/CUSTOM-001_v1.pdf" in uploads


@pytest.mark.asyncio
async def test_create_then_revise_twice_keeps_three_distinct_pdfs(
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = await _reset_database(postgres_url)
    distributor_id = await _create_distributor(session_factory)
    uploads: dict[str, bytes] = {}
    _mock_pdf_and_storage(monkeypatch, uploads)

    async with session_factory() as session:
        invoice = await create_invoice(session, _create_payload(distributor_id))

    async with session_factory() as session:
        await revise_invoice(
            session,
            invoice.id,
            _revise_payload(InvoiceFormat.DETAILED, date(2026, 4, 2)),
        )
    async with session_factory() as session:
        await revise_invoice(
            session,
            invoice.id,
            _revise_payload(InvoiceFormat.COMPACT, date(2026, 4, 3)),
        )

    async with session_factory() as session:
        versions = await session.scalars(
            select(InvoiceVersion)
            .where(InvoiceVersion.invoice_id == invoice.id)
            .order_by(InvoiceVersion.version_number)
        )
        version_list = list(versions)

    assert [version.version_number for version in version_list] == [1, 2, 3]
    assert [version.template_format for version in version_list] == [
        "format_1",
        "format_2",
        "format_3",
    ]
    assert len({version.pdf_object_key for version in version_list}) == 3
    assert len({uploads[key] for key in uploads}) == 3


@pytest.mark.asyncio
async def test_concurrent_revisions_get_distinct_versions(
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = await _reset_database(postgres_url)
    distributor_id = await _create_distributor(session_factory)
    uploads: dict[str, bytes] = {}
    _mock_pdf_and_storage(monkeypatch, uploads)

    async with session_factory() as session:
        invoice = await create_invoice(session, _create_payload(distributor_id))

    async def revise(payload: InvoiceRevise) -> InvoiceVersion:
        async with session_factory() as session:
            return await revise_invoice(session, invoice.id, payload)

    versions = await asyncio.gather(
        revise(_revise_payload(InvoiceFormat.DETAILED, date(2026, 4, 2))),
        revise(_revise_payload(InvoiceFormat.COMPACT, date(2026, 4, 3))),
    )

    assert {version.version_number for version in versions} == {2, 3}
    assert len({version.pdf_object_key for version in versions}) == 2

    async with session_factory() as session:
        current = await session.get(Invoice, invoice.id)
        assert current is not None
        assert current.latest_version == 3


@pytest.mark.asyncio
async def test_compile_failure_rolls_back_database_and_uploads(
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = await _reset_database(postgres_url)
    distributor_id = await _create_distributor(session_factory)
    uploads: dict[str, bytes] = {}

    def fail_compile(
        invoice_format: InvoiceFormat | str,
        context: dict[str, Any],
    ) -> bytes:
        raise PdfCompileError("compile failed")

    async def fake_upload(key: str, data: bytes) -> None:
        uploads[key] = data

    monkeypatch.setattr(invoice_service, "compile_pdf", fail_compile)
    monkeypatch.setattr(invoice_service, "upload_pdf", fake_upload)

    async with session_factory() as session:
        with pytest.raises(PdfCompileError, match="compile failed"):
            await create_invoice(session, _create_payload(distributor_id))

    async with session_factory() as session:
        invoice_count = await session.scalar(select(func.count()).select_from(Invoice))
        counter_count = await session.scalar(
            select(func.count()).select_from(InvoiceCounter)
        )
        version_count = await session.scalar(
            select(func.count()).select_from(InvoiceVersion)
        )

    assert invoice_count == 0
    assert counter_count == 0
    assert version_count == 0
    assert uploads == {}
