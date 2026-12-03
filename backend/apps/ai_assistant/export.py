"""Export a research session as PDF or Word, with the same labels and exact source text as on
screen (uses the drafting renderer, so Marathi/Devanagari renders with the bundled fonts)."""

from __future__ import annotations

from apps.core.formatting import format_date
from apps.drafting import render

LABELS = {
    "en": {
        "disclaimer": "AI output must be checked by the advocate before use. Sources are quoted from the library as stored.",
        "facts": "Facts given", "question": "Question", "court": "Court", "state": "State",
        "incident": "Date of incident", "case": "Case",
        "parts": {"facts": "Facts understood", "missing": "Missing facts to confirm", "issues": "Legal issues",
                  "sections": "Possibly applicable sections", "judgments": "Relevant judgments and documents",
                  "counter": "Counter-arguments", "next": "Next research steps"},
        "labels": {"verified_source": "Verified source", "ai_summary": "AI summary",
                   "no_source_found": "No source found", "source_missing": "Source no longer in the library"},
        "other": "Other sources found in the library", "no_source": "No source was found in the library for this question.",
        "ai_off": "No AI model is switched on: library sources only.",
        "ai_failed": "The AI model could not answer: library sources only.",
        "ai_unreadable": "The AI model's answer could not be read: library sources only.",
        "act_missing": "{act} section {number} is not in the library yet, so it cannot be quoted.",
        "old_code_period": "The date of incident ({date}) is before 1 July 2024. Offences committed before the repeal continue under the Indian Penal Code (repeal and savings clause below).",
        "removed": "{n} statement(s) were removed because they referred to a source that is not in the library.",
        "changed": "This source text changed after the answer was given.",
        "para": "para", "section": "section", "source": "Source", "licence": "Licence",
        "part": "part", "version": "version",
    },
    "mr": {
        "disclaimer": "AI चे उत्तर वापरण्यापूर्वी वकिलांनी तपासणे आवश्यक आहे. स्रोत ग्रंथालयात साठवल्याप्रमाणे उद्धृत केले आहेत.",
        "facts": "दिलेली तथ्ये", "question": "प्रश्न", "court": "न्यायालय", "state": "राज्य",
        "incident": "घटनेची तारीख", "case": "प्रकरण",
        "parts": {"facts": "समजलेली तथ्ये", "missing": "खात्री करायची राहिलेली तथ्ये", "issues": "कायदेशीर मुद्दे",
                  "sections": "लागू होऊ शकणारी कलमे", "judgments": "संबंधित निकाल व दस्तऐवज",
                  "counter": "विरोधी युक्तिवाद", "next": "पुढील संशोधनाच्या पायऱ्या"},
        "labels": {"verified_source": "पडताळलेला स्रोत", "ai_summary": "AI सारांश",
                   "no_source_found": "स्रोत सापडला नाही", "source_missing": "स्रोत आता ग्रंथालयात नाही"},
        "other": "ग्रंथालयात सापडलेले इतर स्रोत", "no_source": "या प्रश्नासाठी ग्रंथालयात कोणताही स्रोत सापडला नाही.",
        "ai_off": "कोणतेही AI मॉडेल सुरू नाही: फक्त ग्रंथालयातील स्रोत.",
        "ai_failed": "AI मॉडेल उत्तर देऊ शकले नाही: फक्त ग्रंथालयातील स्रोत.",
        "ai_unreadable": "AI मॉडेलचे उत्तर वाचता आले नाही: फक्त ग्रंथालयातील स्रोत.",
        "act_missing": "{act} कलम {number} अजून ग्रंथालयात नाही, त्यामुळे उद्धृत करता येत नाही.",
        "old_code_period": "घटनेची तारीख ({date}) 1 जुलै 2024 पूर्वीची आहे. निरसनापूर्वी केलेले गुन्हे भारतीय दंड संहितेखाली चालू राहतात (खालील निरसन व व्यावृत्ती कलम).",
        "removed": "ग्रंथालयात नसलेल्या स्रोताचा उल्लेख केल्यामुळे {n} विधान(ने) काढून टाकली.",
        "changed": "उत्तर दिल्यानंतर या स्रोताचा मजकूर बदलला आहे.",
        "para": "परिच्छेद", "section": "कलम", "source": "स्रोत", "licence": "परवाना",
        "part": "भाग", "version": "आवृत्ती",
    },
}  # fmt: skip


def _p(text: str, bold: bool = False) -> dict:
    node = {"type": "text", "text": text}
    if bold:
        node["marks"] = [{"type": "bold"}]
    return {"type": "paragraph", "content": [node] if text else []}


def _h(text: str, level: int) -> dict:
    return {"type": "heading", "attrs": {"level": level}, "content": [{"type": "text", "text": text}]}


def _quote(text: str) -> dict:
    return {
        "type": "blockquote",
        "content": [_p(line) for line in text.split("\n") if line.strip()] or [_p("")],
    }


def _source_heading(src: dict, L: dict) -> str:
    if src["kind"] == "section":
        return f"{src['act']['short_title']}, {L['section']} {src['number']}" + (
            f" – {src['heading']}" if src["heading"] else ""
        )
    if src["kind"] == "judgment":
        j = src["judgment"]
        cite = j["neutral_citation"] or j["reported_citation"] or j["case_number"]
        date = format_date_iso(j["decision_date"])
        return f"{j['case_name']} ({cite}), {j['court_name']}{', ' + date if date else ''} – {L['para']} {src['paragraph']}"
    if src["kind"] == "document":
        return f"{src['document']['title']} – {L['para']} {src['paragraph']}"
    return f"{src['document']['title']} ({L['version']} {src['version']}, {L['part']} {src['part']})"


def format_date_iso(value: str | None) -> str:
    if not value:
        return ""
    import datetime as dt

    return format_date(dt.date.fromisoformat(value[:10]))


def _source_nodes(src: dict, L: dict) -> list[dict]:
    if src.get("missing") or src.get("hidden"):
        return [_p(L["labels"]["source_missing"])]
    nodes = [_p(_source_heading(src, L), bold=True), _quote(src["text"])]
    if src.get("attribution"):
        a = src["attribution"]
        nodes.append(_p(f"{L['source']}: {a['name']} · {L['licence']}: {a['licence']}"))
    if src.get("changed"):
        nodes.append(_p(L["changed"]))
    return nodes


def build_doc(data: dict, lang: str) -> dict:
    L = LABELS.get(lang, LABELS["en"])
    nodes = [_h(data["title"], 1), _p(L["disclaimer"], bold=True)]
    meta = [
        (L["case"], data["case"]["title"] if data.get("case") else ""),
        (L["court"], data.get("court", "")),
        (L["state"], data.get("state", "")),
        (L["incident"], format_date_iso(data.get("incident_date"))),
    ]
    nodes += [_p(f"{k}: {v}") for k, v in meta if v]
    nodes += [_h(L["facts"], 2), _quote(data["facts"])]
    for msg in data["messages"]:
        if msg["status"] != "done":
            continue
        if msg["question"]:
            nodes += [_h(f"{L['question']}: {msg['question']}", 2)]
        for n in msg["notes"]:
            text = L.get(n["code"], "")
            if text:
                nodes.append(_p(text.format(**{k: v for k, v in n.items() if isinstance(v, str)}), bold=True))
            if n.get("source"):
                nodes += _source_nodes(n["source"], L)
        if msg["removed_count"]:
            nodes.append(_p(L["removed"].format(n=msg["removed_count"])))
        for part, items in msg["parts"].items():
            if not items:
                continue
            nodes.append(_h(L["parts"][part], 3))
            for item in items:
                label = L["labels"].get(item["label"], item["label"])
                if item["text"]:
                    nodes.append(_p(f"[{label}] {item['text']}"))
                elif part in ("sections", "judgments"):
                    nodes.append(_p(f"[{label}]"))
                for src in item["sources"]:
                    nodes += _source_nodes(src, L)
        if msg["other_sources"]:
            nodes.append(_h(L["other"], 3))
            for src in msg["other_sources"]:
                nodes += _source_nodes(src, L)
    return {"type": "doc", "content": nodes}


def to_pdf(data: dict, lang: str) -> bytes:
    return render.to_pdf(build_doc(data, lang), render.DEFAULT_SETUP, title=data["title"])


def to_docx(data: dict, lang: str) -> bytes:
    return render.to_docx(build_doc(data, lang), render.DEFAULT_SETUP, title=data["title"], language=lang)
