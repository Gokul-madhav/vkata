"""S3-compatible object storage. MinIO locally, AWS S3 in production: only env vars change.

boto3 is synchronous. From async code, call these methods via `asyncio.to_thread(...)`.
Objects are private; clients get time-limited presigned URLs, never public links.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.settings import ApiSettings

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

MAX_PRESIGN_SECONDS = 3600


class StorageError(Exception):
    pass


def _check_key(key: str) -> str:
    if not key or key.startswith("/") or ".." in key.split("/") or len(key) > 1024:
        raise StorageError(f"invalid object key: {key!r}")
    return key


class ObjectStorage:
    def __init__(
        self, client: S3Client, bucket: str, public_client: S3Client | None = None
    ) -> None:
        self.client = client
        self.bucket = bucket
        # Signs the links people open: the address is part of the signature.
        self.public_client = public_client or client

    @classmethod
    def from_settings(cls, settings: ApiSettings) -> ObjectStorage:
        kwargs: dict[str, Any] = {
            "region_name": settings.s3_region,
            "config": Config(
                signature_version="s3v4",
                s3={"addressing_style": "path" if settings.s3_force_path_style else "auto"},
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        }
        if settings.s3_endpoint_url:
            kwargs["endpoint_url"] = settings.s3_endpoint_url
        if settings.s3_access_key_id:  # otherwise boto3's default chain (IAM task role on AWS)
            kwargs["aws_access_key_id"] = settings.s3_access_key_id
            kwargs["aws_secret_access_key"] = settings.s3_secret_access_key.get_secret_value()
        client = boto3.client("s3", **kwargs)
        public = None
        if settings.s3_public_endpoint_url:
            public = boto3.client(
                "s3", **{**kwargs, "endpoint_url": settings.s3_public_endpoint_url}
            )
        return cls(client, settings.s3_bucket, public)

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        self.client.put_object(
            Bucket=self.bucket, Key=_check_key(key), Body=data, ContentType=content_type
        )

    def get_bytes(self, key: str) -> bytes:
        try:
            obj = self.client.get_object(Bucket=self.bucket, Key=_check_key(key))
        except ClientError as e:
            raise StorageError(f"get failed for {key!r}: {e.response['Error']['Code']}") from e
        return obj["Body"].read()

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=_check_key(key))
        except ClientError as e:
            if e.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
                return False
            raise
        return True

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=_check_key(key))

    def presigned_get_url(self, key: str, expires_s: int = 300) -> str:
        if not 1 <= expires_s <= MAX_PRESIGN_SECONDS:
            raise StorageError(f"expires_s must be 1..{MAX_PRESIGN_SECONDS}")
        return self.public_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": _check_key(key)},
            ExpiresIn=expires_s,
        )
