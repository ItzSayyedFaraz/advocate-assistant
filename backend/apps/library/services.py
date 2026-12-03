"""Library ingestion: store judgments/acts with provenance and versions, embeddings, mapping
imports, the background-run wrapper. Never logs document text."""

from __future__ import annotations

import csv
import io
import logging
import threading

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from apps.core.models import Court

from . import acts as act_parser
from . import embeddings, sources, text
from .models import Act, IngestRun, Judgment, JudgmentParagraph, Section, SectionMapping, Source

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


def store_judgment(rec: sources.JudgmentRecord, run: IngestRun | None = None) -> str:
    """Insert or update one judgment. Returns "added", "updated" or "skipped"."""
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
        ):  # fmt: skip
            setattr(j, name, getattr(rec, name))
        j.case_name = (rec.case_name or rec.case_number or rec.source_key)[:500]
        j.licence = src.licence
        j.retrieved_at = timezone.now()
        j.content_hash = digest
        j.page_count = len(pages)
        j.text_status = Judgment.TextStatus.OK if paras else Judgment.TextStatus.NEEDS_OCR
        j.court = _court_for(rec)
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


def store_act(code: str, pdf: bytes, url: str, run: IngestRun | None = None) -> tuple[str, list[str]]:
    """Parse an India Code PDF and store/replace the act. Returns (result, missing section numbers)."""
    info = sources.ACTS.get(code)
    if not info:
        raise IngestError(f"Unknown act code {code!r}.")
    parsed = act_parser.parse_act(text.pdf_pages(pdf))
    if not parsed.sections:
        raise IngestError("No sections could be read from this PDF (is it the India Code text?).")
    digest = text.content_hash("\n".join(f"{s.number}|{s.heading}|{s.text}" for s in parsed.sections))
    src = source("india-code")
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
        act.licence = src.licence
        act.retrieved_at = timezone.now()
        act.content_hash = digest
        act.short_title = info["short_title"]
        act.year = info["year"]
        act.status = info.get("status", Act.Status.IN_FORCE)
        act.status_note = info.get("status_note", "")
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


def embed_pending(batch: int = 64, limit: int | None = None) -> int:
    """Embed paragraphs and sections that have no vector yet. Returns how many were embedded."""
    done = 0
    pg = _pg_vector_column()
    for model, table in ((JudgmentParagraph, "library_judgmentparagraph"), (Section, "library_section")):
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
            if run.source.code == "sc-open-data":
                records = sources.supreme_court(int(p["year"]), int(p.get("limit", 100)))
            else:
                records = sources.high_court(int(p["year"]), p["court"], p["bench"], int(p.get("limit", 100)))
            for n, rec in enumerate(records, start=1):
                try:
                    counts[store_judgment(rec, run)] += 1
                except Exception as exc:  # noqa: BLE001 - one bad PDF must not stop the import
                    counts["failed"] += 1
                    log.warning("judgment %s failed: %s", rec.source_key, type(exc).__name__)
                if n % 25 == 0:
                    IngestRun.objects.filter(pk=run_id).update(**counts)
            if p.get("embed", True):
                embed_pending()
        elif run.kind == IngestRun.Kind.ACT:
            pdf = sources.download(p["url"]) if not p.get("pdf_path") else open(p["pdf_path"], "rb").read()  # noqa: SIM115
            result, missing = store_act(p["code"], pdf, p["url"], run)
            counts[result] += 1
            if missing:
                message = f"Sections not found in the PDF: {', '.join(missing[:40])}"
            embed_pending()
        elif run.kind == IngestRun.Kind.EMBEDDINGS:
            counts["added"] = embed_pending()
        status = IngestRun.Status.DONE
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


def start_run(kind: str, source_code: str, params: dict, user=None) -> IngestRun:
    run = IngestRun.objects.create(kind=kind, source=source(source_code), params=params, requested_by=user)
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
