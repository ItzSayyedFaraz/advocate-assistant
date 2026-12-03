"""Free public sources and their adapters.

* Supreme Court / High Court judgments: the open datasets on the AWS Open Data registry
  (CC-BY-4.0, by Dattam Labs / vanga). We read the tar archives as a stream and stop after
  `limit` judgments, as the dataset maintainers ask (prefer tar archives over single files).
* Bare acts: India Code PDFs (Legislative Department, Government of India).

Network access goes through `http_open` so tests can replace it with synthetic data.
"""

from __future__ import annotations

import html
import json
import re
import tarfile
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime

SOURCES = {
    "sc-open-data": {
        "name": "Indian Supreme Court Judgments (open dataset)",
        "url": "https://registry.opendata.aws/indian-supreme-court-judgments/",
        "licence": "CC-BY-4.0",
        "attribution": "Supreme Court judgments from the Indian Supreme Court Judgments open dataset "
        "(CC-BY-4.0), originally from scr.sci.gov.in.",
    },
    "hc-open-data": {
        "name": "Indian High Court Judgments (open dataset)",
        "url": "https://registry.opendata.aws/indian-high-court-judgments/",
        "licence": "CC-BY-4.0",
        "attribution": "High Court judgments from the Indian High Court Judgments open dataset "
        "(CC-BY-4.0), originally from judgments.ecourts.gov.in.",
    },
    "india-code": {
        "name": "India Code (Legislative Department, Government of India)",
        "url": "https://www.indiacode.nic.in/",
        "licence": "Government of India - bare act text",
        "attribution": "Bare act text from India Code (indiacode.nic.in). "
        "Check the official text before filing.",
    },
    "admin-upload": {
        "name": "Added by an administrator",
        "url": "https://example.invalid/admin-upload",
        "licence": "as stated on each item",
        "attribution": "Added by a platform administrator; "
        "the original source and licence are shown on the item.",
    },
    "manual": {
        "name": "Entered by an administrator",
        "url": "https://example.invalid/manual",
        "licence": "-",
        "attribution": "Entered by an administrator.",
    },
}

SC_BUCKET = "https://indian-supreme-court-judgments.s3.ap-south-1.amazonaws.com"
HC_BUCKET = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com"
USER_AGENT = "AdvocateAssistant-Library/1.0 (research sample import)"


def http_open(url: str, timeout: int = 120):
    """Open a URL for streaming. Replaced in tests."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310 - fixed https hosts
    return urllib.request.urlopen(req, timeout=timeout)  # noqa: S310 - fixed https hosts only


def get_json(url: str) -> dict:
    with http_open(url) as fh:
        return json.loads(fh.read().decode("utf-8"))


@dataclass
class JudgmentRecord:
    source_code: str
    source_key: str
    source_url: str
    court_level: str
    court_name: str
    bench: str = ""
    case_name: str = ""
    case_number: str = ""
    cnr: str = ""
    neutral_citation: str = ""
    reported_citation: str = ""
    judges: list[str] = field(default_factory=list)
    decision_date: date | None = None
    disposal: str = ""
    language: str = "en"
    court_code: str = ""
    pdf: bytes = b""


# ---------------------------------------------------------------- metadata (raw_html from eCourts)

TAGS = re.compile(r"<[^>]+>")


def _clean(s: str) -> str:
    return " ".join(html.unescape(TAGS.sub(" ", s)).split()).strip(" |")


def _field(raw: str, label: str) -> str:
    m = re.search(rf"{label}\s*:\s*</span>\s*<font[^>]*>(.*?)</font>", raw, re.S | re.I)
    return _clean(m.group(1)) if m else ""


def _date(value: str) -> date | None:
    try:
        return datetime.strptime(value.strip(), "%d-%m-%Y").date()
    except ValueError:
        return None


def _judges(text: str) -> list[str]:
    text = re.sub(r"HON'?BLE\s+(SHRI|SMT\.?|MRS\.?|MS\.?|DR\.?)?\s*", "", text, flags=re.I)
    text = text.replace("*", "")
    parts = re.split(r",|\band\b", text)
    return [" ".join(p.split()).strip(" .") for p in parts if p.strip(" .")][:10]


def parse_sc_metadata(meta: dict) -> dict:
    raw = meta.get("raw_html", "")
    out: dict = {"neutral_citation": "", "reported_citation": "", "case_name": "", "judges": []}
    if m := re.search(r"<strong>(.*?)</strong>\s*-\s*<span class='escrText'>", raw, re.S):
        out["case_name"] = _clean(m.group(1))
    elif m := re.search(r'aria-label="(.*?) pdf"', raw):
        out["case_name"] = _clean(m.group(1))
    if m := re.search(r"<span class='escrText'>(.*?)</span>", raw, re.S):
        out["reported_citation"] = _clean(m.group(1))
    if m := re.search(r"<span class='ncDisplay'>(.*?)</span>", raw, re.S):
        out["neutral_citation"] = _clean(m.group(1))
    if m := re.search(r"Coram\s*:\s*(.*?)</strong>", raw, re.S):
        out["judges"] = _judges(_clean(TAGS.sub("", re.sub(r"<sup.*?</sup>", "", m.group(1), flags=re.S))))
    out["decision_date"] = _date(_field(raw, "Decision Date"))
    out["case_number"] = _field(raw, "Case No")
    out["disposal"] = _field(raw, "Disposal Nature")
    return out


def parse_hc_metadata(meta: dict) -> dict:
    raw = meta.get("raw_html", "")
    out: dict = {"case_name": "", "case_number": "", "judges": []}
    if m := re.search(r"<font size='3'>(.*?)</button>", raw, re.S):
        title = _clean(m.group(1))
        number, sep, name = title.partition(" of ")
        if sep and re.search(r"\d", number):
            out["case_number"], out["case_name"] = number.strip(), name.strip()
        else:
            out["case_name"] = title
    if m := re.search(r"Judge\s*:\s*(.*?)</strong>", raw, re.S):
        out["judges"] = _judges(_clean(m.group(1)))
    out["cnr"] = _field(raw, "CNR")
    out["decision_date"] = _date(_field(raw, "Decision Date"))
    out["disposal"] = _field(raw, "Disposal Nature")
    out["court_name"] = meta.get("court_name", "")
    return out


# ---------------------------------------------------------------- tar streaming


def _stream_tar(url: str) -> Iterator[tuple[str, bytes]]:
    mode = "r|gz" if url.endswith(".gz") else "r|"
    with http_open(url) as fh, tarfile.open(fileobj=fh, mode=mode) as tar:
        for member in tar:
            if not member.isfile():
                continue
            extracted = tar.extractfile(member)
            if extracted is None:
                continue
            yield member.name.rsplit("/", 1)[-1], extracted.read()


def _parts(index_url: str, default: str) -> list[str]:
    try:
        index = get_json(index_url)
        return [p["name"] for p in index.get("parts", [])] or [default]
    except Exception:  # noqa: BLE001 - older years have no index file
        return [default]


@dataclass
class PartDone:
    """Yielded after a whole archive part was read, so a sync can skip it next time."""

    name: str


def _load_metadata(base: str, default: str) -> dict[str, dict]:
    metadata: dict[str, dict] = {}
    for part in _parts(f"{base}/metadata.index.json", default):
        for name, data in _stream_tar(f"{base}/{part}"):
            if name.endswith(".json"):
                metadata[name[:-5]] = json.loads(data)
    return metadata


def supreme_court(year: int, limit: int, skip_parts: frozenset[str] = frozenset()) -> Iterator:
    """Yields JudgmentRecord (and PartDone markers) for one year, at most `limit` judgments."""
    metadata = _load_metadata(f"{SC_BUCKET}/metadata/tar/year={year}", "metadata.tar")
    data_base = f"{SC_BUCKET}/data/tar/year={year}/english"
    count = 0
    for part in _parts(f"{data_base}/english.index.json", "english.tar"):
        if part in skip_parts:
            continue
        for name, pdf in _stream_tar(f"{data_base}/{part}"):
            if not name.endswith(".pdf"):
                continue
            stem = name[:-4].removesuffix("_EN")
            meta = metadata.get(stem)
            if not meta:
                continue  # never store a judgment without its court metadata
            yield JudgmentRecord(
                source_code="sc-open-data",
                source_key=f"{year}/{stem}",
                source_url=f"{SC_BUCKET}/data/pdf/year={year}/english/{name}",
                court_level="supreme",
                court_name="Supreme Court of India",
                pdf=pdf,
                **parse_sc_metadata(meta),
            )
            count += 1
            if count >= limit:
                return
        yield PartDone(part)


def parse_hc_mobile(meta: dict) -> dict:
    """Structured metadata (the dataset's "mobile" source, no raw_html)."""
    title = " ".join((meta.get("title") or "").split())
    number, sep, _ = title.partition(" of ")
    pet, res = (meta.get("petitioner") or "").strip(), (meta.get("respondent") or "").strip()
    disposal = (meta.get("disposal_nature") or "").strip()
    if meta.get("is_final") is False:
        disposal = f"{disposal} (interim order)".strip()
    try:
        decided = date.fromisoformat(meta.get("decision_date") or "")
    except ValueError:
        decided = None
    return {
        "case_name": f"{pet} Vs {res}" if pet and res else (title.partition(" of ")[2] or title),
        "case_number": number.strip() if sep and re.search(r"\d", number) else "",
        "judges": _judges(meta.get("judge") or ""),
        "cnr": (meta.get("cnr") or "").strip(),
        "decision_date": decided,
        "disposal": disposal,
        "court_name": meta.get("court") or "",
    }


def high_court(
    year: int, court: str, bench: str, limit: int, skip_parts: frozenset[str] = frozenset()
) -> Iterator:
    """`court` like "27_1" (Bombay), `bench` like "hcaurdb" - see HIGH_COURTS / list_benches()."""
    metadata = _load_metadata(
        f"{HC_BUCKET}/metadata/tar/year={year}/court={court}/bench={bench}", "metadata.tar.gz"
    )
    data_base = f"{HC_BUCKET}/data/tar/year={year}/court={court}/bench={bench}"
    count = 0
    for part in _parts(f"{data_base}/data.index.json", "data.tar"):
        if part in skip_parts:
            continue
        for name, pdf in _stream_tar(f"{data_base}/{part}"):
            if not name.endswith(".pdf"):
                continue
            stem = name[:-4]
            meta = metadata.get(stem)
            if not meta:
                continue
            parsed = parse_hc_metadata(meta) if meta.get("raw_html") else parse_hc_mobile(meta)
            court_name = parsed.pop("court_name") or HIGH_COURTS.get(court, "High Court")
            yield JudgmentRecord(
                source_code="hc-open-data",
                source_key=f"{year}/{court}/{bench}/{stem}",
                source_url=f"{HC_BUCKET}/data/pdf/year={year}/court={court}/bench={bench}/{name}",
                court_level="high",
                court_name=court_name,
                bench=bench,
                court_code=court.replace("_", "~"),
                pdf=pdf,
                **parsed,
            )
            count += 1
            if count >= limit:
                return
        yield PartDone(part)


# The 25 High Courts in the open dataset (codes from its README / court-codes.json).
HIGH_COURTS = {
    "9_13": "Allahabad High Court",
    "27_1": "Bombay High Court",
    "19_16": "Calcutta High Court",
    "18_6": "Gauhati High Court",
    "36_29": "High Court for State of Telangana",
    "28_2": "High Court of Andhra Pradesh",
    "22_18": "High Court of Chhattisgarh",
    "7_26": "High Court of Delhi",
    "24_17": "High Court of Gujarat",
    "2_5": "High Court of Himachal Pradesh",
    "1_12": "High Court of Jammu and Kashmir",
    "20_7": "High Court of Jharkhand",
    "29_3": "High Court of Karnataka",
    "32_4": "High Court of Kerala",
    "23_23": "High Court of Madhya Pradesh",
    "14_25": "High Court of Manipur",
    "17_21": "High Court of Meghalaya",
    "21_11": "High Court of Orissa",
    "3_22": "High Court of Punjab and Haryana",
    "8_9": "High Court of Rajasthan",
    "11_24": "High Court of Sikkim",
    "16_20": "High Court of Tripura",
    "5_15": "High Court of Uttarakhand",
    "33_10": "Madras High Court",
    "10_8": "Patna High Court",
}


def list_benches(year: int, court: str) -> list[str]:
    """Bench codes that exist in the dataset for this court and year (read from the bucket)."""
    url = f"{HC_BUCKET}/?list-type=2&delimiter=/&prefix=data/tar/year={year}/court={court}/"
    with http_open(url, timeout=60) as fh:
        xml = fh.read().decode("utf-8", "replace")
    return sorted(set(re.findall(r"bench=([A-Za-z0-9_\-]+)/</Prefix>", xml)))


# ---------------------------------------------------------------- bare acts (India Code)

# Only acts whose India Code page we have confirmed are listed with a URL. Others are imported
# from a PDF file downloaded by hand from India Code (`--pdf` + `--url`), so nothing is guessed.
ACTS = {
    "bns": {
        "short_title": "The Bharatiya Nyaya Sanhita, 2023",
        "year": 2023,
        "url": "https://www.indiacode.nic.in/bitstream/123456789/20062/1/a202345.pdf",
        "page": "https://www.indiacode.nic.in/handle/123456789/20062",
    },
    "bnss": {"short_title": "The Bharatiya Nagarik Suraksha Sanhita, 2023", "year": 2023},
    "bsa": {
        "short_title": "The Bharatiya Sakshya Adhiniyam, 2023",
        "year": 2023,
        "page": "https://www.indiacode.nic.in/handle/123456789/20063",
    },
    "ipc": {
        "short_title": "The Indian Penal Code, 1860",
        "year": 1860,
        "status": "repealed",
        "status_note": "Repealed by the Bharatiya Nyaya Sanhita, 2023 (section 358).",
    },
    "crpc": {
        "short_title": "The Code of Criminal Procedure, 1973",
        "year": 1973,
        "status": "repealed",
        "status_note": "Repealed by the Bharatiya Nagarik Suraksha Sanhita, 2023.",
    },
    "iea": {
        "short_title": "The Indian Evidence Act, 1872",
        "year": 1872,
        "status": "repealed",
        "status_note": "Repealed by the Bharatiya Sakshya Adhiniyam, 2023.",
    },
    "cpc": {
        "short_title": "The Code of Civil Procedure, 1908",
        "year": 1908,
        "page": "https://www.indiacode.nic.in/handle/123456789/2191",
    },
    "constitution": {"short_title": "The Constitution of India", "year": 1950},
    "hma": {
        "short_title": "The Hindu Marriage Act, 1955",
        "year": 1955,
        "page": "https://www.indiacode.nic.in/handle/123456789/1560",
    },
    "sra": {"short_title": "The Specific Relief Act, 1963", "year": 1963},
    "limitation": {"short_title": "The Limitation Act, 1963", "year": 1963},
    "ni": {"short_title": "The Negotiable Instruments Act, 1881", "year": 1881},
}


def download(url: str) -> bytes:
    with http_open(url, timeout=180) as fh:
        return fh.read()
