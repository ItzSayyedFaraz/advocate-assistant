"""The PDF & document tools. Pure functions: bytes in, a Result out. Inputs are never changed.

Libraries: pypdf (BSD), pypdfium2 / PDFium (Apache-2.0 / BSD), Pillow (MIT-CMU), Tesseract
(Apache-2.0, via apps.utilities.ocr). No Ghostscript (AGPL) and no img2pdf/pikepdf (copyleft).
"""

from __future__ import annotations

import io
import re
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings

from apps.core.files import DOCX

PDF = "application/pdf"
ZIP = "application/zip"
TEXT = "text/plain"
DEVANAGARI = re.compile(r"[ऀ-ॿ]")

Progress = Callable[[int], None]


class ToolError(Exception):
    """A problem the user can fix; ``code`` is translated on the page."""

    def __init__(self, code: str, message: str, **params):
        super().__init__(message)
        self.code = code
        self.message = message
        self.params = params


@dataclass
class InputFile:
    name: str
    mime: str
    data: bytes


@dataclass
class Result:
    data: bytes
    mime: str
    name: str
    pages: int = 0
    warnings: list[dict] = field(default_factory=list)
    ocr_pages: int = 0
    engine: str = "builtin"


def stem(name: str) -> str:
    base = name.rsplit(".", 1)[0] if "." in name else name
    return base.strip()[:150] or "document"


def warn(code: str, **params) -> dict:
    return {"code": code, "params": params}


def page_list(pages: list[int]) -> str:
    return ", ".join(str(p) for p in pages[:20]) + (" …" if len(pages) > 20 else "")


# --- reading ------------------------------------------------------------------------------------
def read_pdf(data: bytes):
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ToolError("pdf_encrypted", "This PDF is password-protected. Remove the password first.")
        count = len(reader.pages)
    except ToolError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError) as exc:
        raise ToolError("pdf_unreadable", "This PDF could not be read. It may be damaged.") from exc
    if count == 0:
        raise ToolError("pdf_unreadable", "This PDF has no pages.")
    if count > settings.TOOL_MAX_PAGES:
        raise ToolError(
            "too_many_pages",
            f"This PDF has {count} pages; the limit is {settings.TOOL_MAX_PAGES}.",
            limit=settings.TOOL_MAX_PAGES,
        )
    return reader


def write(writer) -> bytes:
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def parse_pages(spec: str, count: int, *, allow_repeat: bool = False) -> list[int]:
    """'1-3, 5, 8-' -> [1, 2, 3, 5, 8, ..., count] (1-based, in the order written)."""
    spec = (spec or "").strip().lower()
    if spec in ("", "all"):
        return list(range(1, count + 1))
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        m = re.fullmatch(r"(\d+)?\s*(-)?\s*(\d+)?", part)
        if not part or not m or (m.group(1) is None and m.group(3) is None):
            raise ToolError("bad_pages", f"'{part}' is not a page or range (for example 1-3, 5).")
        start = int(m.group(1) or 1)
        end = int(m.group(3) or (count if m.group(2) else start))
        if not m.group(2):
            end = start
        if start < 1 or end > count or start > end:
            raise ToolError("pages_out_of_range", f"Pages must be between 1 and {count}.", count=count)
        out.extend(range(start, end + 1))
    if not allow_repeat and len(set(out)) != len(out):
        raise ToolError("bad_pages", "A page is listed twice.")
    return out


def parse_groups(spec: str, count: int) -> list[list[int]]:
    """Split groups: '1-3; 4-6' or '1-3, 4-6' -> one file per range."""
    groups = []
    for part in re.split(r"[;,]", spec or ""):
        if part.strip():
            groups.append(parse_pages(part, count))
    if not groups:
        raise ToolError("bad_pages", "Give the page ranges for each part, for example 1-3, 4-6.")
    return groups


# --- page tools ---------------------------------------------------------------------------------
def merge(inputs: list[InputFile], params: dict, progress: Progress) -> Result:
    from pypdf import PdfWriter

    if len(inputs) < 2:
        raise ToolError("need_two", "Choose at least two PDFs to merge.")
    writer = PdfWriter()
    total = 0
    for i, item in enumerate(inputs):
        reader = read_pdf(item.data)
        total += len(reader.pages)
        if total > settings.TOOL_MAX_PAGES:
            raise ToolError(
                "too_many_pages", "The merged PDF would be too long.", limit=settings.TOOL_MAX_PAGES
            )
        writer.append(reader)
        progress(int(90 * (i + 1) / len(inputs)))
    return Result(write(writer), PDF, f"{stem(inputs[0].name)} (merged).pdf", pages=total)


def _subset(reader, pages: list[int]) -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for p in pages:
        writer.add_page(reader.pages[p - 1])
    return write(writer)


def split(inputs: list[InputFile], params: dict, progress: Progress) -> Result:
    reader = read_pdf(inputs[0].data)
    count = len(reader.pages)
    if params.get("mode") == "ranges":
        groups = parse_groups(params.get("pages", ""), count)
    else:
        groups = [[p] for p in range(1, count + 1)]
    buf = io.BytesIO()
    base = stem(inputs[0].name)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for i, group in enumerate(groups):
            label = f"{group[0]}" if len(group) == 1 else f"{group[0]}-{group[-1]}"
            zf.writestr(f"{base} - pages {label}.pdf", _subset(reader, group))
            progress(int(90 * (i + 1) / len(groups)))
    return Result(buf.getvalue(), ZIP, f"{base} (split).zip", pages=count)


def extract(inputs: list[InputFile], params: dict, progress: Progress) -> Result:
    reader = read_pdf(inputs[0].data)
    pages = parse_pages(params.get("pages", ""), len(reader.pages))
    return Result(_subset(reader, pages), PDF, f"{stem(inputs[0].name)} (pages).pdf", pages=len(pages))


def reorder(inputs: list[InputFile], params: dict, progress: Progress) -> Result:
    reader = read_pdf(inputs[0].data)
    count = len(reader.pages)
    order = parse_pages(params.get("order", ""), count)
    if sorted(order) != list(range(1, count + 1)):
        raise ToolError("order_incomplete", f"List every page from 1 to {count} once.", count=count)
    return Result(_subset(reader, order), PDF, f"{stem(inputs[0].name)} (reordered).pdf", pages=count)


def rotate(inputs: list[InputFile], params: dict, progress: Progress) -> Result:
    from pypdf import PdfWriter

    angle = int(params.get("angle", 90))
    if angle not in (90, 180, 270):
        raise ToolError("bad_angle", "Rotate by 90, 180 or 270 degrees.")
    reader = read_pdf(inputs[0].data)
    pages = set(parse_pages(params.get("pages", ""), len(reader.pages)))
    writer = PdfWriter(clone_from=reader)
    for i, page in enumerate(writer.pages, start=1):
        if i in pages:
            page.rotate(angle)
    return Result(write(writer), PDF, f"{stem(inputs[0].name)} (rotated).pdf", pages=len(reader.pages))


def compress(inputs: list[InputFile], params: dict, progress: Progress) -> Result:
    from PIL import Image
    from pypdf import PdfWriter

    strong = params.get("level") == "strong"
    quality, max_side = (55, 1600) if strong else (80, 2400)
    original = inputs[0].data
    reader = read_pdf(original)
    writer = PdfWriter(clone_from=reader)
    n = len(writer.pages)
    for i, page in enumerate(writer.pages):
        for img in page.images:
            try:
                pil = img.image
                if pil is None or pil.mode not in ("RGB", "L") or len(img.data) < 40_000:
                    continue
                if max(pil.size) > max_side:
                    pil = pil.copy()
                    pil.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
                img.replace(pil, quality=quality)
            except Exception:  # noqa: BLE001, S112 - an unusual image is left as it was
                continue
        page.compress_content_streams(level=9)
        progress(int(85 * (i + 1) / n))
    writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    data = write(writer)
    name = f"{stem(inputs[0].name)} (smaller).pdf"
    if len(data) >= len(original):
        return Result(original, PDF, name, pages=n, warnings=[warn("not_smaller")])
    saved = round(100 * (1 - len(data) / len(original)))
    return Result(
        data,
        PDF,
        name,
        pages=n,
        warnings=[warn("compressed", before=len(original), after=len(data), saved=saved)],
    )


def images_to_pdf(inputs: list[InputFile], params: dict, progress: Progress) -> Result:
    from PIL import Image, ImageOps

    if not inputs:
        raise ToolError("need_one", "Choose at least one image.")
    if len(inputs) > settings.TOOL_MAX_PAGES:
        raise ToolError("too_many_pages", "Too many images.", limit=settings.TOOL_MAX_PAGES)
    a4 = params.get("page_size", "A4") == "A4"
    dpi = 200
    pages = []
    for i, item in enumerate(inputs):
        try:
            img = Image.open(io.BytesIO(item.data))
            if img.width * img.height > settings.TOOL_MAX_IMAGE_PIXELS:
                raise ToolError(
                    "image_too_large", f"{item.name} is too large (too many pixels).", name=item.name
                )
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                bg = Image.new("RGB", img.size, "white")
                bg.paste(img, mask=img.split()[-1])
                img = bg
            else:
                img = img.convert("RGB")
        except ToolError:
            raise
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise ToolError("image_unreadable", f"{item.name} could not be read.", name=item.name) from exc
        if a4:
            w, h = round(210 / 25.4 * dpi), round(297 / 25.4 * dpi)
            if img.width > img.height:  # landscape photo -> landscape page
                w, h = h, w
            margin = round(10 / 25.4 * dpi)
            fitted = ImageOps.contain(img, (w - 2 * margin, h - 2 * margin), Image.Resampling.LANCZOS)
            page = Image.new("RGB", (w, h), "white")
            page.paste(fitted, ((w - fitted.width) // 2, (h - fitted.height) // 2))
            img = page
        pages.append(img)
        progress(int(80 * (i + 1) / len(inputs)))
    buf = io.BytesIO()
    pages[0].save(buf, "PDF", save_all=True, append_images=pages[1:], resolution=dpi, quality=85)
    return Result(buf.getvalue(), PDF, f"{stem(inputs[0].name)}.pdf", pages=len(pages))


# --- text, OCR ----------------------------------------------------------------------------------
def page_texts(reader) -> list[str]:
    out = []
    for page in reader.pages:
        try:
            out.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - unreadable text on one page is treated as no text
            out.append("")
    return out


def has_text(text: str) -> bool:
    return len(re.sub(r"\s+", "", text)) >= 20


def extract_text(inputs: list[InputFile], params: dict, progress: Progress) -> Result:
    reader = read_pdf(inputs[0].data)
    texts = page_texts(reader)
    progress(80)
    empty = [i for i, t in enumerate(texts, start=1) if not has_text(t)]
    body = "\n\n".join(f"--- Page {i} ---\n{t.strip()}" for i, t in enumerate(texts, start=1))
    warnings = [warn("no_text_pages", pages=page_list(empty))] if empty else []
    return Result(
        body.encode("utf-8"), TEXT, f"{stem(inputs[0].name)}.txt", pages=len(texts), warnings=warnings
    )


def _render_page(pdfium_doc, index: int, dpi: int, path: Path) -> int:
    page = pdfium_doc[index]
    w, h = page.get_size()  # points
    scale = dpi / 72
    max_px = settings.TOOL_MAX_IMAGE_PIXELS
    if w * h * scale * scale > max_px:
        scale = (max_px / (w * h)) ** 0.5
    bitmap = page.render(scale=scale, grayscale=True)
    bitmap.to_pil().save(path, "PNG")
    return round(72 * scale)


def ocr(inputs: list[InputFile], params: dict, progress: Progress) -> Result:
    import pypdfium2 as pdfium
    from pypdf import PdfReader, PdfWriter, Transformation

    from .ocr import OcrUnavailable, get_engine

    engine = get_engine()
    if not engine.available():
        raise ToolError("ocr_unavailable", "Text recognition (OCR) is not installed on this server.")
    langs = [lang for lang in params.get("languages") or ["mar", "eng"] if lang in engine.languages()]
    if not langs:
        raise ToolError("ocr_languages", "None of the chosen languages is installed for OCR.")

    item = inputs[0]
    data = item.data
    if item.mime != PDF:
        data = images_to_pdf([item], {"page_size": "original"}, lambda _p: None).data
    reader = read_pdf(data)
    count = len(reader.pages)
    existing = page_texts(reader)
    to_do = [i for i in range(count) if params.get("redo") or not has_text(existing[i])]
    left = params.get("plan_pages_left")
    if left is not None and len(to_do) > int(left):
        raise ToolError(
            "plan_ocr_limit",
            f"Your plan has {left} OCR pages left this month; this file needs {len(to_do)}.",
            limit=int(left),
        )
    if len(to_do) > settings.OCR_MAX_PAGES:
        raise ToolError(
            "too_many_ocr_pages",
            f"OCR is limited to {settings.OCR_MAX_PAGES} pages at a time.",
            limit=settings.OCR_MAX_PAGES,
        )
    writer = PdfWriter(clone_from=reader)
    low: list[int] = []
    blank: list[int] = []
    confs: list[float] = []
    pdfium_doc = pdfium.PdfDocument(data)
    try:
        with tempfile.TemporaryDirectory(prefix="ocr-") as tmp:
            for n, index in enumerate(to_do):
                img = Path(tmp) / f"p{index}.png"
                dpi = _render_page(pdfium_doc, index, settings.OCR_DPI, img)
                try:
                    res = engine.recognise(img, langs, dpi)
                except OcrUnavailable as exc:
                    raise ToolError("ocr_unavailable", str(exc)) from exc
                except Exception as exc:  # noqa: BLE001 - timeouts / engine crash on one page
                    raise ToolError(
                        "ocr_failed", f"Text recognition failed on page {index + 1}.", page=index + 1
                    ) from exc
                if res.words == 0:
                    blank.append(index + 1)
                else:
                    confs.append(res.confidence or 0)
                    if (res.confidence or 0) < settings.OCR_LOW_CONFIDENCE:
                        low.append(index + 1)
                    layer = PdfReader(io.BytesIO(res.text_pdf)).pages[0]
                    page = writer.pages[index]
                    if page.rotation:
                        page.transfer_rotation_to_content()
                    box = page.mediabox
                    sx = float(box.width) / float(layer.mediabox.width)
                    sy = float(box.height) / float(layer.mediabox.height)
                    page.merge_transformed_page(
                        layer, Transformation().scale(sx, sy).translate(float(box.left), float(box.bottom))
                    )
                progress(5 + int(85 * (n + 1) / max(len(to_do), 1)))
    finally:
        pdfium_doc.close()
    warnings = []
    if len(to_do) < count:
        warnings.append(warn("had_text", pages=page_list([i + 1 for i in range(count) if i not in to_do])))
    if low:
        warnings.append(warn("low_confidence", pages=page_list(low), threshold=settings.OCR_LOW_CONFIDENCE))
    if blank:
        warnings.append(warn("no_text_found", pages=page_list(blank)))
    if confs:
        warnings.append(warn("confidence", average=round(sum(confs) / len(confs))))
    version = getattr(engine, "version", lambda: engine.name)()
    return Result(
        write(writer),
        PDF,
        f"{stem(item.name)} (searchable).pdf",
        pages=count,
        warnings=warnings,
        ocr_pages=len(to_do),
        engine=f"{version} ({'+'.join(langs)})"[:40],
    )


# --- Word <-> PDF ---------------------------------------------------------------------------------
def pdf_to_word(inputs: list[InputFile], params: dict, progress: Progress) -> Result:
    from apps.drafting import render

    from . import convert

    item = inputs[0]
    reader = read_pdf(item.data)
    name = f"{stem(item.name)}.docx"
    if convert.libreoffice_enabled():
        data = convert.libreoffice(item.data, ".pdf", "docx", infilter="writer_pdf_import")
        progress(90)
        return Result(
            data,
            DOCX,
            name,
            pages=len(reader.pages),
            warnings=[warn("layout_may_change")],
            engine="libreoffice",
        )
    texts = page_texts(reader)
    empty = [i for i, t in enumerate(texts, start=1) if not has_text(t)]
    if len(empty) == len(texts):
        raise ToolError(
            "needs_ocr", "This PDF has no text (it is a scan). Make it searchable with OCR first."
        )
    progress(50)
    doc = convert.text_to_doc(texts)
    language = "mr" if DEVANAGARI.search("".join(texts)) else "en"
    data = render.to_docx(doc, render.DEFAULT_SETUP, title=stem(item.name), language=language)
    warnings = [warn("text_only")]
    if empty:
        warnings.append(warn("no_text_pages", pages=page_list(empty)))
    return Result(data, DOCX, name, pages=len(texts), warnings=warnings)


def word_to_pdf(inputs: list[InputFile], params: dict, progress: Progress) -> Result:
    from apps.drafting import render

    from . import convert

    item = inputs[0]
    name = f"{stem(item.name)}.pdf"
    dropped: list[str] = []
    engine = "builtin"
    if convert.libreoffice_enabled():
        data = convert.libreoffice(item.data, ".docx", "pdf")
        engine = "libreoffice"
    else:
        doc, setup, dropped = convert.docx_to_doc(item.data)
        progress(40)
        data = render.to_pdf(doc, setup, title=stem(item.name), page_label="{page} / {pages}")
    pages = len(read_pdf(data).pages)
    warnings = [warn("layout_may_change")]
    if dropped:
        warnings.append(warn("dropped", items=", ".join(dropped)))
    return Result(data, PDF, name, pages=pages, warnings=warnings, engine=engine)


OPS: dict[str, Callable[[list[InputFile], dict, Progress], Result]] = {
    "images_to_pdf": images_to_pdf,
    "merge": merge,
    "split": split,
    "extract": extract,
    "reorder": reorder,
    "rotate": rotate,
    "compress": compress,
    "ocr": ocr,
    "extract_text": extract_text,
    "pdf_to_word": pdf_to_word,
    "word_to_pdf": word_to_pdf,
}

ALLOWED_INPUTS: dict[str, set[str]] = {
    "images_to_pdf": {"image/jpeg", "image/png"},
    "ocr": {PDF, "image/jpeg", "image/png"},
    "word_to_pdf": {DOCX},
}
MULTI_INPUT = {"images_to_pdf", "merge"}


def allowed_for(tool: str) -> set[str]:
    return ALLOWED_INPUTS.get(tool, {PDF})
