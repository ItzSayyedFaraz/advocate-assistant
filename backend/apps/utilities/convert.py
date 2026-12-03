"""Word <-> PDF conversion adapter.

- LibreOffice headless (MPL-2.0, run as a separate program) when it is installed and
  DOC_CONVERTER is "auto" or "libreoffice". Best layout.
- Built-in fallback (no extra software): Word -> our rich-text document -> Chromium PDF, and
  PDF text -> Word. Text, headings, lists, tables, bold/italic/underline and alignment are kept;
  images, headers/footers and exact layout are not, and the user is warned (D-079).
"""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.conf import settings

from .pdfops import ToolError

WINDOWS_DEFAULT = Path(r"C:\Program Files\LibreOffice\program\soffice.exe")


def soffice() -> str | None:
    configured = getattr(settings, "LIBREOFFICE_CMD", "")
    if configured:
        return configured if Path(configured).exists() or shutil.which(configured) else None
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    return str(WINDOWS_DEFAULT) if WINDOWS_DEFAULT.exists() else None


def libreoffice_enabled() -> bool:
    return settings.DOC_CONVERTER != "builtin" and soffice() is not None


def libreoffice(data: bytes, suffix: str, target: str, infilter: str | None = None) -> bytes:
    cmd = soffice()
    if cmd is None:
        raise ToolError("convert_unavailable", "LibreOffice is not installed on this server.")
    with tempfile.TemporaryDirectory(prefix="lo-") as tmp:
        src = Path(tmp) / f"input{suffix}"
        src.write_bytes(data)
        out_dir = Path(tmp) / "out"
        args = [
            cmd,
            f"-env:UserInstallation={(Path(tmp) / 'profile').as_uri()}",
            "--headless", "--norestore", "--nolockcheck", "--nodefault",
            *([f"--infilter={infilter}"] if infilter else []),
            "--convert-to", target, "--outdir", str(out_dir), str(src),
        ]  # fmt: skip
        try:
            subprocess.run(  # noqa: S603 - fixed argument list, no shell
                args, check=True, capture_output=True, timeout=settings.CONVERT_TIMEOUT
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ToolError("convert_failed", "The file could not be converted.") from exc
        result = out_dir / f"input.{target.split(':', 1)[0]}"
        if not result.exists():
            raise ToolError("convert_failed", "The file could not be converted.")
        return result.read_bytes()


# --- built-in: PDF text -> document ---------------------------------------------------------------
def _para(lines: list[str]) -> dict:
    content: list[dict] = []
    for i, line in enumerate(lines):
        if i:
            content.append({"type": "hardBreak"})
        if line:
            content.append({"type": "text", "text": line})
    return {"type": "paragraph", "content": content}


def text_to_doc(page_texts: list[str]) -> dict:
    """Each blank-line separated chunk becomes a paragraph; line breaks inside are kept."""
    nodes = []
    for text in page_texts:
        for chunk in re.split(r"\n\s*\n", text.strip()):
            lines = [ln.rstrip() for ln in chunk.splitlines() if ln.strip()]
            if lines:
                nodes.append(_para(lines))
    return {"type": "doc", "content": nodes}


# --- built-in: Word -> document -------------------------------------------------------------------
ALIGN = {1: "center", 2: "right", 3: "justify"}


def _runs(paragraph) -> list[dict]:
    out: list[dict] = []
    for run in paragraph.runs:
        marks = []
        if run.bold:
            marks.append({"type": "bold"})
        if run.italic:
            marks.append({"type": "italic"})
        if run.underline:
            marks.append({"type": "underline"})
        if run.font.strike:
            marks.append({"type": "strike"})
        for i, piece in enumerate((run.text or "").replace("\t", " ").split("\n")):
            if i:
                out.append({"type": "hardBreak"})
            if piece:
                node = {"type": "text", "text": piece}
                if marks:
                    node["marks"] = marks
                out.append(node)
    return out


def _list_kind(paragraph) -> str | None:
    style = (paragraph.style.name if paragraph.style is not None else "") or ""
    p_pr = paragraph._p.pPr
    numbered = p_pr is not None and p_pr.numPr is not None
    if style.startswith("List Number") or (numbered and "Bullet" not in style and "Number" in style):
        return "orderedList"
    if style.startswith("List") or numbered:
        return "bulletList"
    return None


def _block(paragraph) -> dict:
    style = (paragraph.style.name if paragraph.style is not None else "") or ""
    content = _runs(paragraph)
    attrs = {}
    align = ALIGN.get(int(paragraph.alignment)) if paragraph.alignment is not None else None
    if align:
        attrs["textAlign"] = align
    m = re.match(r"Heading (\d)", style)
    if m or style == "Title":
        attrs["level"] = min(int(m.group(1)), 3) if m else 1
        return {"type": "heading", "attrs": attrs, "content": content}
    node = {"type": "paragraph", "content": content}
    if attrs:
        node["attrs"] = attrs
    return node


def _table(table, paragraph_cls, parent) -> dict:
    rows = []
    for row in table.rows:
        cells, seen = [], set()
        for cell in row.cells:
            if id(cell._tc) in seen:  # a merged cell is repeated by python-docx
                continue
            seen.add(id(cell._tc))
            paras = [_block(p) for p in cell.paragraphs] or [{"type": "paragraph", "content": []}]
            cells.append({"type": "tableCell", "content": paras})
        if cells:
            rows.append({"type": "tableRow", "content": cells})
    return {"type": "table", "content": rows}


def docx_to_doc(data: bytes) -> tuple[dict, dict, list[str]]:
    """Return (document, page setup, list of things that could not be carried over)."""
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    from apps.drafting import render

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 - python-docx raises several error types
        raise ToolError("word_unreadable", "This Word file could not be read.") from exc

    nodes: list[dict] = []
    current_list: dict | None = None
    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            paragraph = Paragraph(child, document)
            kind = _list_kind(paragraph)
            block = _block(paragraph)
            if kind:
                if current_list is None or current_list["type"] != kind:
                    current_list = {"type": kind, "content": []}
                    nodes.append(current_list)
                block = {"type": "paragraph", "content": block.get("content", [])}
                current_list["content"].append({"type": "listItem", "content": [block]})
                continue
            current_list = None
            nodes.append(block)
        elif tag == "tbl":
            current_list = None
            nodes.append(_table(Table(child, document), Paragraph, document))

    dropped = []
    if any("image" in rel.reltype for rel in document.part.rels.values()):
        dropped.append("images")
    section = document.sections[0] if document.sections else None
    if section is not None and any(
        p.text.strip() for part in (section.header, section.footer) for p in part.paragraphs
    ):
        dropped.append("header/footer")

    setup = dict(render.DEFAULT_SETUP, margins=dict(render.DEFAULT_SETUP["margins"]))
    if section is not None and section.page_height is not None:
        setup["paper"] = "Legal" if section.page_height.mm > 330 else "A4"

        def mm(value, default):
            return min(max(round(value.mm), 5), 60) if value is not None else default

        setup["margins"] = {
            "top": mm(section.top_margin, 25),
            "right": mm(section.right_margin, 25),
            "bottom": mm(section.bottom_margin, 25),
            "left": mm(section.left_margin, 25),
        }
    setup["page_numbers"] = False
    return {"type": "doc", "content": nodes}, render.clean_setup(setup), dropped
