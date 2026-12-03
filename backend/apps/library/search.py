"""Library search: keyword (all words), exact phrase, or semantic (embeddings), with filters.

PostgreSQL uses full-text search (`simple` configuration, so Marathi/Hindi words are kept as
they are) on a GIN index and pgvector for semantic search. SQLite (laptop tests) falls back to
case-insensitive matching and a numpy cosine scan - same results shape, slower at scale.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
from django.contrib.postgres.search import SearchQuery, SearchVector
from django.db import connection
from django.db.models import Case, Q, QuerySet, Value, When
from django.db.models.functions import Replace

from . import embeddings
from .models import Document, DocumentParagraph, Judgment, JudgmentParagraph, Section

PAGE_SIZE = 20
SEMANTIC_TOP = 60
TERM = re.compile(r"[\wऀ-ॿ]+", re.UNICODE)


def terms(q: str) -> list[str]:
    return [t for t in TERM.findall(q) if len(t) > 1][:12]


def _pg() -> bool:
    return connection.vendor == "postgresql"


def _text_filter(qs: QuerySet, q: str, mode: str, field: str = "text") -> QuerySet:
    if mode == "phrase":
        if _pg():
            return qs.annotate(_v=SearchVector(field, config="simple")).filter(
                _v=SearchQuery(q, search_type="phrase", config="simple"), **{f"{field}__icontains": q}
            )
        return qs.filter(**{f"{field}__icontains": q})
    words = terms(q)
    if not words:
        return qs.none()
    if _pg():
        return qs.annotate(_v=SearchVector(field, config="simple")).filter(
            _v=SearchQuery(" ".join(words), search_type="plain", config="simple")
        )
    for w in words:
        qs = qs.filter(**{f"{field}__icontains": w})
    return qs


def snippet(text: str, q: str, size: int = 280) -> str:
    low = text.lower()
    pos = -1
    for w in [q.strip(), *terms(q)]:
        if w and (pos := low.find(w.lower())) >= 0:
            break
    if pos < 0:
        return text[:size] + ("…" if len(text) > size else "")
    start = max(0, pos - size // 3)
    out = text[start : start + size]
    return ("…" if start else "") + out + ("…" if start + size < len(text) else "")


def _semantic(qs: QuerySet, q: str, k: int = SEMANTIC_TOP) -> list[tuple[int, float]]:
    """(pk, score) of the k closest rows (rows without an embedding are ignored)."""
    vec = embeddings.embed([q])[0]
    table = qs.model._meta.db_table
    if _pg() and _has_vec(table):
        ids = list(qs.values_list("pk", flat=True)[:200_000])
        if not ids:
            return []
        literal = "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
        with connection.cursor() as cur:
            cur.execute(
                f"SELECT id, 1 - (vec <=> %s::vector) FROM {table} "  # noqa: S608 - fixed table names
                "WHERE vec IS NOT NULL AND id = ANY(%s) ORDER BY vec <=> %s::vector LIMIT %s",
                [literal, ids, literal, k],
            )
            return [(pk, float(score)) for pk, score in cur.fetchall()]
    rows = list(qs.filter(embedding__isnull=False).values_list("pk", "embedding")[:200_000])
    if not rows:
        return []
    matrix = np.vstack([embeddings.from_bytes(e) for _, e in rows])
    if matrix.shape[1] != vec.shape[0]:
        return []  # stored with another model; re-embed needed
    scores = matrix @ vec
    best = np.argsort(-scores)[:k]
    return [(rows[i][0], float(scores[i])) for i in best if scores[i] > 0]


def _has_vec(table: str) -> bool:
    with connection.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = 'vec'", [table]
        )
        return cur.fetchone() is not None


@dataclass
class Hit:
    obj: object
    paragraph: object | None
    snippet: str
    score: float | None = None


def filter_judgments(params) -> QuerySet:
    qs = Judgment.objects.all()
    if v := params.get("court_level"):
        qs = qs.filter(court_level=v)
    if v := params.get("court"):
        qs = qs.filter(Q(court_name__icontains=v) | Q(court__code=v))
    if v := params.get("judge"):
        qs = qs.filter(search_text__icontains=v.lower())
    if v := params.get("case_name"):
        qs = qs.filter(Q(case_name__icontains=v) | Q(case_number__icontains=v))
    if v := params.get("citation"):
        # "2023INSC600", "2023 INSC 600" and "[2023] 10 S.C.R. 1001" all match, spaces ignored
        compact = "".join(v.split())
        qs = qs.annotate(
            _nc=Replace("neutral_citation", Value(" "), Value("")),
            _rc=Replace("reported_citation", Value(" "), Value("")),
        ).filter(Q(_nc__icontains=compact) | Q(_rc__icontains=compact) | Q(cnr__iexact=compact))
    if v := params.get("from"):
        qs = qs.filter(decision_date__gte=v)
    if v := params.get("to"):
        qs = qs.filter(decision_date__lte=v)
    for name in ("country", "state", "language"):
        if v := params.get(name):
            qs = qs.filter(**{f"{name}__iexact": v})
    if v := params.get("added_after"):
        qs = qs.filter(added_at__gte=v)
    return qs


def search_judgments(params, page: int = 1) -> tuple[list[Hit], int]:
    q = (params.get("q") or "").strip()
    mode = params.get("mode") or "keyword"
    judgments = filter_judgments(params)
    if not q:
        total = judgments.count()
        page_qs = judgments.order_by("-decision_date", "-pk")[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
        return [Hit(j, None, "") for j in page_qs], total

    paragraphs = JudgmentParagraph.objects.filter(judgment__in=judgments)
    if mode == "semantic":
        best = _semantic(paragraphs, q)
        by_judgment: dict[int, tuple[int, float]] = {}
        para_judgment = dict(
            JudgmentParagraph.objects.filter(pk__in=[pk for pk, _ in best]).values_list("pk", "judgment_id")
        )
        for pk, score in best:
            by_judgment.setdefault(para_judgment[pk], (pk, score))
        ordered = list(by_judgment.items())
        total = len(ordered)
        chunk = ordered[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
        objs = Judgment.objects.in_bulk([jid for jid, _ in chunk])
        paras = JudgmentParagraph.objects.in_bulk([pk for _, (pk, _) in chunk])
        return [
            Hit(objs[jid], paras[pk], snippet(paras[pk].text, q), round(score, 3))
            for jid, (pk, score) in chunk
        ], total

    matching = _text_filter(paragraphs, q, mode)
    by_meta = judgments.filter(
        *[Q(search_text__icontains=w.lower()) for w in (terms(q) if mode != "phrase" else [q])]
    )
    if _pg():
        ids = judgments.filter(Q(pk__in=matching.values("judgment_id")) | Q(pk__in=by_meta.values("pk")))
    else:
        # SQLite plans "pk IN (subquery) OR pk IN (subquery)" badly (a scan per row); collect ids once.
        found = set(matching.values_list("judgment_id", flat=True)) | set(
            by_meta.values_list("pk", flat=True)
        )
        ids = judgments.filter(pk__in=found)
    total = ids.count()
    page_objs = list(ids.order_by("-decision_date", "-pk")[(page - 1) * PAGE_SIZE : page * PAGE_SIZE])
    first: dict[int, JudgmentParagraph] = {}
    for para in matching.filter(judgment__in=[j.pk for j in page_objs]).order_by("judgment_id", "number"):
        first.setdefault(para.judgment_id, para)
    hits = []
    for j in page_objs:
        para = first.get(j.pk)
        hits.append(Hit(j, para, snippet(para.text, q) if para else ""))
    return hits, total


def search_sections(params, page: int = 1) -> tuple[list[Hit], int]:
    q = (params.get("q") or "").strip()
    mode = params.get("mode") or "keyword"
    qs = Section.objects.select_related("act")
    if v := params.get("level"):
        qs = qs.filter(act__level=v)
    if v := params.get("state"):
        qs = qs.filter(act__state__iexact=v)
    if v := params.get("country"):
        qs = qs.filter(act__country__iexact=v)
    if v := params.get("act"):
        qs = qs.filter(act__code=v)
    if v := params.get("section"):
        qs = qs.filter(number__iexact=v.strip())
    if q and mode == "semantic":
        best = _semantic(qs, q)
        total = len(best)
        chunk = best[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
        objs = Section.objects.select_related("act").in_bulk([pk for pk, _ in chunk])
        return [Hit(objs[pk], None, snippet(objs[pk].text, q), round(s, 3)) for pk, s in chunk], total
    if q:
        in_text = _text_filter(qs, q, mode)
        in_heading = qs.filter(*[Q(heading__icontains=w) for w in (terms(q) if mode != "phrase" else [q])])
        qs = qs.filter(Q(pk__in=in_text.values("pk")) | Q(pk__in=in_heading.values("pk"))).annotate(
            heading_hit=Case(When(pk__in=in_heading.values("pk"), then=Value(0)), default=Value(1))
        )
        order = ["heading_hit", "act__short_title", "order"]  # sections named after the words come first
    else:
        order = ["act__short_title", "order"]
    total = qs.count()
    rows = qs.order_by(*order)[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
    return [Hit(s, None, snippet(s.text, q) if q else s.text[:280]) for s in rows], total


def search_documents(params, page: int = 1) -> tuple[list[Hit], int]:
    """Uploaded official documents (rules, notifications, circulars, reports)."""
    q = (params.get("q") or "").strip()
    mode = params.get("mode") or "keyword"
    docs = Document.objects.all()
    if v := params.get("doc_type"):
        docs = docs.filter(doc_type=v)
    for name in ("country", "state", "language"):
        if v := params.get(name):
            docs = docs.filter(**{f"{name}__iexact": v})
    if v := params.get("authority"):
        docs = docs.filter(authority__icontains=v)
    if v := params.get("added_after"):
        docs = docs.filter(added_at__gte=v)
    if not q:
        total = docs.count()
        return [Hit(d, None, "") for d in docs[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]], total
    paragraphs = DocumentParagraph.objects.filter(document__in=docs)
    if mode == "semantic":
        best = _semantic(paragraphs, q)
        first: dict[int, tuple[int, float]] = {}
        owner = dict(
            DocumentParagraph.objects.filter(pk__in=[pk for pk, _ in best]).values_list("pk", "document_id")
        )
        for pk, score in best:
            first.setdefault(owner[pk], (pk, score))
        ordered = list(first.items())
        chunk = ordered[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
        objs = Document.objects.in_bulk([d for d, _ in chunk])
        paras = DocumentParagraph.objects.in_bulk([pk for _, (pk, _) in chunk])
        return [
            Hit(objs[d], paras[pk], snippet(paras[pk].text, q), round(sc, 3)) for d, (pk, sc) in chunk
        ], len(ordered)
    matching = _text_filter(paragraphs, q, mode)
    words = terms(q) if mode != "phrase" else [q]
    found = set(matching.values_list("document_id", flat=True)) | set(
        docs.filter(*[Q(title__icontains=w) for w in words]).values_list("pk", flat=True)
    )
    ids = docs.filter(pk__in=found)
    total = ids.count()
    page_objs = list(ids[(page - 1) * PAGE_SIZE : page * PAGE_SIZE])
    first_para: dict[int, DocumentParagraph] = {}
    for para in matching.filter(document__in=page_objs).order_by("document_id", "number"):
        first_para.setdefault(para.document_id, para)
    return [
        Hit(d, first_para.get(d.pk), snippet(first_para[d.pk].text, q) if d.pk in first_para else "")
        for d in page_objs
    ], total
