"""Private file storage adapter.

- ``local`` (default, free): files under PRIVATE_MEDIA_ROOT.
- ``s3``: any S3-compatible service (e.g. SeaweedFS, or a paid cloud later) via boto3.

Files are never served directly. Downloads go through permission-checked views or
short-lived signed links (apps.core.signed_links), whichever storage is used.
"""

from __future__ import annotations

import io
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import BinaryIO, Protocol

from django.conf import settings


class Storage(Protocol):
    def save(self, key: str, chunks: Iterable[bytes], content_type: str) -> None: ...
    def open(self, key: str) -> BinaryIO: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = Path(root)

    def path(self, key: str) -> Path:
        root = self.root.resolve()
        path = (root / key).resolve()
        if root not in path.parents:
            raise ValueError("Invalid storage key")
        return path

    def save(self, key: str, chunks: Iterable[bytes], content_type: str) -> None:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as fh:
            for chunk in chunks:
                fh.write(chunk)

    def open(self, key: str) -> BinaryIO:
        return self.path(key).open("rb")

    def exists(self, key: str) -> bool:
        return self.path(key).is_file()

    def delete(self, key: str) -> None:
        self.path(key).unlink(missing_ok=True)


class S3Storage:
    def __init__(self, bucket: str, **client_kwargs):
        import boto3  # imported only when S3 is configured

        self.bucket = bucket
        self.client = boto3.client("s3", **{k: v for k, v in client_kwargs.items() if v})

    def save(self, key: str, chunks: Iterable[bytes], content_type: str) -> None:
        body = io.BytesIO(b"".join(chunks))
        self.client.upload_fileobj(
            body, self.bucket, key, ExtraArgs={"ContentType": content_type, "ServerSideEncryption": "AES256"}
        )

    def open(self, key: str) -> BinaryIO:
        return io.BytesIO(self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read())

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)


@lru_cache(maxsize=1)
def _configured() -> Storage:
    if settings.FILE_STORAGE == "s3":
        return S3Storage(
            settings.S3_BUCKET,
            endpoint_url=settings.S3_ENDPOINT_URL,
            region_name=settings.S3_REGION,
            aws_access_key_id=settings.S3_ACCESS_KEY,
            aws_secret_access_key=settings.S3_SECRET_KEY,
        )
    return LocalStorage(settings.PRIVATE_MEDIA_ROOT)


def get_storage() -> Storage:
    # Local storage follows the current setting (tests change PRIVATE_MEDIA_ROOT per test).
    if settings.FILE_STORAGE != "s3":
        return LocalStorage(settings.PRIVATE_MEDIA_ROOT)
    return _configured()
