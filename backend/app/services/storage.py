"""S3 / MinIO object storage adapter with strict user/project key scoping."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

import boto3
from botocore.client import Config as BotoConfig

from app.core.config import get_settings

_SAFE_SEGMENT_RE = re.compile(r"[^A-Za-z0-9._-]+")


class StorageScopeError(ValueError):
    """Raised when an object key violates user/project prefix isolation."""


def sanitize_filename(filename: str) -> str:
    base = filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].strip()
    cleaned = _SAFE_SEGMENT_RE.sub("_", base)
    return cleaned[:120] or "upload.bin"


def build_scoped_key(user_id: str, project_id: str, category: str, filename: str) -> str:
    """Build an S3 object key strictly scoped to `users/{user_id}/projects/{project_id}/`."""
    if not user_id or "/" in user_id or ".." in user_id:
        raise StorageScopeError("Invalid user_id for storage key")
    if not project_id or "/" in project_id or ".." in project_id:
        raise StorageScopeError("Invalid project_id for storage key")
    safe_cat = _SAFE_SEGMENT_RE.sub("_", category).strip("_") or "uploads"
    safe_name = sanitize_filename(filename)
    return f"users/{user_id}/projects/{project_id}/{safe_cat}/{uuid.uuid4().hex}_{safe_name}"


def assert_key_in_scope(key: str, user_id: str, project_id: str) -> None:
    expected_prefix = f"users/{user_id}/projects/{project_id}/"
    if not key.startswith(expected_prefix) or ".." in key:
        raise StorageScopeError("Object key does not belong to the requested user/project scope")


@dataclass(frozen=True)
class StoredObject:
    key: str
    bucket: str
    size_bytes: int
    content_type: str


class ObjectStorageService:
    """S3-compatible object storage client (AWS S3, GCS S3-interop, or local MinIO)."""

    def __init__(self, client: Any | None = None, bucket: str | None = None) -> None:
        settings = get_settings()
        self.bucket = bucket or settings.s3_bucket
        if client is not None:
            self._client = client
        else:
            self._client = boto3.client(
                "s3",
                endpoint_url=settings.s3_endpoint_url,
                region_name=settings.s3_region,
                aws_access_key_id=settings.s3_access_key,
                aws_secret_access_key=settings.s3_secret_key.get_secret_value(),
                config=BotoConfig(signature_version="s3v4"),
            )

    def put_bytes(
        self,
        *,
        user_id: str,
        project_id: str,
        category: str,
        filename: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> StoredObject:
        key = build_scoped_key(user_id, project_id, category, filename)
        self._client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return StoredObject(
            key=key,
            bucket=self.bucket,
            size_bytes=len(data),
            content_type=content_type,
        )

    def get_bytes(self, *, user_id: str, project_id: str, key: str) -> bytes:
        assert_key_in_scope(key, user_id, project_id)
        response = self._client.get_object(Bucket=self.bucket, Key=key)
        return response["Body"].read()

    def generate_presigned_download_url(
        self, *, user_id: str, project_id: str, key: str, expires_in: int = 300
    ) -> str:
        assert_key_in_scope(key, user_id, project_id)
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires_in,
        )
