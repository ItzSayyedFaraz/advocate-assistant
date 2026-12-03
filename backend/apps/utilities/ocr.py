"""OCR adapter. Default engine: Tesseract (Apache-2.0) with eng, hin and mar language data.

OCRmyPDF is not used because it needs Ghostscript (AGPL) for its normal pipeline (D-077).
Instead each page is rendered with PDFium (pypdfium2), Tesseract makes an invisible text layer
(``textonly_pdf``), and the layer is laid over the *original* page - the page itself is not
re-compressed or changed. Another engine (e.g. a paid OCR API) can replace ``TesseractEngine``
by implementing ``recognise``.
"""

from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from django.conf import settings

LANGS = ("mar", "hin", "eng")
WINDOWS_DEFAULT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


@dataclass
class PageResult:
    text_pdf: bytes  # one-page PDF with invisible text only
    text: str
    confidence: float | None  # mean word confidence 0-100; None when no words were found
    words: int


class OcrEngine(Protocol):
    name: str

    def available(self) -> bool: ...
    def languages(self) -> set[str]: ...
    def recognise(self, image_path: Path, langs: list[str], dpi: int) -> PageResult: ...


class OcrUnavailable(Exception):
    pass


def _cmd() -> str | None:
    configured = getattr(settings, "TESSERACT_CMD", "")
    if configured:
        return configured if Path(configured).exists() or shutil.which(configured) else None
    found = shutil.which("tesseract")
    if found:
        return found
    return str(WINDOWS_DEFAULT) if WINDOWS_DEFAULT.exists() else None


def _env() -> dict:
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    if getattr(settings, "TESSDATA_PREFIX", ""):
        env["TESSDATA_PREFIX"] = settings.TESSDATA_PREFIX
    return env


def parse_tsv(tsv: str) -> tuple[str, float | None, int]:
    """Tesseract TSV -> (text with line breaks, mean word confidence, word count)."""
    lines: dict[tuple, list[str]] = {}
    confs: list[float] = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        word = (row.get("text") or "").strip()
        try:
            conf = float(row.get("conf") or -1)
        except ValueError:
            conf = -1
        if row.get("level") != "5" or not word or conf < 0:
            continue
        confs.append(conf)
        key = (row["block_num"], row["par_num"], row["line_num"])
        lines.setdefault(key, []).append(word)
    text = "\n".join(" ".join(words) for words in lines.values())
    mean = round(sum(confs) / len(confs), 1) if confs else None
    return text, mean, len(confs)


class TesseractEngine:
    name = "tesseract"

    def available(self) -> bool:
        return _cmd() is not None

    def version(self) -> str:
        return _version()

    def languages(self) -> set[str]:
        return set(_languages())

    def recognise(self, image_path: Path, langs: list[str], dpi: int) -> PageResult:
        cmd = _cmd()
        if cmd is None:
            raise OcrUnavailable("Tesseract is not installed.")
        out = image_path.with_suffix("")
        args = [
            cmd, str(image_path), str(out),
            "-l", "+".join(langs),
            "--dpi", str(dpi),
            "-c", "textonly_pdf=1",
            "pdf", "tsv",
        ]  # fmt: skip
        subprocess.run(  # noqa: S603 - fixed argument list, no shell
            args, check=True, capture_output=True, timeout=settings.OCR_PAGE_TIMEOUT, env=_env()
        )
        text, conf, words = parse_tsv(out.with_suffix(".tsv").read_text(encoding="utf-8", errors="replace"))
        return PageResult(out.with_suffix(".pdf").read_bytes(), text, conf, words)


@lru_cache(maxsize=1)
def _languages() -> tuple[str, ...]:
    cmd = _cmd()
    if cmd is None:
        return ()
    try:
        res = subprocess.run(  # noqa: S603
            [cmd, "--list-langs"], capture_output=True, text=True, timeout=20, env=_env()
        )
    except (OSError, subprocess.SubprocessError):
        return ()
    found = {line.strip() for line in (res.stdout + res.stderr).splitlines()}
    return tuple(lang for lang in LANGS if lang in found)


@lru_cache(maxsize=1)
def _version() -> str:
    cmd = _cmd()
    if cmd is None:
        return ""
    try:
        res = subprocess.run([cmd, "--version"], capture_output=True, text=True, timeout=20)  # noqa: S603
    except (OSError, subprocess.SubprocessError):
        return ""
    first = (res.stdout or res.stderr).splitlines()[:1]
    return first[0].strip() if first else "tesseract"


def get_engine() -> OcrEngine:
    return TesseractEngine()
