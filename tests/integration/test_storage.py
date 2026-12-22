"""Integration tests for S3-compatible object storage."""

from __future__ import annotations

import shutil
import subprocess
import time
import uuid
from pathlib import Path

import boto3
import httpx
import pytest
from botocore.config import Config

from app.config import get_settings
from app.services.storage import delete, exists, presigned_url, upload_pdf

REPO_ROOT = Path(__file__).resolve().parents[2]
MINIO_IMAGE = "minio/minio"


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


def _wait_for_minio(endpoint_url: str) -> boto3.client:
    client = boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id="minioadmin",
        aws_secret_access_key="minioadmin",
        region_name="auto",
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        ),
    )
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            client.list_buckets()
            return client
        except Exception:
            time.sleep(0.25)
    pytest.fail("MinIO did not become ready")


@pytest.mark.asyncio
async def test_storage_round_trip_and_never_overwrites(monkeypatch: pytest.MonkeyPatch) -> None:
    if not _docker_ready():
        pytest.skip("Docker daemon is unavailable")

    container_name = f"invox-minio-{uuid.uuid4().hex}"
    run = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-d",
            "--name",
            container_name,
            "-p",
            "127.0.0.1::9000",
            "-e",
            "MINIO_ROOT_USER=minioadmin",
            "-e",
            "MINIO_ROOT_PASSWORD=minioadmin",
            MINIO_IMAGE,
            "server",
            "/data",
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
                '{{(index (index .NetworkSettings.Ports "9000/tcp") 0).HostPort}}',
                container_name,
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert port.returncode == 0, port.stdout + port.stderr
        endpoint_url = f"http://127.0.0.1:{port.stdout.strip()}"
        client = _wait_for_minio(endpoint_url)
        bucket = f"invox-{uuid.uuid4().hex}"
        client.create_bucket(Bucket=bucket)

        monkeypatch.setenv("R2_ENDPOINT_URL", endpoint_url)
        monkeypatch.setenv("R2_ACCESS_KEY_ID", "minioadmin")
        monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "minioadmin")
        monkeypatch.setenv("R2_BUCKET", bucket)
        monkeypatch.setenv("R2_REGION", "auto")
        get_settings.cache_clear()

        key = f"invoices/test-{uuid.uuid4().hex}.pdf"
        original = b"%PDF-1.7\noriginal"
        await upload_pdf(key, original)

        assert await exists(key)
        url = await presigned_url(key)
        async with httpx.AsyncClient() as http_client:
            response = await http_client.get(url)
        assert response.status_code == 200
        assert response.content == original

        with pytest.raises(FileExistsError):
            await upload_pdf(key, b"%PDF-1.7\nreplacement")

        response = client.get_object(Bucket=bucket, Key=key)
        assert response["Body"].read() == original

        await delete(key)
        assert not await exists(key)
    finally:
        get_settings.cache_clear()
        subprocess.run(
            ["docker", "rm", "-f", container_name],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
