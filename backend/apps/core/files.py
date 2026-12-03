"""Private file storage with upload validation.

Files are stored through the storage adapter (apps.core.storage) with random names and are
never served directly; downloads go through permission-checked views or short-lived signed
links. Type is detected from the file's content (not from the name or browser content type).
"""

import hashlib
import secrets
import zipfile
from typing import BinaryIO

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from rest_framework.exceptions import ValidationError

from .storage import get_storage

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

SIGNATURES: dict[str, tuple[bytes, str]] = {
    "application/pdf": (b"%PDF-", ".pdf"),
    "image/jpeg": (b"\xff\xd8\xff", ".jpg"),
    "image/png": (b"\x89PNG\r\n\x1a\n", ".png"),
    DOCX: (b"PK\x03\x04", ".docx"),
}
LABELS = {"application/pdf": "PDF", "image/jpeg": "JPG", "image/png": "PNG", DOCX: "Word (.docx)"}
MAX_DOCX_UNPACKED = 200 * 1024 * 1024  # zip-bomb guard


def _docx_ok(upload: UploadedFile) -> bool:
    """A real Word document: word/document.xml present, no macros, sane unpacked size."""
    upload.seek(0)
    try:
        with zipfile.ZipFile(upload) as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names or "[Content_Types].xml" not in names:
                return False
            if any(n.lower().endswith("vbaproject.bin") for n in names):
                return False
            if sum(i.file_size for i in zf.infolist()) > MAX_DOCX_UNPACKED:
                return False
    except (zipfile.BadZipFile, OSError, ValueError):
        return False
    finally:
        upload.seek(0)
    return True


def detect_type(upload: UploadedFile) -> str | None:
    upload.seek(0)
    head = upload.read(16)
    upload.seek(0)
    for mime, (magic, _) in SIGNATURES.items():
        if head.startswith(magic):
            if mime == DOCX and not _docx_ok(upload):
                return None
            return mime
    return None


def validate_upload(upload: UploadedFile, allowed: set[str], max_bytes: int | None = None) -> str:
    max_bytes = max_bytes or settings.MAX_UPLOAD_BYTES
    if upload.size is None or upload.size == 0:
        raise ValidationError({"file": ["The file is empty."]}, code="empty_file")
    if upload.size > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise ValidationError({"file": [f"The file is larger than {limit_mb} MB."]}, code="file_too_large")
    mime = detect_type(upload)
    if mime not in allowed:
        names = ", ".join(LABELS[m] for m in SIGNATURES if m in allowed)
        raise ValidationError({"file": [f"Only these file types are allowed: {names}."]}, code="file_type")
    return mime


def store_private(upload: UploadedFile, mime: str, folder: str) -> str:
    """Save the upload with a random name; return its storage key."""
    key = f"{folder}/{secrets.token_hex(16)}{SIGNATURES[mime][1]}"
    upload.seek(0)
    get_storage().save(key, upload.chunks(), mime)
    return key


def store_bytes(data: bytes, mime: str, folder: str) -> str:
    key = f"{folder}/{secrets.token_hex(16)}{SIGNATURES[mime][1]}"
    get_storage().save(key, [data], mime)
    return key


def sha256_of(upload: UploadedFile) -> str:
    upload.seek(0)
    digest = hashlib.sha256()
    for chunk in upload.chunks():
        digest.update(chunk)
    upload.seek(0)
    return digest.hexdigest()


def open_private(key: str) -> BinaryIO:
    return get_storage().open(key)


def private_path(key: str):
    """Local-disk path (local storage only; kept for older callers)."""
    from .storage import LocalStorage

    return LocalStorage(settings.PRIVATE_MEDIA_ROOT).path(key)
