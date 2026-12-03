"""Library ingestion: store judgments/acts with provenance and versions, embeddings, mapping
imports, the background-run wrapper. Never logs document text."""

from __future__ import annotations

import csv
import datetime as dt
import io
import logging
import secrets
import threading

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from apps.core.models import Court
from apps.core.storage import get_storage

from . import acts as act_parser
from . import embeddings, sources, text
from .models import (
    Act,
    Document,
    DocumentParagraph,
    Feed,
    IngestRun,
    Judgment,
    JudgmentParagraph,
    LibrarySettings,
    Section,
    SectionMapping,
    Source,
)

log = logging.getLogger(__name__)

# Dataset bench code -> our court reference data (only the ones we know; others stay unlinked).
BENCH_COURTS = {
    "hcaurdb": "bombay-hc-aurangabad",
    "hcbgoa": "bombay-hc-goa",
    "newas": "bombay-hc",
    "newos": "bombay-hc",
    "newos_spl": "bombay-hc",
    "nagpurdb": "bombay-hc-nagpur",
}
# Bench -> state, only where we know it (others stay blank rather than guessed).
BENCH_STATES = {
    "hcaurdb": "Maharashtra",
    "newas": "Maharashtra",
    "newos": "Maharashtra",
    "newos_spl": "Maharashtra",
    "nagpurdb": "Maharashtra",
    "kolhcdb": "Maharashtra",
    "hcbgoa": "Goa",
}


class IngestError(Exception):
    pass


def source(code: str) -> Source:
    info = sources.SOURCES[code]
    obj, _ = Source.objects.update_or_create(
        code=code,
        defaults={k: info[k] for k in ("name", "url", "licence", "attribution")},
    )
    return obj


# ---------------------------------------------------------------- judgments


def _search_text(j: Judgment) -> str:
    parts = [j.case_name, j.case_number, j.cnr, j.neutral_citation, j.reported_citation, *j.judges]
    return " ".join(p for p in parts if p).lower()[:2000]


def _court_for(rec: sources.JudgmentRecord) -> Court | None:
    code = "supreme-court" if rec.court_level == "supreme" else BENCH_COURTS.get(rec.bench)
    return Court.objects.filter(code=code).first() if code else None


def store_judgment(rec: sources.JudgmentRecord, run: IngestRun | None = None, new_only: bool = False) -> str:
    """Insert or update one judgment. Returns "added", "updated" or "skipped".
    `new_only`: a judgment we already have is skipped without reading its PDF (fast daily sync)."""
    if new_only and Judgment.objects.filter(source__code=rec.source_code, source_key=rec.source_key).exists():
        return "skipped"
    pages = text.pdf_pages(rec.pdf)
    paras = text.split_paragraphs(pages)
    full = "\n".join(p.text for p in paras)
    digest = text.content_hash(full) if full else text.content_hash(rec.pdf.hex()[:20000])
    src = source(rec.source_code)
    with transaction.atomic():
        existing = Judgment.objects.select_for_update().filter(source=src, source_key=rec.source_key).first()
        if existing and existing.content_hash == digest:
            return "skipped"
        j = existing or Judgment(source=src, source_key=rec.source_key)
        if existing:
            j.version += 1
        for name in (
            "source_url", "court_level", "court_name", "bench", "case_name", "case_number", "cnr",
            "neutral_citation", "reported_citation", "judges", "decision_date", "disposal", "language",
            "court_code",
        ):  # fmt: skip
            setattr(j, name, getattr(rec, name))
        j.case_name = (rec.case_name or rec.case_number or rec.source_key)[:500]
        j.licence = src.licence
        j.retrieved_at = timezone.now()
        j.content_hash = digest
        j.page_count = len(pages)
        j.text_status = Judgment.TextStatus.OK if paras else Judgment.TextStatus.NEEDS_OCR
        j.court = _court_for(rec)
        j.country = "IN"
        j.state = BENCH_STATES.get(rec.bench, "") if rec.court_level == "high" else ""
        j.ingest_run = run
        j.search_text = _search_text(j)
        j.save()
        if existing:
            j.paragraphs.all().delete()
        JudgmentParagraph.objects.bulk_create(
            JudgmentParagraph(judgment=j, number=i, label=p.label[:20], page=p.page, text=p.text)
            for i, p in enumerate(paras, start=1)
        )
    return "updated" if existing else "added"


# ---------------------------------------------------------------- acts


ACT_INFO_KEYS = ("short_title", "year", "status", "status_note", "level", "state", "language")


def store_act(
    code: str, pdf: bytes, url: str, run: IngestRun | None = None, info: dict | None = None,
    source_code: str = "india-code", origin_note: str = "", licence: str = "",
) -> tuple[str, list[str]]:  # fmt: skip
    """Parse an act PDF (India Code layout) and store/replace it. Returns (result, missing sections).
    `info` (title, year, status ...) comes from a feed or an upload; known acts have defaults."""
    info = {**sources.ACTS.get(code, {}), **{k: v for k, v in (info or {}).items() if v not in (None, "")}}
    if not info.get("short_title") or not info.get("year"):
        raise IngestError(f"Give the act's short title and year for {code!r}.")
    parsed = act_parser.parse_act(text.pdf_pages(pdf))
    if not parsed.sections:
        raise IngestError("No sections could be read from this PDF (is it the India Code text?).")
    digest = text.content_hash("\n".join(f"{s.number}|{s.heading}|{s.text}" for s in parsed.sections))
    src = source(source_code)
    with transaction.atomic():
        act = Act.objects.select_for_update().filter(code=code).first()
        if act and act.content_hash == digest:
            return "skipped", parsed.missing
        result = "updated" if act else "added"
        act = act or Act(code=code, source=src)
        if result == "updated":
            act.version += 1
        act.source = src
        act.source_key = code
        act.source_url = url
        act.licence = licence or src.licence
        act.origin_note = origin_note[:300]
        act.retrieved_at = timezone.now()
        act.content_hash = digest
        act.short_title = info["short_title"][:200]
        act.year = int(info["year"])
        act.status = info.get("status") or Act.Status.IN_FORCE
        act.status_note = info.get("status_note", "")[:300]
        act.level = info.get("level") or "central"
        act.state = info.get("state", "")[:80]
        act.language = info.get("language") or "en"
        act.act_number = parsed.act_number
        act.text_as_on = parsed.text_as_on
        act.ingest_run = run
        act.save()
        # keep section rows (and so bookmarks/mappings) when the number still exists
        keep = {s.number: s for s in act.sections.all()}
        seen = set()
        for order, ps in enumerate(parsed.sections, start=1):
            sec = keep.get(ps.number) or Section(act=act, number=ps.number)
            sec.order, sec.heading, sec.chapter = order, ps.heading[:500], ps.chapter[:300]
            if sec.text != ps.text:
                sec.text = ps.text
                sec.embedding = None
            sec.save()
            seen.add(ps.number)
        act.sections.exclude(number__in=seen).delete()
    return result, parsed.missing


# ---------------------------------------------------------------- mapping (IPC<->BNS etc.)

MAPPING_COLUMNS = {"old_act", "old_section", "new_act", "new_section", "relation", "note"}


def import_mapping(csv_text: str, source_name: str, source_url: str = "") -> dict:
    """Rows: old_act,old_section,new_act,new_section,relation,note. Both acts must already be
    imported; a row naming a section we do not have is reported, never created."""
    if not source_name.strip():
        raise IngestError("Every mapping must name its source.")
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames or not MAPPING_COLUMNS.issubset(set(reader.fieldnames)):
        raise IngestError(f"CSV columns must be: {', '.join(sorted(MAPPING_COLUMNS))}")
    added = skipped = 0
    problems: list[str] = []
    for line, row in enumerate(reader, start=2):

        def find(act_code: str, number: str, line: int = line) -> Section | None:
            if not number.strip():
                return None
            sec = Section.objects.filter(act__code=act_code.strip(), number=number.strip()).first()
            if sec is None:
                problems.append(f"line {line}: {act_code} section {number} is not in the library")
            return sec

        old = find(row["old_act"], row["old_section"])
        new = find(row["new_act"], row["new_section"])
        relation = (row.get("relation") or "same").strip()
        if relation not in SectionMapping.Relation.values:
            problems.append(f"line {line}: unknown relation {relation!r}")
            continue
        if (row["old_section"].strip() and old is None) or (row["new_section"].strip() and new is None):
            continue
        if old is None and new is None:
            continue
        _, created = SectionMapping.objects.update_or_create(
            old_section=old,
            new_section=new,
            defaults={
                "relation": relation,
                "note": (row.get("note") or "")[:500],
                "source_name": source_name[:300],
                "source_url": source_url,
            },
        )
        added += created
        skipped += not created
    return {"added": added, "updated": skipped, "problems": problems[:50]}


# ---------------------------------------------------------------- uploaded documents

UPLOAD_FIELDS = ("title", "doc_type", "authority", "reference", "issued_date", "language", "state", "country")


def store_document(
    pdf: bytes, meta: dict, run: IngestRun | None = None, file_name: str = "", file_key: str = ""
) -> str:
    """An official document uploaded by an administrator (rules, notification, circular, report).
    The original file is kept so readers can open it."""
    pages = text.pdf_pages(pdf)
    paras = text.split_paragraphs(pages)
    digest = text.content_hash(pdf.hex()[:200000] + "\n".join(p.text for p in paras))
    src = source("admin-upload")
    if Document.objects.filter(source=src, content_hash=digest).exists():
        return "skipped"
    key = file_key
    if not key:
        key = f"library/{secrets.token_hex(16)}.pdf"
        get_storage().save(key, [pdf], "application/pdf")
    with transaction.atomic():
        d = Document(source=src, source_key=f"upload/{secrets.token_hex(8)}", content_hash=digest)
        for name in UPLOAD_FIELDS:
            if meta.get(name) not in (None, ""):
                setattr(d, name, meta[name])
        d.title = (meta.get("title") or file_name or "Untitled")[:500]
        d.source_url = meta.get("source_url") or "https://example.invalid/uploaded"
        d.licence = meta["licence"][:100]
        d.origin_note = (meta.get("origin_note") or "")[:300]
        d.retrieved_at = timezone.now()
        d.page_count = len(pages)
        d.text_status = "ok" if paras else "needs_ocr"
        d.file_key, d.file_name = key, file_name[:200]
        d.ingest_run = run
        d.save()
        DocumentParagraph.objects.bulk_create(
            DocumentParagraph(document=d, number=i, label=p.label[:20], page=p.page, text=p.text)
            for i, p in enumerate(paras, start=1)
        )
    return "added"


# ---------------------------------------------------------------- embeddings


def _pg_vector_column() -> bool:
    if connection.vendor != "postgresql":
        return False
    with connection.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_name = 'library_judgmentparagraph' "
            "AND column_name = 'vec'"
        )
        return cur.fetchone() is not None


EMBEDDED = (
    (JudgmentParagraph, "library_judgmentparagraph"),
    (Section, "library_section"),
    (DocumentParagraph, "library_documentparagraph"),
)


def reset_embeddings(dims: int) -> None:
    """Forget all vectors (the model changed). On PostgreSQL also resize the vector columns."""
    for model, table in EMBEDDED:
        model.objects.update(embedding=None)
        if _pg_vector_column():
            with connection.cursor() as cur:
                cur.execute(f"DROP INDEX IF EXISTS {table}_vec")
                cur.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS vec")
                cur.execute(f"ALTER TABLE {table} ADD COLUMN vec vector({int(dims)})")
                cur.execute(f"CREATE INDEX {table}_vec ON {table} USING hnsw (vec vector_cosine_ops)")


def embed_pending(batch: int = 64, limit: int | None = None) -> int:
    """Embed paragraphs and sections that have no vector yet. Returns how many were embedded."""
    done = 0
    pg = _pg_vector_column()
    for model, table in EMBEDDED:
        while limit is None or done < limit:
            rows = list(model.objects.filter(embedding__isnull=True).values_list("pk", "text")[:batch])
            if not rows:
                break
            vectors = embeddings.embed([t[:4000] for _, t in rows])
            for (pk, _), vec in zip(rows, vectors, strict=True):
                model.objects.filter(pk=pk).update(embedding=embeddings.to_bytes(vec))
                if pg:
                    with connection.cursor() as cur:
                        literal = "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
                        cur.execute(f"UPDATE {table} SET vec = %s::vector WHERE id = %s", [literal, pk])  # noqa: S608
            done += len(rows)
    return done


# ---------------------------------------------------------------- background runs


def run_ingest(run_id: int) -> None:
    taken = IngestRun.objects.filter(pk=run_id, status=IngestRun.Status.QUEUED).update(
        status=IngestRun.Status.RUNNING, started_at=timezone.now()
    )
    if not taken:
        return
    run = IngestRun.objects.get(pk=run_id)
    p = run.params or {}
    counts = {"added": 0, "updated": 0, "skipped": 0, "failed": 0}
    message = ""
    try:
        if run.kind == IngestRun.Kind.JUDGMENTS:
            feed = run.feed
            year = resolve_year(p["year"])
            done_parts = set((feed.state or {}).get(f"parts_{year}", [])) if feed else set()
            new_only = p.get("mode", "full_check") == "new_only"
            limit = int(p.get("limit", 100))
            skip = frozenset(done_parts) if new_only else frozenset()
            # The limit counts work done (added/changed/failed), not judgments we already have.
            if run.source.code == "sc-open-data":
                records = sources.supreme_court(year, 10**9, skip)
            else:
                records = sources.high_court(year, p["court"], p["bench"], 10**9, skip)
            n = 0
            for rec in records:
                if isinstance(rec, sources.PartDone):
                    done_parts.add(rec.name)
                    if feed:
                        state = {**(feed.state or {}), f"parts_{year}": sorted(done_parts)}
                        Feed.objects.filter(pk=feed.pk).update(state=state)
                        feed.state = state
                    continue
                n += 1
                try:
                    counts[store_judgment(rec, run, new_only=new_only)] += 1
                except Exception as exc:  # noqa: BLE001 - one bad PDF must not stop the import
                    counts["failed"] += 1
                    log.warning("judgment %s failed: %s", rec.source_key, type(exc).__name__)
                if n % 25 == 0:
                    IngestRun.objects.filter(pk=run_id).update(**counts)
                work = counts["added"] + counts["updated"] + counts["failed"]
                if work + (0 if new_only else counts["skipped"]) >= limit:
                    break
            if p.get("embed", True):
                embed_pending()
        elif run.kind == IngestRun.Kind.ACT:
            pdf = sources.download(p["url"]) if not p.get("pdf_path") else open(p["pdf_path"], "rb").read()  # noqa: SIM115
            result, missing = store_act(p["code"], pdf, p["url"], run, info=p.get("info"))
            counts[result] += 1
            if missing:
                message = f"Sections not found in the PDF: {', '.join(missing[:40])}"
            embed_pending()
        elif run.kind == IngestRun.Kind.UPLOAD:
            pdf = get_storage().open(p["file_key"]).read()
            if p["as"] == "act":
                result, missing = store_act(
                    p["code"], pdf, p.get("source_url") or "https://example.invalid/uploaded", run,
                    info=p.get("info"), source_code="admin-upload", origin_note=p.get("origin_note", ""),
                    licence=p["licence"],
                )  # fmt: skip
                if missing:
                    message = f"Sections not found in the PDF: {', '.join(missing[:40])}"
            elif p["as"] == "judgment":
                rec = sources.JudgmentRecord(
                    source_code="admin-upload", source_key=f"upload/{p['file_key']}",
                    source_url=p.get("source_url") or "https://example.invalid/uploaded",
                    court_level=p["court_level"], court_name=p["court_name"], case_name=p["title"],
                    case_number=p.get("case_number", ""), neutral_citation=p.get("citation", ""),
                    decision_date=dt.date.fromisoformat(p["decision_date"]) if p.get("decision_date") else None,  # noqa: E501
                    judges=[j.strip() for j in p.get("judges", "").split(",") if j.strip()],
                    language=p.get("language") or "en", pdf=pdf,
                )  # fmt: skip
                result = store_judgment(rec, run)
                Judgment.objects.filter(source__code="admin-upload", source_key=rec.source_key).update(
                    licence=p["licence"][:100],
                    origin_note=p.get("origin_note", "")[:300],
                    state=p.get("state", ""),
                )
            else:
                result = store_document(pdf, p, run, file_name=p.get("file_name", ""), file_key=p["file_key"])
            counts[result] += 1
            embed_pending()
        elif run.kind == IngestRun.Kind.EMBEDDINGS:
            counts["added"] = embed_pending()
        status = IngestRun.Status.DONE
        if run.feed_id:
            Feed.objects.filter(pk=run.feed_id).update(last_synced_at=timezone.now())
    except Exception as exc:  # noqa: BLE001
        log.error("ingest run %s failed: %s", run_id, type(exc).__name__)
        status = IngestRun.Status.FAILED
        if isinstance(exc, IngestError):
            message = str(exc)[:300]
        elif isinstance(exc, OSError | TimeoutError):  # network dropped mid-stream
            stored = counts["added"] + counts["updated"] + counts["skipped"]
            message = (
                f"The download stopped ({type(exc).__name__}) after {stored} judgments; they are kept. "
                "Run the same import again - judgments already stored are skipped."
            )
            if stored and p.get("embed", True):
                embed_pending()  # what was stored is still searchable by meaning
        else:
            message = f"Import failed ({type(exc).__name__})."
    IngestRun.objects.filter(pk=run_id).update(
        status=status, message=message[:500], finished_at=timezone.now(), **counts
    )


def resolve_year(value) -> int:
    """A feed may say "current" so that a daily sync always follows this year's judgments."""
    if str(value) == "current":
        return timezone.localdate().year
    return int(value)


def start_run(
    kind: str, source_code: str, params: dict, user=None, feed: Feed | None = None, trigger: str = "manual"
) -> IngestRun:
    run = IngestRun.objects.create(
        kind=kind, source=source(source_code), params=params, requested_by=user, feed=feed, trigger=trigger
    )
    mode = settings.LIBRARY_INGEST_RUNNER

    def go() -> None:
        if mode == "thread":
            threading.Thread(target=run_ingest, args=(run.pk,), daemon=True).start()
        elif mode == "inline":
            run_ingest(run.pk)
        else:
            from .tasks import run_ingest_task

            run_ingest_task.delay(run.pk)

    transaction.on_commit(go)
    return run


# ---------------------------------------------------------------- feeds and scheduled sync

FEED_SOURCE = {
    Feed.Kind.SC_JUDGMENTS: ("sc-open-data", IngestRun.Kind.JUDGMENTS),
    Feed.Kind.HC_JUDGMENTS: ("hc-open-data", IngestRun.Kind.JUDGMENTS),
    Feed.Kind.ACT: ("india-code", IngestRun.Kind.ACT),
}


def feed_params(feed: Feed) -> dict:
    c = feed.config or {}
    if feed.kind == Feed.Kind.ACT:
        return {"code": c["code"], "url": c["url"], "info": c.get("info", {})}
    params = {"year": c.get("year", "current"), "limit": feed.per_run_limit, "mode": feed.mode}
    if feed.kind == Feed.Kind.HC_JUDGMENTS:
        params |= {"court": c["court"], "bench": c["bench"]}
    return params


def busy(feed: Feed) -> bool:
    return feed.runs.filter(status__in=[IngestRun.Status.QUEUED, IngestRun.Status.RUNNING]).exists()


def sync_feed(feed: Feed, user=None, trigger: str = "manual") -> IngestRun:
    if busy(feed):
        raise IngestError("This source is already being synced.")
    source_code, kind = FEED_SOURCE[feed.kind]
    return start_run(kind, source_code, feed_params(feed), user=user, feed=feed, trigger=trigger)


def last_slot(feed: Feed, cfg: LibrarySettings, now: dt.datetime) -> dt.datetime | None:
    """The most recent scheduled time (India time) at or before `now`, or None for manual feeds."""
    local = timezone.localtime(now)
    slot = local.replace(hour=cfg.daily_hour, minute=0, second=0, microsecond=0)
    if feed.schedule == Feed.Schedule.DAILY:
        return slot if slot <= local else slot - dt.timedelta(days=1)
    if feed.schedule == Feed.Schedule.WEEKLY:
        slot -= dt.timedelta(days=(local.weekday() - cfg.weekly_weekday) % 7)
        return slot if slot <= local else slot - dt.timedelta(days=7)
    return None


def due_feeds(now: dt.datetime | None = None) -> list[Feed]:
    now = now or timezone.now()
    cfg = LibrarySettings.current()
    if not cfg.auto_sync:
        return []
    due = []
    for feed in Feed.objects.filter(enabled=True).exclude(schedule=Feed.Schedule.MANUAL):
        slot = last_slot(feed, cfg, now)
        if slot and (feed.last_synced_at is None or feed.last_synced_at < slot) and not busy(feed):
            due.append(feed)
    return due


def sync_due(now: dt.datetime | None = None) -> int:
    started = 0
    for feed in due_feeds(now):
        try:
            sync_feed(feed, trigger="schedule")
            started += 1
        except IngestError:
            pass
    return started
