"""Permission-aware hybrid retrieval for the AI assistant.

What may be read: the research library (bare-act sections, judgment paragraphs, uploaded official
documents) and - only when the user links a case they are allowed to see - that one case's own
document files. Nothing else from any chamber is ever searched.

How: for each kind of source, a keyword ranking (BM25-style, rare words weigh more) and a meaning
ranking (the embeddings adapter) are fused (reciprocal rank fusion) and then reranked on how much
of the question each passage covers. Passages that cover too little are dropped, so a question the
library cannot answer gets "no source found" instead of loosely related text.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field

from django.db import connection
from django.db.models import Count, Q

from apps.library import embeddings
from apps.library import search as lib_search
from apps.library.models import DocumentParagraph, JudgmentParagraph, Section, SectionMapping

WORD = re.compile(r"[\wऀ-ॿ]+", re.UNICODE)
STOP = set(
    """a an and are as at be been but by can could did do does for from had has have he her his i if in
    into is it its may me my no not of on or our she should so than that the their them then there these
    they this to was we were what when where which who whom why will with would you your about after also
    any before being both each few how more most other over same some such only own very just under upon
    while within without whether shall said one two three per etc us him hers court case cases section
    sections act law laws order orders learned counsel petitioner petitioners respondent respondents
    appellant appellants accused high supreme hon ble honble judgment judgments para paragraph state
    matter facts fact question questions please tell explain give need want know client advocate
    आहे आणि या व की ते हे त्या ला ने चा ची चे मध्ये साठी कोणते काय कसे होते आहेत केले मी आम्ही
    है और के की का में से को पर यह वह क्या कैसे था थी थे""".split()
)
# Common Marathi / Hindi legal words -> English words used in the library's text, so a question
# typed in Marathi or Hindi still finds English sections and judgments with the offline engine.
# (A plain-language glossary for search only; it never appears in an answer.)
GLOSSARY = {
    "खून": "murder",
    "हत्या": "murder",
    "मनुष्यवध": "culpable homicide",
    "चोरी": "theft",
    "फसवणूक": "cheating",
    "धोखाधड़ी": "cheating",
    "जामीन": "bail",
    "जमानत": "bail",
    "अटकपूर्व": "anticipatory bail",
    "अग्रिम": "anticipatory",
    "हुंडा": "dowry",
    "हुंड्या": "dowry",
    "दहेज": "dowry",
    "बलात्कार": "rape",
    "मानहानी": "defamation",
    "मानहानि": "defamation",
    "धनादेश": "cheque",
    "चेक": "cheque",
    "घटस्फोट": "divorce",
    "तलाक": "divorce",
    "पोटगी": "maintenance",
    "भरणपोषण": "maintenance",
    "भरण-पोषण": "maintenance",
    "क्रूरता": "cruelty",
    "छळ": "cruelty harassment",
    "दरोडा": "dacoity",
    "डकैती": "dacoity",
    "लूट": "robbery",
    "जबरी": "robbery",
    "धमकी": "intimidation",
    "विश्वासघात": "breach of trust",
    "अपहरण": "kidnapping",
    "कट": "conspiracy",
    "षड्यंत्र": "conspiracy",
    "दुखापत": "hurt",
    "चोट": "hurt",
    "अतिक्रमण": "trespass",
    "घुसखोरी": "trespass",
    "मालमत्ता": "property",
    "संपत्ति": "property",
    "जमीन": "land",
    "भाडेकरू": "tenant",
    "किरायेदार": "tenant",
    "करार": "contract agreement",
    "मुदत": "limitation",
    "परिसीमा": "limitation",
    "पुरावा": "evidence",
    "साक्ष्य": "evidence",
    "साक्षीदार": "witness",
    "गवाह": "witness",
    "अपील": "appeal",
    "विनयभंग": "modesty woman",
    "आत्महत्या": "suicide",
    "अपघात": "accident negligence",
    "निष्काळजीपणा": "negligence",
    "लापरवाही": "negligence",
    "भ्रष्टाचार": "corruption",
    "लाच": "bribe gratification",
    "रिश्वत": "bribe gratification",
}
# Words about the law in general or about asking ("under the new law", "which provision applies").
# Left out when matching bare-act sections only: judgments are matched on the full wording, because
# there these words also stop loosely related judgments from passing as an answer (measured with
# ai_eval on 04-12-2026: dropping them for judgments let "GST under the new law" find judgments).
FILLER = set(
    """new old provision provisions applicable applies apply relevant regarding related relating get gets
    getting got wants wanted legal kindly mentioned made offence offences punishable""".split()
)
# Everyday English words for offences -> the word the statute uses. The everyday word is replaced
# (not added), so a section that only uses the legal word still covers the question. Kept short and
# unambiguous ("stolen" stays: "stolen property" is its own offence; "killed" may be an accident).
EVERYDAY = {
    "steal": "theft", "steals": "theft", "stealing": "theft", "stole": "theft",
    "cheated": "cheating", "cheat": "cheating", "defrauded": "cheating", "duped": "cheating",
    "threatened": "intimidation", "threatening": "intimidation", "threat": "intimidation",
    "threats": "intimidation", "beat": "hurt", "beaten": "hurt", "beating": "hurt",
    "kidnapped": "kidnapping", "abducted": "abduction", "bribe": "gratification",
    "forged": "forgery", "robbed": "robbery",
}  # fmt: skip
# Words that name the law in general, not the subject asked about ("under the new criminal law",
# "Bharatiya Nyaya Sanhita"): no source has to contain them. Section numbers with an act name are
# still read by section_refs from the full text.
GENERAL_LAW = re.compile(
    r"\b(?:(?:the\s+)?(?:new|old|current|present|existing|latest)\s+(?:criminal\s+)?(?:laws?|codes?|acts?)"
    r"|criminal\s+laws?|bharatiya\s+(?:nyaya|nagarik\s+suraksha|sakshya)\s+(?:sanhita|adhiniyam)"
    r"|indian\s+penal\s+code|code\s+of\s+criminal\s+procedure|indian\s+evidence\s+act)\b(?:,?\s*\d{4})?",
    re.IGNORECASE,
)
SECTION_REF = re.compile(
    r"(?:\b(?:section|sec\.?|s\.|u/s\.?)|कलम|धारा)\s*(\d{1,3}[A-Z]?)\b(?:\s*(?:of\s+(?:the\s+)?)?\(?\s*"
    r"(BNS|IPC|BNSS|CrPC|Cr\.P\.C\.?|BSA|IEA|Evidence Act|NI Act|CPC)\)?)?",
    re.IGNORECASE,
)
ACT_FIRST = re.compile(
    r"\b(BNS|IPC|BNSS|CrPC|BSA)\s*(?:section|sec\.?|s\.)?\s*(\d{1,3}[A-Z]?)\b", re.IGNORECASE
)
ACT_CODE = {"bns": "bns", "ipc": "ipc", "bnss": "bnss", "crpc": "crpc", "cr.p.c": "crpc", "cr.p.c.": "crpc",
            "bsa": "bsa", "iea": "iea", "evidence act": "iea", "ni act": "ni", "cpc": "cpc"}  # fmt: skip

ACT_WORDS = {"bns", "ipc", "bnss", "crpc", "bsa", "iea", "cpc"}
KEYWORD_POOL = 4000
RRF_K = 60
MIN_COVERAGE = 0.4  # sections: statutes use other words than a description of facts
MIN_COVERAGE_CASE_FILES = 0.3
MIN_COVERAGE_PASSAGES = 0.6  # share of the question's (weighted) words a passage must contain
# or: closeness on the meaning scale (0-1) when the coverage is lower. The offline engine only
# matches shared words (unrelated text still scores ~0.35), so for it meaning alone never qualifies.
MIN_SEMANTIC = {"hashing": 0.6, "model": 0.55}  # "model" = any real embedding model; re-check with ai_eval
CHUNK_CHARS = 900


@dataclass
class Source:
    kind: str  # section | judgment | document | case
    pk: int  # Section / JudgmentParagraph / DocumentParagraph / DocumentVersion
    text: str
    title: str
    score: float = 0.0
    coverage: float = 0.0
    semantic: float = 0.0
    chunk: int | None = None
    meta: dict = field(default_factory=dict)
    key: str = ""  # S1, S2 ... set when the prompt is built

    @property
    def ref(self) -> str:
        return f"{self.kind}:{self.pk}" + (f":{self.chunk}" if self.chunk is not None else "")

    @property
    def hash(self) -> str:
        return text_hash(self.text)


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------- question analysis


def expand(text: str) -> str:
    """Add English equivalents of glossary words. A glossary word matches the start of a word, so
    Marathi endings (चोरीचा, चोरीला) still match but a word hidden inside another does not."""
    tokens = WORD.findall(text)
    extra = [en for word, en in GLOSSARY.items()
             if any(t.startswith(word) for t in tokens) or ("-" in word and word in text)]  # fmt: skip
    return text + ("\n" + " ".join(extra) if extra else "")


def query_terms(text: str, limit: int = 24, *, for_sections: bool = False) -> list[str]:
    """Words to search for. for_sections: also leave out words about the law in general (FILLER,
    "under the new criminal law"), which a bare-act section never contains."""
    seen: list[str] = []
    if for_sections:
        text = GENERAL_LAW.sub(" ", text)
    for w in WORD.findall(expand(text).lower()):
        w = EVERYDAY.get(w, w)
        if len(w) < 3 and not w.isdigit():
            continue
        if for_sections and w in FILLER:
            continue
        if w in STOP or w in seen or w in ACT_WORDS or any(ch.isdigit() for ch in w):
            continue  # section numbers and act names are looked up directly (section_refs)
        seen.append(w)
        if len(seen) >= limit:
            break
    return seen


def section_refs(text: str) -> list[tuple[str | None, str]]:
    """[(act code or None, section number)] mentioned in the text, e.g. 'section 103 BNS'."""
    out: list[tuple[str | None, str]] = []
    for m in SECTION_REF.finditer(text):
        code = ACT_CODE.get((m.group(2) or "").lower().rstrip(".")) if m.group(2) else None
        out.append((code, m.group(1).upper()))
    for m in ACT_FIRST.finditer(text):
        out.append((ACT_CODE[m.group(1).lower()], m.group(2).upper()))
    unique: list[tuple[str | None, str]] = []
    for r in out:
        if r not in unique:
            unique.append(r)
    return unique[:6]


# ---------------------------------------------------------------------------- scoring helpers


def _idf(df: int, n: int) -> float:
    return math.log(1 + (n - df + 0.5) / (df + 0.5))


SUFFIXES = ("ments", "ment", "ings", "ing", "ed", "es", "s")


def stem(term: str) -> str:
    if DEVANAGARI.search(term):
        return term
    for suf in SUFFIXES:
        if term.endswith(suf) and len(term) - len(suf) >= 5:
            return term[: -len(suf)]
    if term.endswith("e") and len(term) >= 5:  # cause -> causing, cheque stays whole word + 5
        return term[:-1]
    return term


_PATTERNS: dict[str, re.Pattern] = {}


def pattern(term: str) -> re.Pattern:
    """Whole-word match allowing simple English endings (harass -> harassment); a short word must
    match exactly ("leg" does not match "legal"). Marathi/Hindi words match as written."""
    if term not in _PATTERNS:
        st = stem(term)
        if DEVANAGARI.search(st):
            _PATTERNS[term] = re.compile(re.escape(st))
        else:
            tail = r"\w{0,5}" if len(st) >= 4 else r"s?"
            _PATTERNS[term] = re.compile(r"\b" + re.escape(st) + tail + r"\b")
    return _PATTERNS[term]


@dataclass
class Weights:
    """Word weights for one question over one kind of source.

    A word found nowhere in that kind of source still counts, with the weight of the rarest word
    that is found (so a question about something absent cannot match on its common words only).
    `distinctive` are found words that occur in under 5% of passages: when the question has any,
    a passage must contain at least one of them."""

    idf: dict[str, float]
    distinctive: set[str]
    present: int
    rarest: list[str] = field(default_factory=list)
    min_coverage: float = MIN_COVERAGE

    @classmethod
    def build(cls, terms: list[str], df: dict[str, int], n: int) -> Weights:
        usable = usable_terms(terms, df)
        found = {t: _idf(df[t], n) for t in usable if df.get(t)}
        cap = max(found.values()) if found else _idf(0, max(n, 1))
        distinctive = {t for t in found if df[t] <= max(1, 0.05 * n)}
        rarest = sorted(found, key=lambda t: df[t])
        return cls({t: found.get(t, cap) for t in usable}, distinctive, len(found), rarest)

    def match(self, text: str, avg_len: float) -> tuple[float, float, bool]:
        """(BM25-style score, weighted coverage 0-1, passes the match rule)."""
        low = text.lower()
        length = max(len(low) / 6, 1)
        total = sum(self.idf.values()) or 1.0
        score = covered = 0.0
        hits = set()
        for t, w in self.idf.items():
            tf = len(pattern(t).findall(low))
            if tf:
                score += w * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * length / max(avg_len, 1)))
                covered += w
                hits.add(t)
        cov = covered / total
        ok = (
            cov >= self.min_coverage
            and len(hits) >= min(2, self.present)
            and (not self.distinctive or bool(hits & self.distinctive))
        )
        return score, cov, ok


def _rrf(*rankings: list[int]) -> dict[int, float]:
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, pk in enumerate(ranking):
            fused[pk] = fused.get(pk, 0.0) + 1.0 / (RRF_K + rank + 1)
    return fused


def _pg() -> bool:
    return connection.vendor == "postgresql"


def _keyword_candidates(
    qs, terms: list[str], field_name: str = "text"
) -> tuple[list[tuple[int, str]], Weights]:
    """Rows containing any of the rarest question words, with the question's word weights."""
    empty = Weights({}, set(), 0)
    if not terms:
        return [], empty
    n = qs.count()
    if not n:
        return [], empty
    counts = qs.aggregate(
        **{
            f"t{i}": Count("pk", filter=Q(**{f"{field_name}__icontains": stem(t)}))
            for i, t in enumerate(terms)
        }
    )  # (a little generous: "visa" also counts "advisable"; the exact match is checked in Python)
    df = {t: counts[f"t{i}"] or 0 for i, t in enumerate(terms)}
    weights = Weights.build(terms, df, n)
    weights.min_coverage = MIN_COVERAGE_PASSAGES
    must = weights.distinctive or set(weights.rarest[:8])
    if not must:
        return [], weights
    cond = Q()
    for t in must:  # a passage that can pass the match rule contains one of these words
        cond |= Q(**{f"{field_name}__icontains": stem(t)})
    rows = list(qs.filter(cond).values_list("pk", field_name)[:KEYWORD_POOL])
    return rows, weights


def min_semantic() -> float:
    return MIN_SEMANTIC["hashing" if embeddings.model_name().startswith("hashing") else "model"]


DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def usable_terms(terms: list[str], df: dict[str, int]) -> list[str]:
    """Marathi/Hindi words that appear nowhere in the (English) text are left out of the match
    share when the question was given English equivalents; other missing words still count, so an
    unrelated question still finds nothing."""
    if not any(not DEVANAGARI.search(t) for t in terms):
        return terms
    return [t for t in terms if df.get(t, 0) or not DEVANAGARI.search(t)]


def _semantic(qs, query: str, k: int) -> dict[int, float]:
    try:
        return dict(lib_search._semantic(qs, query, k))
    except embeddings.EmbeddingError:
        return {}  # the meaning engine is unreachable: keyword ranking alone


def _rank(rows: list[tuple[int, str]], weights: Weights, query: str, qs, k: int, semantic_k: int = 60):
    """[(pk, fused score, coverage, semantic)] best first, weak matches dropped."""
    texts = dict(rows)
    avg = (sum(len(t) for t in texts.values()) / 6 / len(texts)) if texts else 1.0
    kw = {pk: weights.match(text, avg) for pk, text in texts.items()}
    kw_rank = [pk for pk, (s, _, _) in sorted(kw.items(), key=lambda x: -x[1][0]) if s > 0][:200]
    sem = _semantic(qs, query, semantic_k)
    fused = _rrf(kw_rank, sorted(sem, key=lambda p: -sem[p]))
    floor = min_semantic()
    missing = [pk for pk in sem if pk not in kw]
    if missing:  # passages found only by meaning: score their words too
        for pk, text in qs.filter(pk__in=missing).values_list("pk", "text"):
            texts[pk] = text
            kw[pk] = weights.match(text, avg)
    out = []
    for pk, f in fused.items():
        _, cov, ok = kw.get(pk, (0.0, 0.0, False))
        s = sem.get(pk, 0.0)
        if not ok and s < floor:
            continue
        out.append((pk, f + 0.05 * cov + 0.02 * s, cov, s))  # rerank: coverage breaks near-ties
    out.sort(key=lambda x: -x[1])
    return out[:k], texts


# ---------------------------------------------------------------------------- per source kind


def find_sections(query: str, terms: list[str], k: int = 4) -> list[Source]:
    qs = Section.objects.select_related("act")
    rows = list(qs.values_list("pk", "heading", "text"))
    if not rows or not terms:
        return []
    n = len(rows)
    low = [(pk, (h or "").lower(), t.lower()) for pk, h, t in rows]
    df = {t: sum(1 for _, h, x in low if pattern(t).search(h) or pattern(t).search(x)) for t in terms}
    weights = Weights.build(terms, df, n)
    avg = sum(len(x) for _, _, x in low) / 6 / n
    kw = {}
    for pk, h, x in low:
        s, cov, ok = weights.match(h + " " + x, avg)
        hs, hcov, _ = weights.match(h, 1)
        # a distinctive word in the heading ("Dacoity", "Theft") is a strong sign on its own
        heading_hit = any(pattern(t).search(h) for t in weights.distinctive)
        kw[pk] = (s + 3 * hs, cov, hcov, ok or (heading_hit and cov >= 0.75 * MIN_COVERAGE))
    kw_rank = [pk for pk, v in sorted(kw.items(), key=lambda i: -i[1][0]) if v[0] > 0][:100]
    sem = _semantic(qs, query, 30)
    fused = _rrf(kw_rank, sorted(sem, key=lambda p: -sem[p]))
    picked, floor = [], min_semantic()
    for pk, f in fused.items():
        _, cov, hcov, ok = kw.get(pk, (0, 0.0, 0.0, False))
        s = sem.get(pk, 0.0)
        if not ok and s < floor:
            continue
        picked.append((pk, f + 0.05 * cov + 0.08 * hcov + 0.02 * s, cov, s))
    picked.sort(key=lambda x: -x[1])
    objs = Section.objects.select_related("act").in_bulk([p for p, *_ in picked[:k]])
    return [_section_source(objs[pk], score, cov, s) for pk, score, cov, s in picked[:k]]


def _section_source(s: Section, score: float = 1.0, cov: float = 1.0, sem: float = 0.0) -> Source:
    return Source(
        "section", s.pk, s.text, f"{s.act.short_title}, section {s.number}"
        + (f" - {s.heading}" if s.heading else ""), score, cov, sem,
        meta={"act": s.act.code, "number": s.number},
    )  # fmt: skip


def explicit_sections(refs: list[tuple[str | None, str]]) -> tuple[list[Source], list[dict]]:
    """Sections named in the question. Returns (found, notes about ones not in the library)."""
    found, notes = [], []
    for code, number in refs:
        qs = Section.objects.select_related("act").filter(number__iexact=number)
        if code:
            qs = qs.filter(act__code=code)
        hits = list(qs[:2])
        if hits:
            found.extend(_section_source(s, 2.0) for s in hits)
        elif code:
            notes.append({"code": "act_missing", "act": code.upper(), "number": number})
    return found, notes


def mapped_sections(found: list[Source]) -> list[Source]:
    """Old/new criminal-code equivalents of the sections found (many-to-many mapping table)."""
    ids = [s.pk for s in found if s.kind == "section"]
    if not ids:
        return []
    out = []
    for m in SectionMapping.objects.select_related("old_section__act", "new_section__act").filter(
        Q(old_section_id__in=ids) | Q(new_section_id__in=ids)
    )[:6]:
        other = m.new_section if m.old_section_id in ids else m.old_section
        if other.pk not in ids:
            src = _section_source(other, 1.5)
            src.meta["mapping"] = {"relation": m.relation, "source_name": m.source_name}
            out.append(src)
    return out


def find_judgments(query: str, terms: list[str], k: int = 4, per_judgment: int = 1) -> list[Source]:
    qs = JudgmentParagraph.objects.all()
    rows, weights = _keyword_candidates(qs, terms)
    ranked, _ = _rank(rows, weights, query, qs, k * 6)
    paras = JudgmentParagraph.objects.select_related("judgment").in_bulk([pk for pk, *_ in ranked])
    out: list[Source] = []
    used: dict[int, int] = {}
    for pk, score, cov, sem in ranked:
        p = paras[pk]
        if used.get(p.judgment_id, 0) >= per_judgment:
            continue
        used[p.judgment_id] = used.get(p.judgment_id, 0) + 1
        j = p.judgment
        cite = j.neutral_citation or j.reported_citation or j.case_number
        out.append(Source(
            "judgment", pk, p.text, f"{j.case_name} ({cite}), para {p.number}", score, cov, sem,
            meta={"judgment": j.pk, "case_name": j.case_name, "citations": [c for c in (
                j.neutral_citation, j.reported_citation, j.case_number, j.cnr) if c]},
        ))  # fmt: skip
        if len(out) >= k:
            break
    return out


def find_documents(query: str, terms: list[str], k: int = 2) -> list[Source]:
    qs = DocumentParagraph.objects.all()
    rows, weights = _keyword_candidates(qs, terms)
    ranked, _ = _rank(rows, weights, query, qs, k)
    paras = DocumentParagraph.objects.select_related("document").in_bulk([pk for pk, *_ in ranked])
    return [
        Source("document", pk, paras[pk].text, f"{paras[pk].document.title}, para {paras[pk].number}",
               score, cov, sem)
        for pk, score, cov, sem in ranked
    ]  # fmt: skip


def chunks(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Stable split of a case file into ~size-character pieces ending at a space."""
    text = re.sub(r"[ \t]+", " ", text or "").strip()
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = text.rfind(" ", start + size // 2, end)
            end = cut if cut > 0 else end
        piece = text[start:end].strip()
        if piece:
            out.append(piece)
        start = end
    return out


def find_case_files(versions, query: str, terms: list[str], k: int = 3, extra: list[tuple[str, str]] = ()):
    """versions: DocumentVersion objects the caller is allowed to read (one case only)."""
    items: list[tuple[object, int, str, str]] = []
    for v in versions:
        for i, piece in enumerate(chunks(v.text_content)):
            items.append((v, i, piece, v.document.title))
    for title, text in extra:  # synthetic case text (evaluation only; never stored)
        for i, piece in enumerate(chunks(text)):
            items.append((None, i, piece, title))
    if not items or not terms:
        return []
    n = len(items)
    df = {t: sum(1 for *_, p, _ in items if pattern(t).search(p.lower())) for t in terms}
    weights = Weights.build(terms, df, n)
    weights.min_coverage = MIN_COVERAGE_CASE_FILES  # the advocate linked these files on purpose
    avg = sum(len(p) for _, _, p, _ in items) / 6 / n
    vec = embeddings.embed([query])[0] if embeddings.model_name().startswith("hashing") else None
    mat = embeddings.embed([p for _, _, p, _ in items]) if vec is not None else None
    scored, floor = [], min_semantic()
    for idx, (v, i, piece, title) in enumerate(items):
        s, cov, ok = weights.match(piece, avg)
        sem = float(mat[idx] @ vec) if mat is not None else 0.0
        if ok or sem >= floor:
            scored.append((s + 3 * cov + 2 * sem, cov, sem, v, i, piece, title))
    scored.sort(key=lambda x: -x[0])
    return [
        Source("case", v.pk if v else 0, piece, f"{title} (case file, part {i + 1})", score, cov, sem,
               chunk=i, meta={"version": v.number if v else None})
        for score, cov, sem, v, i, piece, title in scored[:k]
    ]  # fmt: skip


@dataclass
class Retrieval:
    sources: list[Source]
    notes: list[dict]
    terms: list[str]


def _interleave(lists: list[list[Source]], k: int) -> list[Source]:
    """Take turns from each result list (best first), skipping repeats, up to k."""
    out: list[Source] = []
    seen: set[str] = set()
    for i in range(max((len(x) for x in lists), default=0)):
        for x in lists:
            if i < len(x) and x[i].ref not in seen:
                seen.add(x[i].ref)
                out.append(x[i])
    return out[:k]


def names_a_heading(focus_terms: list[str]) -> bool:
    """Does the question itself name something an Act has a section heading for ("theft",
    "cheating", "dowry death")? Only such a question is also searched on its own: a general question
    ("which offence is made out?") or one about something the Acts do not deal with (GST, visas)
    is searched together with the facts, as before."""
    if not focus_terms:
        return False
    headings = [h.lower() for h in Section.objects.values_list("heading", flat=True) if h]
    n = len(headings) or 1
    for t in focus_terms:
        hits = sum(1 for h in headings if pattern(t).search(h))
        if hits and hits <= max(1, 0.05 * n):
            return True
    return False


def heading_words_only(terms: list[str]) -> list[str]:
    """For sections, when the text names an offence a section heading covers ("murdered" ->
    "Murder"): match on the words that occur in section headings ("murder", "punishment") and leave
    out the rest - people's names, places, objects ("Ramesh", "knife") - which would otherwise
    decide the match instead of the offence. Text that names no heading keeps every word, so a
    question about something the Acts do not cover (GST, visas) still finds nothing."""
    headings = [h.lower() for h in Section.objects.values_list("heading", flat=True) if h]
    # "names an offence": a word that is a whole one-word heading ("Murder", "Theft", "Cheating")
    single = [h.strip(" .") for h in headings if WORD.fullmatch(h.strip(" ."))]
    if not any(pattern(w).fullmatch(h) for w in terms for h in single):
        return terms
    kept = [w for w in terms if DEVANAGARI.search(w) or any(pattern(w).search(h) for h in headings)]
    return kept or terms


def _searched(find, query: str, terms: list[str], focus: str, focus_terms: list[str], k: int):
    """Sections for a question typed apart from the facts: search the question on its own as well
    as together with the facts and take turns, so a long account of the facts cannot drown out a
    question that names its subject."""
    together = find(query, terms, k)
    if not focus_terms or focus_terms == terms:
        return together
    return _interleave([find(focus, focus_terms, k), together], k)


def retrieve(query: str, *, focus: str = "", case_versions=(), incident_date=None, extra_case_text=(),
             max_sections: int = 4, max_judgments: int = 4, max_documents: int = 1,
             max_case: int = 3) -> Retrieval:  # fmt: skip
    """query: everything the advocate typed; focus: the question alone (if typed apart from facts)."""
    terms = query_terms(query)
    section_terms = heading_words_only(query_terms(query, for_sections=True))
    focus_terms = query_terms(focus, for_sections=True) if focus and focus.strip() != query.strip() else []
    if not names_a_heading(focus_terms):
        focus_terms = []
    focus_terms = heading_words_only(focus_terms)
    refs = section_refs(query)
    named, notes = explicit_sections(refs)
    found = named + [
        s
        for s in _searched(find_sections, query, section_terms, focus, focus_terms, max_sections)
        if s.pk not in {n.pk for n in named}
    ]
    found = found[: max(max_sections, len(named))]
    found += mapped_sections(found)
    if incident_date is not None:
        import datetime as dt

        if incident_date < dt.date(2024, 7, 1):
            savings = Section.objects.select_related("act").filter(act__code="bns", number="358").first()
            notes.append({"code": "old_code_period", "date": incident_date.isoformat(),
                          "has_ipc": Section.objects.filter(act__code="ipc").exists()})  # fmt: skip
            if savings and savings.pk not in {s.pk for s in found}:
                found.append(_section_source(savings, 0.5))
    judgments = find_judgments(query, terms, max_judgments)  # judgments need the facts too
    documents = find_documents(query, terms, max_documents) if max_documents else []
    case = find_case_files(case_versions, query, terms, max_case, list(extra_case_text)) if (
        case_versions or extra_case_text) else []  # fmt: skip
    sources = [*case, *found, *judgments, *documents]
    for i, s in enumerate(sources, start=1):
        s.key = f"S{i}"
    return Retrieval(sources, notes, terms)
