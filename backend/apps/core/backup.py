"""Backup and restore (Phase 11, D-138).

A backup is one folder ``backup-YYYYMMDD-HHMMSS`` holding:

* ``database.dump`` - PostgreSQL custom-format dump (``pg_dump -Fc``), or ``database.sqlite3``
* ``files.tar.gz``  - the private uploads folder (local storage). S3-compatible storage is backed
  up by the bucket's own versioning / replication instead (see docs/DEPLOYMENT.md).
* ``manifest.json`` - app version, time, latest migration of every app and a SHA-256 of each file.

With ``BACKUP_ENCRYPTION_KEY`` set (32 random bytes, base64), every file is encrypted with
AES-256-GCM in 1 MB chunks (``.enc``); each chunk is bound to its position and the last one is
marked, so a reordered, cut or changed file is refused. **Without the key a backup cannot be
restored**: keep the key outside the server (e.g. in a password manager).
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import tarfile
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder

MAGIC = b"AABK1\n"
CHUNK = 1024 * 1024


class BackupError(Exception):
    pass


# ------------------------------------------------------------------------------------ crypto


def _key() -> bytes | None:
    raw = os.environ.get("BACKUP_ENCRYPTION_KEY", "").strip()
    if not raw:
        return None
    key = base64.b64decode(raw)
    if len(key) != 32:
        raise BackupError("BACKUP_ENCRYPTION_KEY must be 32 bytes, base64-encoded.")
    return key


def new_key() -> str:
    return base64.b64encode(os.urandom(32)).decode()


def encrypt_file(src: Path, dst: Path, key: bytes) -> None:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    aes = AESGCM(key)
    size = src.stat().st_size
    with src.open("rb") as fin, dst.open("wb") as fout:
        fout.write(MAGIC)
        index, done = 0, 0
        while True:
            chunk = fin.read(CHUNK)
            done += len(chunk)
            last = done >= size
            nonce = os.urandom(12)
            aad = struct.pack(">QB", index, 1 if last else 0)
            ct = aes.encrypt(nonce, chunk, aad)
            fout.write(struct.pack(">IB", len(ct), 1 if last else 0) + nonce + ct)
            index += 1
            if last:
                break


def decrypt_file(src: Path, dst: Path, key: bytes) -> None:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    aes = AESGCM(key)
    with src.open("rb") as fin, dst.open("wb") as fout:
        if fin.read(len(MAGIC)) != MAGIC:
            raise BackupError(f"{src.name} is not an encrypted backup file.")
        index = 0
        while True:
            head = fin.read(5)
            if len(head) < 5:
                raise BackupError(f"{src.name} is cut short.")
            length, last = struct.unpack(">IB", head)
            nonce, ct = fin.read(12), fin.read(length)
            try:
                fout.write(aes.decrypt(nonce, ct, struct.pack(">QB", index, last)))
            except InvalidTag as exc:
                raise BackupError(f"{src.name} was changed or the key is wrong.") from exc
            index += 1
            if last:
                if fin.read(1):
                    raise BackupError(f"{src.name} has extra data after the end.")
                return


# ------------------------------------------------------------------------------------ helpers


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def _db() -> dict:
    return settings.DATABASES["default"]


def _pg_env(db: dict) -> dict:
    env = dict(os.environ)
    if db.get("PASSWORD"):
        env["PGPASSWORD"] = str(db["PASSWORD"])
    return env


def _pg_args(db: dict) -> list[str]:
    args = []
    for flag, key in (("-h", "HOST"), ("-p", "PORT"), ("-U", "USER")):
        if db.get(key):
            args += [flag, str(db[key])]
    return args


def _migrations() -> dict:
    latest: dict[str, str] = {}
    for app, name in (
        MigrationRecorder(connection).migration_qs.order_by("app", "name").values_list("app", "name")
    ):
        latest[app] = name
    return latest


# ------------------------------------------------------------------------------------ backup


def create(target_dir: Path, *, media_root: Path | None = None, now: dt.datetime | None = None) -> Path:
    now = now or dt.datetime.now(dt.UTC)
    media_root = Path(media_root or settings.PRIVATE_MEDIA_ROOT)
    out = Path(target_dir) / f"backup-{now:%Y%m%d-%H%M%S}"
    out.mkdir(parents=True, exist_ok=False)
    os.chmod(out, 0o700)
    db = _db()
    files: list[Path] = []
    try:
        if connection.vendor == "postgresql":
            dump = out / "database.dump"
            cmd = [
                "pg_dump",
                "-Fc",
                "--no-owner",
                "--no-privileges",
                *_pg_args(db),
                "-f",
                str(dump),
                str(db["NAME"]),
            ]
            subprocess.run(cmd, check=True, env=_pg_env(db), capture_output=True)  # noqa: S603 - fixed arguments
            files.append(dump)
        elif connection.vendor == "sqlite":
            dump = out / "database.sqlite3"
            src = sqlite3.connect(str(db["NAME"]))
            dst = sqlite3.connect(str(dump))
            with dst:
                src.backup(dst)  # consistent copy while the app runs
            src.close()
            dst.close()
            files.append(dump)
        else:
            raise BackupError(f"Unsupported database: {connection.vendor}")

        tar_path = out / "files.tar.gz"
        with tarfile.open(tar_path, "w:gz") as tar:
            if media_root.exists():
                tar.add(media_root, arcname="private_media")
        files.append(tar_path)

        key = _key()
        manifest = {
            "format": 1,
            "app_version": getattr(settings, "APP_VERSION", ""),
            "created_at": now.isoformat(),
            "database": connection.vendor,
            "encrypted": key is not None,
            "migrations": _migrations(),
            "files": {},
        }
        for f in files:
            final = f
            if key is not None:
                final = f.with_name(f.name + ".enc")
                encrypt_file(f, final, key)
                f.unlink()
            manifest["files"][final.name] = {"sha256": sha256(final), "size": final.stat().st_size}
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        for p in out.iterdir():
            os.chmod(p, 0o600)
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise
    return out


def prune(target_dir: Path, keep: int) -> list[Path]:
    backups = sorted(p for p in Path(target_dir).glob("backup-*") if p.is_dir())
    removed = backups[:-keep] if keep > 0 else []
    for p in removed:
        shutil.rmtree(p)
    return removed


def verify(folder: Path) -> dict:
    folder = Path(folder)
    manifest_path = folder / "manifest.json"
    if not manifest_path.exists():
        raise BackupError("manifest.json is missing.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for name, meta in manifest["files"].items():
        path = folder / name
        if not path.exists():
            raise BackupError(f"{name} is missing.")
        if sha256(path) != meta["sha256"]:
            raise BackupError(f"{name} does not match its checksum.")
    return manifest


# ------------------------------------------------------------------------------------ restore


def _plain(folder: Path, name: str, work: Path, key: bytes | None, encrypted: bool) -> Path | None:
    path = folder / (name + ".enc" if encrypted else name)
    if not path.exists():
        return None
    if not encrypted:
        return path
    if key is None:
        raise BackupError("This backup is encrypted: set BACKUP_ENCRYPTION_KEY.")
    out = work / name
    decrypt_file(path, out, key)
    return out


def restore(folder: Path, *, media_root: Path | None = None, work_dir: Path | None = None) -> dict:
    """Replace the database and private files with the backup's. Stop the app and workers first."""
    folder = Path(folder)
    manifest = verify(folder)
    media_root = Path(media_root or settings.PRIVATE_MEDIA_ROOT)
    key = _key()
    work = Path(work_dir or folder / ".restore-work")
    work.mkdir(exist_ok=True)
    try:
        db = _db()
        if manifest["database"] != connection.vendor:
            raise BackupError(f"Backup is from {manifest['database']}, this server uses {connection.vendor}.")
        if connection.vendor == "postgresql":
            dump = _plain(folder, "database.dump", work, key, manifest["encrypted"])
            connection.close()
            flags = ["--clean", "--if-exists", "--no-owner", "--no-privileges", "--single-transaction"]
            cmd = ["pg_restore", *flags, *_pg_args(db), "-d", str(db["NAME"]), str(dump)]
            subprocess.run(cmd, check=True, env=_pg_env(db), capture_output=True)  # noqa: S603 - fixed arguments
        else:
            dump = _plain(folder, "database.sqlite3", work, key, manifest["encrypted"])
            connection.close()
            src = sqlite3.connect(str(dump))
            dst = sqlite3.connect(str(db["NAME"]))
            with dst:
                src.backup(dst)
            src.close()
            dst.close()

        tar_path = _plain(folder, "files.tar.gz", work, key, manifest["encrypted"])
        staging = work / "media"
        with tarfile.open(tar_path, "r:gz") as tar:
            tar.extractall(staging, filter="data")  # "data" filter refuses links and paths outside
        restored = staging / "private_media"
        if media_root.exists():
            shutil.rmtree(media_root)
        media_root.parent.mkdir(parents=True, exist_ok=True)
        if restored.exists():
            shutil.move(str(restored), str(media_root))
        else:
            media_root.mkdir()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return manifest
