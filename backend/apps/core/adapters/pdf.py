"""PDF adapter: HTML → PDF with headless Chromium (Playwright).

Chromium shapes Devanagari correctly (conjuncts such as श्री, क्ष, ज्ञ, द्ध), which most
pure-Python PDF libraries do not. Fonts are embedded from backend/assets/fonts (OFL),
so output never depends on fonts installed on the machine.
"""

import base64
from functools import lru_cache
from pathlib import Path

from django.conf import settings

FONT_DIR = Path(settings.BASE_DIR) / "assets" / "fonts"


FAMILIES = {"Noto Sans Devanagari": "noto-sans-devanagari", "Mukta": "mukta"}
SUBSETS = (
    ("devanagari", "U+0900-097F, U+1CD0-1CF9, U+200C-200D, U+20A8, U+20B9, U+25CC, U+A830-A839, U+A8E0-A8FF"),
    (
        "latin",
        "U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215",
    ),
)


@lru_cache(maxsize=1)
def font_css() -> str:
    rules = []
    for family, stem in FAMILIES.items():
        for weight in (400, 700):
            for subset, ranges in SUBSETS:
                data = (FONT_DIR / f"{stem}-{subset}-{weight}-normal.woff2").read_bytes()
                rules.append(
                    f"@font-face{{font-family:'{family}';font-style:normal;"
                    f"font-weight:{weight};src:url(data:font/woff2;base64,{base64.b64encode(data).decode()}) "
                    f"format('woff2');unicode-range:{ranges};}}"
                )
    return "\n".join(rules)


def html_to_pdf(
    body_html: str, *, title: str = "", extra_css: str = "", paper: str = "A4", page_css: str = ""
) -> bytes:
    """Render HTML to PDF. ``page_css`` (an ``@page`` rule) takes over paper size and margins,
    and may use margin boxes for headers, footers and page numbers."""
    from playwright.sync_api import sync_playwright

    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>
<style>{font_css()}
html{{font-family:'Noto Sans Devanagari',sans-serif;font-size:11pt;color:#111}}
{page_css}
{extra_css}</style></head><body>{body_html}</body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.set_content(html, wait_until="load")
            page.evaluate("document.fonts.ready")
            if page_css:
                return page.pdf(print_background=True, prefer_css_page_size=True)
            return page.pdf(
                format=paper,
                print_background=True,
                margin={"top": "18mm", "bottom": "18mm", "left": "16mm", "right": "16mm"},
            )
        finally:
            browser.close()
