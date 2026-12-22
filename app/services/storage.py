"""Cloudflare R2 object storage via boto3, including presigned URLs."""

from __future__ import annotations

import asyncio
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import get_settings


def _client() -> Any:
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=settings.r2_endpoint_url,
        aws_access_key_id=settings.r2_access_key_id,
        aws_secret_access_key=settings.r2_secret_access_key,
        region_name=settings.r2_region,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        ),
    )


def _upload_pdf(key: str, data: bytes) -> None:
    settings = get_settings()
    try:
        _client().put_object(
            Bucket=settings.r2_bucket,
            Key=key,
            Body=data,
            ContentType="application/pdf",
            IfNoneMatch="*",
        )
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code")
        if code in {"PreconditionFailed", "ConditionalRequestConflict"}:
            raise FileExistsError(f"Object already exists: {key}") from error
        raise


def _presigned_url(key: str, expires: int) -> str:
    settings = get_settings()
    return _client().generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.r2_bucket, "Key": key},
        ExpiresIn=expires,
    )


def _exists(key: str) -> bool:
    settings = get_settings()
    try:
        _client().head_object(Bucket=settings.r2_bucket, Key=key)
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code")
        if code in {"404", "NoSuchKey", "NotFound"}:
            return False
        raise
    return True


def _delete(key: str) -> None:
    settings = get_settings()
    _client().delete_object(Bucket=settings.r2_bucket, Key=key)


async def upload_pdf(key: str, data: bytes) -> None:
    """Upload a PDF without overwriting an existing object."""
    await asyncio.to_thread(_upload_pdf, key, data)


async def presigned_url(key: str, expires: int = 300) -> str:
    """Return a temporary URL for downloading an object."""
    return await asyncio.to_thread(_presigned_url, key, expires)


async def exists(key: str) -> bool:
    """Return whether an object exists."""
    return await asyncio.to_thread(_exists, key)


async def delete(key: str) -> None:
    """Delete an object, intended only for orphan cleanup."""
    await asyncio.to_thread(_delete, key)
