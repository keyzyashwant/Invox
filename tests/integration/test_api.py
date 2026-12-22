"""HTTP API integration tests using PostgreSQL and fake PDF/storage backends."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import asyncpg
import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.deps import get_db
from app.domain.enums import InvoiceFormat
from app.main import create_app
from app.services import invoice_service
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


async def _connect(database_url: str) -> None:
    connection = await asyncpg.connect(database_url.replace("+asyncpg", ""))
    await connection.close()


def _wait_for_postgres(database_url: str) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            asyncio.run(_connect(database_url))
            return
        except Exception:
            time.sleep(0.25)
    pytest.fail("PostgreSQL did not become ready")


@pytest.fixture(scope="module")
def api_postgres_url() -> Iterator[str]:
    if not _docker_ready():
        pytest.skip("Docker daemon is unavailable")

    container_name = f"invox-api-postgres-{uuid.uuid4().hex}"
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


@pytest.fixture
async def session_factory(
    api_postgres_url: str,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(api_postgres_url)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest.fixture
async def client(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()

    async def override_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


def _distributor_payload() -> dict[str, Any]:
    return {
        "name": "API Distributor",
        "gstin": "29AAAAA0000A1Z5",
        "state_code": "29",
        "billing_address": "1 API Street",
        "shipping_address": "2 Warehouse Road",
    }


def _invoice_payload(distributor_id: str) -> dict[str, Any]:
    return {
        "distributor_id": distributor_id,
        "invoice_date": "2026-04-01",
        "po_number": "PO-API",
        "template_format": InvoiceFormat.STANDARD,
        "line_items": [
            {
                "description": "Consulting",
                "hsn_sac": "9983",
                "quantity": "2",
                "unit_price": "100",
                "gst_rate": "18",
            }
        ],
    }


def _fake_backends(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    uploads: dict[str, bytes] = {}

    def compile_pdf(invoice_format: InvoiceFormat | str, context: dict[str, Any]) -> bytes:
        return f"{invoice_format}:{context['invoice']['number']}".encode()

    async def upload_pdf(key: str, data: bytes) -> None:
        uploads[key] = data

    async def delete(key: str) -> None:
        uploads.pop(key, None)

    async def presigned_url(key: str, expires: int = 300) -> str:
        del expires
        return f"https://download.test/{key}"

    monkeypatch.setattr(invoice_service, "compile_pdf", compile_pdf)
    monkeypatch.setattr(invoice_service, "upload_pdf", upload_pdf)
    monkeypatch.setattr(invoice_service, "delete", delete)
    monkeypatch.setattr(invoice_service, "presigned_url", presigned_url)
    return uploads


@pytest.mark.asyncio
async def test_distributor_crud_and_soft_delete(
    client: httpx.AsyncClient,
) -> None:
    created = await client.post("/api/distributors", json=_distributor_payload())
    assert created.status_code == 201
    distributor_id = created.json()["id"]

    updated = await client.patch(
        f"/api/distributors/{distributor_id}",
        json={"name": "Updated Distributor"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Updated Distributor"

    listed = await client.get("/api/distributors")
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == distributor_id

    deleted = await client.delete(f"/api/distributors/{distributor_id}")
    assert deleted.status_code == 204
    fetched = await client.get(f"/api/distributors/{distributor_id}")
    assert fetched.status_code == 200
    assert fetched.json()["is_active"] is False


@pytest.mark.asyncio
async def test_invoice_create_revise_versions_and_pdf_redirect(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    uploads = _fake_backends(monkeypatch)
    distributor = await client.post("/api/distributors", json=_distributor_payload())
    distributor_id = distributor.json()["id"]

    created = await client.post(
        "/api/invoices",
        json=_invoice_payload(distributor_id),
    )
    assert created.status_code == 201
    invoice = created.json()
    assert invoice["latest_version"] == 1

    fetched = await client.get(f"/api/invoices/{invoice['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["invoice_number"] == invoice["invoice_number"]

    listed = await client.get("/api/invoices")
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == invoice["id"]

    revision = await client.post(
        f"/api/invoices/{invoice['id']}/revisions",
        json={
            "invoice_date": "2026-04-02",
            "po_number": "PO-REV",
            "template_format": InvoiceFormat.DETAILED,
            "line_items": _invoice_payload(distributor_id)["line_items"],
        },
    )
    assert revision.status_code == 201
    assert revision.json()["version_number"] == 2
    assert revision.json()["subtotal"] == "200.00"

    versions = await client.get(f"/api/invoices/{invoice['id']}/versions")
    assert versions.status_code == 200
    assert [item["version_number"] for item in versions.json()] == [1, 2]

    pdf = await client.get(
        f"/api/invoices/{invoice['id']}/versions/1/pdf",
        follow_redirects=False,
    )
    assert pdf.status_code == 302
    assert pdf.headers["location"].startswith("https://download.test/")
    assert len(uploads) == 2


@pytest.mark.asyncio
async def test_validation_not_found_and_compile_error_bodies(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invalid = await client.post(
        "/api/distributors",
        json={**_distributor_payload(), "gstin": "INVALID"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"

    missing = await client.get(f"/api/invoices/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    distributor = await client.post("/api/distributors", json=_distributor_payload())
    distributor_id = distributor.json()["id"]

    def fail_compile(
        invoice_format: InvoiceFormat | str,
        context: dict[str, Any],
    ) -> bytes:
        del invoice_format, context
        raise PdfCompileError("compile failed")

    monkeypatch.setattr(invoice_service, "compile_pdf", fail_compile)
    failed = await client.post(
        "/api/invoices",
        json=_invoice_payload(distributor_id),
    )
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "pdf_compile_error"
