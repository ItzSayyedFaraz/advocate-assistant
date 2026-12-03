"""Parse an India Code act PDF (text) into sections.

India Code PDFs start with an "Arrangement of sections" (number + heading), then the body
where each section starts "N. Heading.—text". We use the arrangement as the list of expected
sections and accept a body line as the start of section N only when it also begins with N's
heading. Page footnotes ("1. Subs. by Act 22 of 2018, ...") therefore cannot start a section;
they are removed from the section text. Nothing is ever guessed: a section that cannot be
found is reported as missing instead of being invented.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

TOC_LINE = re.compile(r"^(\d{1,3}[A-Z]{0,3})\s*\.\s+(.{2,})$")
BODY_START = re.compile(r"(BE it enacted|IT is hereby enacted|WE, THE PEOPLE|Be it enacted)", re.IGNORECASE)
AS_ON = re.compile(r"\[\s*As\s+on\s+(?:the\s+)?([^\]]{4,60})\]", re.IGNORECASE)
ACT_NO = re.compile(r"ACT\s+NO\.\s*([0-9]+)\s+OF\s+([0-9]{4})", re.IGNORECASE)
CHAPTER = re.compile(r"^(CHAPTER|PART)\s+[IVXLC0-9A-Z]+\b", re.IGNORECASE)
FOOTNOTE = re.compile(
    r"^\d{1,2}\s*\.\s+((Subs\.|Ins\.|Omitted|Added|Renumbered|Rep\.)\s+(by|vide|w\.e\.f)|"
    r"The words|Certain words|Vide|"
    r"\d{1,2}(st|nd|rd|th)\s|w\.e\.f\.)",
    re.IGNORECASE,
)
PAGE_NUMBER = re.compile(r"^\s*\d{1,4}\s*$")
APPENDIX = re.compile(r"^(STATEMENT OF OBJECTS AND REASONS|THE SCHEDULE OF REPEALED)", re.IGNORECASE)


@dataclass
class ParsedSection:
    number: str
    heading: str
    chapter: str
    text: str


@dataclass
class ParsedAct:
    text_as_on: str = ""
    act_number: str = ""
    sections: list[ParsedSection] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _lines(pages: list[str]) -> list[str]:
    """All lines. Footnotes sit at the bottom of a page, so everything from the first footnote
    line to the end of that page is dropped. Appendices printed after the act are cut off."""
    out: list[str] = []
    for page in pages:
        lines = [" ".join(raw.split()) for raw in page.replace("\r", "").split("\n")]
        lines = [line for line in lines if line and not PAGE_NUMBER.match(line)]
        cut = next((i for i, line in enumerate(lines) if i > 0 and FOOTNOTE.match(line)), len(lines))
        out.extend(lines[:cut])
    end = next((i for i, line in enumerate(out) if APPENDIX.match(line)), len(out))
    return out[:end]


def _toc(lines: list[str]) -> list[tuple[str, str]]:
    """Arrangement of sections: (number, heading). Continuation lines are joined."""
    entries: list[tuple[str, str]] = []
    seen: set[str] = set()
    for line in lines:
        m = TOC_LINE.match(line)
        if m and m.group(1) not in seen:
            entries.append((m.group(1), m.group(2).strip()))
            seen.add(m.group(1))
        elif entries and not entries[-1][1].endswith(".") and not CHAPTER.match(line) and line[:1].islower():
            num, head = entries[-1]
            entries[-1] = (num, f"{head} {line}")
    return entries


def parse_act(pages: list[str]) -> ParsedAct:
    lines = _lines(pages)
    head_text = "\n".join(lines[:40])
    result = ParsedAct()
    if m := AS_ON.search(head_text):
        result.text_as_on = " ".join(m.group(1).split())
    if m := ACT_NO.search("\n".join(lines[:400])):
        result.act_number = f"{m.group(1)} of {m.group(2)}"

    body_at = next((i for i, line in enumerate(lines) if BODY_START.search(line)), None)
    if body_at is None:
        return result
    toc = _toc(lines[:body_at])
    body = lines[body_at:]
    if not toc:
        return result

    starts: list[tuple[int, int]] = []  # (toc index, body line index)
    t = 0
    for i, line in enumerate(body):
        if t >= len(toc):
            break
        # allow skipping up to 3 expected sections (e.g. headings printed differently)
        for k in range(t, min(t + 4, len(toc))):
            num, heading = toc[k]
            m = re.match(rf"^\[?\s*{re.escape(num)}\s*\.\s*(.*)$", line)
            if not m:
                continue
            rest = _norm(m.group(1) + " ".join(body[i + 1 : i + 3]))
            want = _norm(heading)[:18]
            if want and rest.startswith(want):
                starts.append((k, i))
                t = k + 1
                break

    found = {k for k, _ in starts}
    result.missing = [toc[k][0] for k in range(len(toc)) if k not in found]
    chapter = ""
    chapters_at: dict[int, str] = {}
    for i, line in enumerate(body):
        if CHAPTER.match(line):
            nxt = body[i + 1] if i + 1 < len(body) else ""
            chapters_at[i] = f"{line} — {nxt}" if nxt.isupper() else line
    bounds = [*starts, (None, len(body))]
    for (k, a), (_, b) in zip(bounds, bounds[1:], strict=False):
        for ci in sorted(x for x in chapters_at if x <= a):
            chapter = chapters_at[ci]
        num, heading = toc[k]
        chunk = [line for line in body[a:b] if not FOOTNOTE.match(line)]
        # drop chapter titles that sit between this section and the next one
        while chunk and (CHAPTER.match(chunk[-1]) or (chunk[-1].isupper() and len(chunk) > 1)):
            chunk.pop()
        text = " ".join(chunk)
        text = re.sub(rf"^\[?\s*{re.escape(num)}\s*\.\s*", "", text, count=1)
        result.sections.append(ParsedSection(num, heading.rstrip(". "), chapter, text.strip()))
    return result
