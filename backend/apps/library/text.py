"""Turn extracted PDF text into numbered paragraphs.

Judgments usually number their paragraphs ("1.", "2.", ...). When at least three numbered
paragraphs follow each other in order we split there and keep the printed number as `label`.
Otherwise we group lines into blocks that end at a sentence end. Our own `number` (1..n) is
always sequential so links never break.
"""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass

PAGE_NUMBER = re.compile(r"^\s*(?:page\s*)?\d{1,4}\s*(?:of\s*\d{1,4})?\s*$", re.IGNORECASE)
NUMBERED = re.compile(r"^\s*(\d{1,3})\s*\.\s+(?=\S)")
SENTENCE_END = re.compile(r"[.:;?!\"”')]\s*$")
TARGET = 900  # characters per un-numbered block
MAX_PARAGRAPH = 6000


@dataclass
class Para:
    label: str
    page: int
    text: str


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def pdf_pages(data: bytes) -> list[str]:
    """Text of each page (empty strings for scanned pages)."""
    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(data))
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - a broken page must not stop the rest
            pages.append("")
    return pages


def _lines(pages: list[str]) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for i, page in enumerate(pages, start=1):
        for raw in page.replace("\r", "").split("\n"):
            line = " ".join(raw.split())
            if line and not PAGE_NUMBER.match(line):
                out.append((i, line))
    return out


def _numbered_starts(lines: list[tuple[int, str]]) -> list[int]:
    """Indexes of lines that start paragraph 1, 2, 3 ... in order."""
    starts: list[int] = []
    expected = 1
    for idx, (_, line) in enumerate(lines):
        m = NUMBERED.match(line)
        if m and int(m.group(1)) == expected:
            starts.append(idx)
            expected += 1
    return starts if len(starts) >= 3 else []


def _blocks(lines: list[tuple[int, str]]) -> list[Para]:
    paras: list[Para] = []
    buf: list[str] = []
    page = lines[0][0] if lines else 1
    for p, line in lines:
        if not buf:
            page = p
        buf.append(line)
        size = sum(len(x) + 1 for x in buf)
        if (size >= TARGET and SENTENCE_END.search(line)) or size >= MAX_PARAGRAPH:
            paras.append(Para("", page, " ".join(buf)))
            buf = []
    if buf:
        paras.append(Para("", page, " ".join(buf)))
    return paras


def split_paragraphs(pages: list[str]) -> list[Para]:
    lines = _lines(pages)
    if not lines:
        return []
    starts = _numbered_starts(lines)
    if not starts:
        return _blocks(lines)
    paras = _blocks(lines[: starts[0]]) if starts[0] else []
    bounds = [*starts, len(lines)]
    for n, (a, b) in enumerate(zip(bounds, bounds[1:], strict=False), start=1):
        chunk = lines[a:b]
        text = " ".join(line for _, line in chunk)
        text = NUMBERED.sub("", text, count=1)
        # very long numbered paragraphs (e.g. a final order with annexures) stay whole up to a limit
        while len(text) > MAX_PARAGRAPH:
            cut = text.rfind(". ", 0, MAX_PARAGRAPH) + 1 or MAX_PARAGRAPH
            paras.append(Para(str(n), chunk[0][0], text[:cut].strip()))
            text = text[cut:].strip()
        if text:
            paras.append(Para(str(n), chunk[0][0], text))
    return paras
