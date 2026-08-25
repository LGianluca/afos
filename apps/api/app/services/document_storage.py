"""Server-owned S3-compatible document storage boundary.

The browser only receives short-lived signed operations.  Bucket names and
object keys remain an implementation detail of this module and are never part
of a document API response.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from urllib.parse import urlsplit


class DocumentStorageError(RuntimeError):
    pass


class ObjectMissingError(DocumentStorageError):
    pass


@dataclass(frozen=True, slots=True, repr=False)
class UploadInstruction:
    url: str
    method: str
    headers: dict[str, str]
    expires_at: datetime


@dataclass(frozen=True, slots=True, repr=False)
class StoredObject:
    byte_size: int
    media_type: str
    sha256_digest: str


class DocumentStorage(Protocol):
    def upload_instruction(
        self, *, bucket: str, key: str, media_type: str, byte_size: int,
        sha256_digest: str, expires_at: datetime
    ) -> UploadInstruction: ...

    def inspect(self, *, bucket: str, key: str) -> StoredObject: ...

    def delete(self, *, bucket: str, key: str) -> None: ...

    def download_url(self, *, bucket: str, key: str, expires_at: datetime) -> str: ...


_BUCKET = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")


@dataclass(frozen=True, slots=True, repr=False)
class S3StorageSettings:
    endpoint: str
    bucket: str
    access_key_id: str
    secret_access_key: str = ""
    region: str = "us-east-1"

    def __post_init__(self) -> None:
        parsed = urlsplit(self.endpoint)
        if (
            parsed.scheme not in {"https", "http"}
            or not parsed.netloc
            or not _BUCKET.fullmatch(self.bucket)
        ):
            raise ValueError("document storage settings are invalid")
        if not self.access_key_id or not self.secret_access_key or not self.region:
            raise ValueError("document storage settings are invalid")


class S3CompatibleDocumentStorage:
    """boto3-backed S3-compatible storage adapter.

    boto3 owns Signature V4 details; hand-rolled signatures are a security
    liability and frequently incompatible with S3-compatible providers.
    """

    def __init__(self, settings: S3StorageSettings) -> None:
        self._settings = settings
        try:
            import boto3

            self._client = boto3.client(
                "s3",
                endpoint_url=settings.endpoint,
                aws_access_key_id=settings.access_key_id,
                aws_secret_access_key=settings.secret_access_key,
                region_name=settings.region,
            )
        except Exception as error:
            raise DocumentStorageError("S3 storage adapter is unavailable") from error

    def upload_instruction(
        self,
        *,
        bucket: str,
        key: str,
        media_type: str,
        byte_size: int,
        sha256_digest: str,
        expires_at: datetime,
    ) -> UploadInstruction:
        try:
            url = self._client.generate_presigned_url(
                "put_object",
                Params={
                    "Bucket": bucket,
                    "Key": key,
                    "ContentType": media_type,
                    "Metadata": {"sha256": sha256_digest},
                },
                ExpiresIn=max(1, int((expires_at - datetime.now(UTC)).total_seconds())),
                HttpMethod="PUT",
            )
        except Exception as error:
            raise DocumentStorageError("could not issue upload instruction") from error
        return UploadInstruction(
            url=url,
            method="PUT",
            headers={"Content-Type": media_type, "x-amz-meta-sha256": sha256_digest},
            expires_at=expires_at,
        )

    def inspect(self, *, bucket: str, key: str) -> StoredObject:
        try:
            value = self._client.head_object(Bucket=bucket, Key=key)
            digest = str(value.get("Metadata", {}).get("sha256", ""))
            return StoredObject(
                byte_size=int(value["ContentLength"]),
                media_type=str(value.get("ContentType", "")),
                sha256_digest=digest,
            )
        except Exception as error:
            raise ObjectMissingError("stored object is unavailable") from error

    def delete(self, *, bucket: str, key: str) -> None:
        try:
            self._client.delete_object(Bucket=bucket, Key=key)
        except Exception as error:
            raise DocumentStorageError("could not delete stored object") from error

    def download_url(self, *, bucket: str, key: str, expires_at: datetime) -> str:
        try:
            return str(
                self._client.generate_presigned_url(
                    "get_object",
                    Params={"Bucket": bucket, "Key": key},
                    ExpiresIn=max(
                        1, int((expires_at - datetime.now(UTC)).total_seconds())
                    ),
                    HttpMethod="GET",
                )
            )
        except Exception as error:
            raise DocumentStorageError("could not issue download URL") from error


def upload_expiry(now: datetime) -> datetime:
    return now + timedelta(minutes=10)


def download_expiry(now: datetime) -> datetime:
    return now + timedelta(minutes=5)
