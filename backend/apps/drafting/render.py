"""Page setup and rendering of rich-text drafts to PDF (Chromium) and Word (python-docx).

Supported content: paragraphs (with alignment), headings 1–3, bullet and numbered lists,
tables, block quotes, horizontal rules, line breaks; bold, italic, underline, strike.
"""

from __future__ import annotations

import io
from decimal import Decimal

from django.utils.html import escape
from rest_framework.exceptions import ValidationError

PAPER_MM = {"A4": (210, 297), "Legal": (215.9, 355.6)}
FONTS = ("Noto Sans Devanagari", "Mukta")
DEFAULT_SETUP = {
    "paper": "A4",
    "margins": {"top": 25, "right": 25, "bottom": 25, "left": 35},
    "font_family": "Noto Sans Devanagari",
    "font_size": 12,
    "line_spacing": 1.5,
    "header": "",
    "footer": "",
    "page_numbers": True,
    "letterhead": False,
}


def setup_from_preset(preset) -> dict:
    setup = dict(DEFAULT_SETUP, margins=dict(DEFAULT_SETUP["margins"]))
    if preset is not None:
        setup.update(
            paper=preset.paper,
            margins={
                "top": preset.margin_top_mm,
                "right": preset.margin_right_mm,
                "bottom": preset.margin_bottom_mm,
                "left": preset.margin_left_mm,
            },
            font_family=preset.font_family,
            font_size=float(preset.font_size_pt),
            line_spacing=float(preset.line_spacing),
        )
    return setup


def clean_setup(raw, base: dict | None = None) -> dict:
    """Validate page setup; unknown keys are dropped, missing keys keep their current value."""
    if not isinstance(raw, dict):
        raise ValidationError({"page_setup": ["Page setup must be an object."]})
    out = dict(base or DEFAULT_SETUP)
    out["margins"] = dict(out.get("margins") or DEFAULT_SETUP["margins"])
    errors = {}
    if "paper" in raw:
        if raw["paper"] not in PAPER_MM:
            errors["paper"] = "Choose A4 or Legal."
        out["paper"] = raw["paper"]
    if "margins" in raw:
        for side in ("top", "right", "bottom", "left"):
            try:
                value = float(raw["margins"].get(side, out["margins"][side]))
            except (TypeError, ValueError, AttributeError):
                value = -1
            if not 5 <= value <= 60:
                errors["margins"] = "Margins must be between 5 and 60 mm."
            out["margins"][side] = value
    if "font_family" in raw:
        if raw["font_family"] not in FONTS:
            errors["font_family"] = "Unknown font."
        out["font_family"] = raw["font_family"]
    for key, low, high, msg in (
        ("font_size", 8, 20, "Font size must be between 8 and 20."),
        ("line_spacing", 1, 3, "Line spacing must be between 1 and 3."),
    ):
        if key in raw:
            try:
                value = float(raw[key])
            except (TypeError, ValueError):
                value = -1
            if not low <= value <= high:
                errors[key] = msg
            out[key] = value
    for key in ("header", "footer"):
        if key in raw:
            value = str(raw[key] or "")
            if len(value) > 200:
                errors[key] = "Keep it under 200 characters."
            out[key] = value
    for key in ("page_numbers", "letterhead"):
        if key in raw:
            out[key] = bool(raw[key])
    if errors:
        raise ValidationError(
            {"page_setup": [f"{k}: {v}" for k, v in errors.items()]}, code="invalid_page_setup"
        )
    return out


def blocks_to_doc(content: dict) -> dict:
    """Commit content -> one rich-text document."""
    nodes = []
    for block in content.get("blocks", []):
        node = block.get("node") or {
            "type": "paragraph",
            "content": [{"type": "text", "text": block["text"]}] if block["text"] else [],
        }
        nodes.append(node)
    return {"type": "doc", "content": nodes}


# --- HTML (for PDF) -----------------------------------------------------------------------------
INLINE = {"bold": "strong", "italic": "em", "underline": "u", "strike": "s"}
ALIGN = {"left", "center", "right", "justify"}


def _inline_html(node: dict) -> str:
    if node.get("type") == "hardBreak":
        return "<br>"
    if node.get("type") != "text":
        return "".join(_inline_html(c) for c in node.get("content") or [])
    html = escape(node.get("text", ""))
    for mark in node.get("marks") or []:
        tag = INLINE.get(mark.get("type"))
        if tag:
            html = f"<{tag}>{html}</{tag}>"
    return html


def _align(node: dict) -> str:
    align = (node.get("attrs") or {}).get("textAlign")
    return f' style="text-align:{align}"' if align in ALIGN else ""


def node_html(node: dict) -> str:
    kind = node.get("type")
    children = node.get("content") or []
    inner = "".join(node_html(c) for c in children)
    if kind == "doc":
        return inner
    if kind == "paragraph":
        body = "".join(_inline_html(c) for c in children)
        return f"<p{_align(node)}>{body or '&nbsp;'}</p>"
    if kind == "heading":
        level = min(max(int((node.get("attrs") or {}).get("level", 1)), 1), 3)
        return f"<h{level}{_align(node)}>{''.join(_inline_html(c) for c in children)}</h{level}>"
    if kind == "bulletList":
        return f"<ul>{inner}</ul>"
    if kind == "orderedList":
        start = int((node.get("attrs") or {}).get("start", 1) or 1)
        return f'<ol start="{start}">{inner}</ol>'
    if kind == "listItem":
        return f"<li>{inner}</li>"
    if kind == "blockquote":
        return f"<blockquote>{inner}</blockquote>"
    if kind == "horizontalRule":
        return "<hr>"
    if kind == "table":
        return f"<table>{inner}</table>"
    if kind == "tableRow":
        return f"<tr>{inner}</tr>"
    if kind in ("tableCell", "tableHeader"):
        attrs = node.get("attrs") or {}
        span = ""
        for a in ("colspan", "rowspan"):
            if int(attrs.get(a) or 1) > 1:
                span += f' {a}="{int(attrs[a])}"'
        tag = "th" if kind == "tableHeader" else "td"
        return f"<{tag}{span}>{inner}</{tag}>"
    if kind in ("text", "hardBreak"):
        return _inline_html(node)
    return inner


def _css_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def page_css(setup: dict, page_label: str) -> str:
    m = setup["margins"]
    font = setup["font_family"]
    boxes = []
    if setup.get("header"):
        boxes.append(
            f"@top-center{{content:{_css_string(setup['header'])};font-family:'{font}';font-size:9pt;color:#444}}"
        )
    if setup.get("footer"):
        boxes.append(
            f"@bottom-left{{content:{_css_string(setup['footer'])};font-family:'{font}';font-size:9pt;color:#444}}"
        )
    if setup.get("page_numbers"):
        label = page_label.replace("{page}", '" counter(page) "').replace("{pages}", '" counter(pages) "')
        boxes.append(f"@bottom-right{{content:\"{label}\";font-family:'{font}';font-size:9pt;color:#444}}")
    size = "A4" if setup["paper"] == "A4" else "legal"
    return f"@page{{size:{size};margin:{m['top']}mm {m['right']}mm {m['bottom']}mm {m['left']}mm;{''.join(boxes)}}}"


def body_css(setup: dict) -> str:
    return (
        f"html{{font-family:'{setup['font_family']}',sans-serif;font-size:{setup['font_size']}pt;"
        f"line-height:{setup['line_spacing']}}}"
        "p{margin:0 0 .6em}h1{font-size:1.4em}h2{font-size:1.2em}h3{font-size:1.05em}"
        "h1,h2,h3{margin:.8em 0 .4em}table{border-collapse:collapse;width:100%;margin:.5em 0}"
        "td,th{border:1px solid #555;padding:4px 6px;vertical-align:top}th{background:#f2f2f2}"
        "blockquote{margin:.5em 0 .5em 1.5em;padding-left:.8em;border-left:3px solid #999}"
        ".letterhead{text-align:center;border-bottom:2px solid #333;padding-bottom:6px;margin-bottom:14px}"
        ".letterhead .lh-heading{font-size:1.4em;font-weight:700;margin:0}.letterhead p{margin:0;font-size:.9em}"
    )


def letterhead_html(letterhead) -> str:
    if letterhead is None or not letterhead.heading:
        return ""
    lines = [f'<p class="lh-heading">{escape(letterhead.heading)}</p>']
    for value in (letterhead.subheading, letterhead.address, letterhead.contact):
        if value:
            lines.append(f"<p>{escape(value)}</p>")
    return f'<div class="letterhead">{"".join(lines)}</div>'


def to_pdf(
    doc: dict, setup: dict, *, title: str, letterhead=None, page_label: str = "{page} / {pages}"
) -> bytes:
    from apps.core.adapters import pdf

    body = (letterhead_html(letterhead) if setup.get("letterhead") else "") + node_html(doc)
    return pdf.html_to_pdf(
        body, title=escape(title), extra_css=body_css(setup), page_css=page_css(setup, page_label)
    )


# --- Word (.docx) -------------------------------------------------------------------------------
def to_docx(doc: dict, setup: dict, *, title: str, language: str, letterhead=None) -> bytes:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt

    font = setup["font_family"]
    lang = {"mr": "mr-IN", "hi": "hi-IN"}.get(language, "en-IN")
    align_map = {
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "center": WD_ALIGN_PARAGRAPH.CENTER,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
        "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
    }

    def set_fonts(rpr_owner, size: float | None = None):
        """Same font for Latin and Devanagari (Word treats Devanagari as complex script)."""
        rpr = rpr_owner.get_or_add_rPr()
        fonts = rpr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            rpr.insert(0, fonts)
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            fonts.set(qn(attr), font)
        if size:
            for tag in ("w:sz", "w:szCs"):
                el = rpr.find(qn(tag))
                if el is None:
                    el = OxmlElement(tag)
                    rpr.append(el)
                el.set(qn("w:val"), str(int(round(size * 2))))
        lang_el = rpr.find(qn("w:lang"))
        if lang_el is None:
            lang_el = OxmlElement("w:lang")
            rpr.append(lang_el)
        lang_el.set(qn("w:val"), "en-IN")
        lang_el.set(qn("w:bidi"), lang)

    document = docx.Document()
    document.core_properties.title = title
    section = document.sections[0]
    width, height = PAPER_MM[setup["paper"]]
    section.page_width, section.page_height = Mm(width), Mm(height)
    m = setup["margins"]
    section.top_margin, section.right_margin = Mm(m["top"]), Mm(m["right"])
    section.bottom_margin, section.left_margin = Mm(m["bottom"]), Mm(m["left"])

    normal = document.styles["Normal"]
    normal.font.name = font
    normal.font.size = Pt(setup["font_size"])
    set_fonts(normal.element, setup["font_size"])
    normal.paragraph_format.line_spacing = float(setup["line_spacing"])
    normal.paragraph_format.space_after = Pt(6)
    for name in (
        "Heading 1",
        "Heading 2",
        "Heading 3",
        "List Bullet",
        "List Number",
        "List Bullet 2",
        "List Number 2",
    ):
        try:
            style = document.styles[name]
        except KeyError:
            continue
        style.font.name = font
        set_fonts(style.element)

    def add_runs(paragraph, nodes):
        for node in nodes or []:
            if node.get("type") == "hardBreak":
                paragraph.add_run().add_break()
                continue
            if node.get("type") != "text":
                add_runs(paragraph, node.get("content"))
                continue
            run = paragraph.add_run(node.get("text", ""))
            marks = {mk.get("type") for mk in node.get("marks") or []}
            run.bold = "bold" in marks or None
            run.italic = "italic" in marks or None
            run.underline = "underline" in marks or None
            if "strike" in marks:
                run.font.strike = True
            run.font.name = font
            set_fonts(run._element)

    def align(paragraph, node):
        value = (node.get("attrs") or {}).get("textAlign")
        if value in align_map:
            paragraph.alignment = align_map[value]

    def add_block(node, container, list_style=None, depth=0):
        kind = node.get("type")
        children = node.get("content") or []
        if kind == "paragraph":
            p = container.add_paragraph(style=list_style) if list_style else container.add_paragraph()
            align(p, node)
            add_runs(p, children)
        elif kind == "heading":
            level = min(max(int((node.get("attrs") or {}).get("level", 1)), 1), 3)
            p = container.add_paragraph(style=f"Heading {level}")
            align(p, node)
            add_runs(p, children)
        elif kind in ("bulletList", "orderedList"):
            base = "List Bullet" if kind == "bulletList" else "List Number"
            style = base if depth == 0 else f"{base} 2"
            for item in children:
                for i, child in enumerate(item.get("content") or []):
                    add_block(child, container, list_style=style if i == 0 else None, depth=depth + 1)
        elif kind == "blockquote":
            for child in children:
                p = container.add_paragraph()
                p.paragraph_format.left_indent = Mm(12)
                add_runs(p, child.get("content"))
        elif kind == "horizontalRule":
            container.add_paragraph("―" * 20).alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif kind == "table":
            rows = [r for r in children if r.get("type") == "tableRow"]
            cols = max((len(r.get("content") or []) for r in rows), default=0)
            if not rows or not cols:
                return
            table = container.add_table(rows=len(rows), cols=cols)
            table.style = "Table Grid"
            for r, row in enumerate(rows):
                for c, cell_node in enumerate(row.get("content") or []):
                    cell = table.cell(r, c)
                    cell.paragraphs[0].text = ""
                    first = True
                    for child in cell_node.get("content") or []:
                        p = cell.paragraphs[0] if first else cell.add_paragraph()
                        first = False
                        add_runs(p, child.get("content"))
                        if cell_node.get("type") == "tableHeader":
                            for run in p.runs:
                                run.bold = True
        else:
            for child in children:
                add_block(child, container, list_style, depth)

    if setup.get("letterhead") and letterhead is not None and letterhead.heading:
        p = document.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(letterhead.heading)
        run.bold = True
        run.font.size = Pt(float(setup["font_size"]) * 1.4)
        set_fonts(run._element)
        for value in (letterhead.subheading, letterhead.address, letterhead.contact):
            if value:
                line = document.add_paragraph()
                line.alignment = WD_ALIGN_PARAGRAPH.CENTER
                add_runs(line, [{"type": "text", "text": value}])
        document.add_paragraph("―" * 30).alignment = WD_ALIGN_PARAGRAPH.CENTER

    for node in doc.get("content") or []:
        add_block(node, document)

    if setup.get("header"):
        hp = section.header.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_runs(hp, [{"type": "text", "text": setup["header"]}])
    if setup.get("footer") or setup.get("page_numbers"):
        fp = section.footer.paragraphs[0]
        if setup.get("footer"):
            add_runs(
                fp,
                [{"type": "text", "text": setup["footer"] + ("    " if setup.get("page_numbers") else "")}],
            )
        if setup.get("page_numbers"):
            run = fp.add_run()
            for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
                if kind:
                    el = OxmlElement("w:fldChar")
                    el.set(qn("w:fldCharType"), kind)
                else:
                    el = OxmlElement("w:instrText")
                    el.set(qn("xml:space"), "preserve")
                    el.text = text
                run._element.append(el)
            fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def as_number(value) -> float:
    return float(value) if isinstance(value, (int, float, Decimal)) else float(str(value))
