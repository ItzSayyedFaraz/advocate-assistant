"""Phase 7 - research library: ingestion with provenance, parsers, search, saved items,
digests, permissions. Synthetic data only (made-up parties, courts' real names)."""

from __future__ import annotations

import datetime as dt
import io
import json
import logging
import tarfile

import pytest
from django.core import mail
from django.utils import timezone

from apps.accounts.models import AccountType
from apps.library import acts, embeddings, services, sources, tasks, text
from apps.library.models import (
    Act,
    Bookmark,
    IngestRun,
    Judgment,
    JudgmentParagraph,
    Section,
    SectionMapping,
)
from apps.notifications.models import Notification

from .conftest import client_for, make_user

pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------- synthetic files


def mini_pdf(*pages: list[str]) -> bytes:
    """A tiny valid PDF; each page is a list of text lines (Helvetica, extractable by pypdf)."""
    objects: list[bytes] = []
    kids = []
    font_id = 3
    page_ids = []
    for i, _ in enumerate(pages):
        page_ids.append(4 + i * 2)
    for i, lines in enumerate(pages):
        esc = [ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for ln in lines]
        stream = "BT /F1 10 Tf 40 800 Td 13 TL " + " ".join(f"({ln}) '" for ln in esc) + " ET"
        content_id = page_ids[i] + 1
        kids.append(f"{page_ids[i]} 0 R")
        objects.append(
            (
                page_ids[i],
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {content_id} 0 R "
                f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode(),
            )
        )
        data = stream.encode("latin-1")
        objects.append((content_id, b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"))
    objects.append((1, b"<< /Type /Catalog /Pages 2 0 R >>"))
    objects.append((2, f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>".encode()))
    objects.append((3, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"))
    objects.sort()
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = {}
    for num, body in objects:
        offsets[num] = out.tell()
        out.write(b"%d 0 obj\n" % num + body + b"\nendobj\n")
    xref = out.tell()
    size = max(offsets) + 1
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % size)
    for n in range(1, size):
        out.write(b"%010d 00000 n \n" % offsets[n])
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (size, xref))
    return out.getvalue()


def judgment_pdf(subject: str, extra: str = "") -> bytes:
    return mini_pdf(
        [
            "IN THE SUPREME COURT OF INDIA",
            "CIVIL APPEAL NO. 1 OF 2023",
            "1. The appellant Asha Demo challenges the order of eviction.",
            f"2. The question is whether the {subject} was proved before the Tribunal.",
            "Page 1 of 2",
        ],
        [
            "3. We have heard counsel. The tenancy was admitted by both sides.",
            f"4. The appeal is allowed. {extra}",
        ],
    )


def sc_meta(stem: str, name: str, nc: str, date: str, judges: str) -> bytes:
    raw = (
        f"<button aria-label=\"{name} pdf\"><font size='4'> <strong>{name}</strong>- <span class='escrText'>"
        f"[2023] 1 S.C.R. 1</span><span class='ncDisplay'>{nc}</span></button></font><br><strong>Coram : "
        f'{judges}<sup class="tooltip-sup">*</sup></strong><br> headnote text not stored<br><strong>'
        f"<span> Decision Date :</span><font color='green'> {date}</font><span> | Case No :</span>"
        f"<font color='green'> CIVIL APPEAL No. 1/2023</font><span> | Disposal Nature :</span>"
        f"<font color='green'> Appeal(s) allowed</font></strong>"
    )
    return json.dumps({"raw_html": raw, "path": stem}).encode()


def hc_meta(stem: str) -> bytes:
    raw = (
        "<button><font size='3'>WP/12/2024 of RAVI DEMO Vs STATE OF MAHARASHTRA</button></font><br>"
        "<strong>Judge : HON'BLE SHRI JUSTICE A. B. EXAMPLE</strong><br> snippet<br><strong>"
        "<span> CNR :</span><font color='green'> HCBM000000012024</font><span> | Decision Date :</span>"
        "<font color='green'> 04-03-2024</font><span> | Disposal Nature :</span>"
        "<font color='green'> Disposed Off</font></strong>"
    )
    return json.dumps({"court_code": "27~1", "court_name": "Bombay High Court", "raw_html": raw}).encode()


def tar_bytes(files: dict[str, bytes], gz: bool = False) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz" if gz else "w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


@pytest.fixture
def fake_bucket(monkeypatch):
    """Serve synthetic dataset files instead of the real S3 buckets."""
    files: dict[str, bytes] = {}
    calls: list[str] = []

    def fake_open(url, timeout=120):
        calls.append(url)
        if url not in files:
            raise OSError("404")
        return io.BytesIO(files[url])

    monkeypatch.setattr(sources, "http_open", fake_open)
    return files, calls


def sc_dataset(files, year=2023, subject="tenancy", extra=""):
    meta_base = f"{sources.SC_BUCKET}/metadata/tar/year={year}"
    data_base = f"{sources.SC_BUCKET}/data/tar/year={year}/english"
    files[f"{meta_base}/metadata.tar"] = tar_bytes({
        "2023_1_1_10.json": sc_meta("2023_1_1_10", "ASHA DEMO versus RAMESH SAMPLE", "2023INSC900", "05-07-2023",
                                    "A. JUSTICE ONE, B. JUSTICE TWO"),
        "2023_1_11_20.json": sc_meta("2023_1_11_20", "STATE OF NOWHERE versus K. EXAMPLE", "2023INSC901",
                                     "10-08-2023", "C. JUSTICE THREE"),
    })  # fmt: skip
    files[f"{data_base}/english.index.json"] = json.dumps({"parts": [{"name": "english.tar"}]}).encode()
    files[f"{data_base}/english.tar"] = tar_bytes({
        "2023_1_1_10_EN.pdf": judgment_pdf(subject, extra),
        "2023_1_11_20_EN.pdf": judgment_pdf("anticipatory bail", "Bail granted."),
        "2023_9_99_99_EN.pdf": judgment_pdf("no metadata"),  # skipped: no court metadata
    })  # fmt: skip


@pytest.fixture
def advocate():
    return make_user("lib.adv@example.test")


@pytest.fixture
def api(advocate):
    return client_for(advocate)


def import_sc(files, limit=10):
    sc_dataset(files)
    run = services.start_run(IngestRun.Kind.JUDGMENTS, "sc-open-data", {"year": 2023, "limit": limit})
    services.run_ingest(run.pk)
    run.refresh_from_db()
    return run


# ---------------------------------------------------------------- parsers


def test_paragraph_split_keeps_printed_numbers_and_drops_page_numbers():
    paras = text.split_paragraphs(
        ["HEADER LINE\n1. First para\ncontinues here.\nPage 1 of 2", "2. Second para.\n12\n3. Third."]
    )
    assert [(p.label, p.page) for p in paras] == [("", 1), ("1", 1), ("2", 2), ("3", 2)]
    assert paras[1].text == "First para continues here."
    plain = text.split_paragraphs(["No numbers here at all. " * 80])
    assert len(plain) >= 1 and all(p.label == "" for p in plain)


ACT_PAGES = [
    "THE DEMO ACT, 2023\n[As on the 1st January, 2025]\nARRANGEMENT OF SECTIONS\nCHAPTER I\nPRELIMINARY\n"
    "1. Short title and commencement.\n2. Definitions.\nCHAPTER II\nOFFENCES\n3. Punishment for demo offence.\n"
    "4. Power to make rules.",
    "THE DEMO ACT, 2023\nACT NO. 99 OF 2023\nBE it enacted by Parliament as follows:--\nCHAPTER I\nPRELIMINARY\n"
    "1. Short title and commencement.--(1) This Act may be called the Demo Act, 2023.\n"
    "(2) It shall come into force on such date1 as notified.\n"
    "2. Definitions.--In this Act, demo means a made-up thing.\n"
    "1. 1st day of July, 2024, vide notification No. X, see Gazette of India,\nExtraordinary, Part II.",
    "CHAPTER II\nOFFENCES\n3. Punishment for demo offence.--Whoever commits a demo offence shall be punished "
    "with fine.\nSTATEMENT OF OBJECTS AND REASONS\nThis text is not part of the act.",
]


def test_act_parser_reads_sections_drops_footnotes_and_reports_missing():
    parsed = acts.parse_act(ACT_PAGES)
    assert parsed.text_as_on == "1st January, 2025"
    assert parsed.act_number == "99 of 2023"
    assert [s.number for s in parsed.sections] == ["1", "2", "3"]
    assert parsed.missing == ["4"]  # never invented
    s2 = parsed.sections[1]
    assert s2.heading == "Definitions" and "made-up thing" in s2.text
    assert "Gazette" not in s2.text and "Extraordinary" not in s2.text  # footnote dropped
    s3 = parsed.sections[2]
    assert s3.chapter.startswith("CHAPTER II") and "OBJECTS AND REASONS" not in s3.text


def test_metadata_parsers():
    sc = sources.parse_sc_metadata(json.loads(sc_meta("x", "A versus B", "2023INSC1", "01-02-2023", "P, Q")))
    assert sc["case_name"] == "A versus B" and sc["neutral_citation"] == "2023INSC1"
    assert sc["reported_citation"] == "[2023] 1 S.C.R. 1" and sc["judges"] == ["P", "Q"]
    assert sc["decision_date"] == dt.date(2023, 2, 1) and sc["disposal"] == "Appeal(s) allowed"
    assert "headnote" not in json.dumps(sc, default=str)  # headnotes are not stored
    hc = sources.parse_hc_metadata(json.loads(hc_meta("x")))
    assert hc["case_number"] == "WP/12/2024" and hc["case_name"] == "RAVI DEMO Vs STATE OF MAHARASHTRA"
    assert hc["judges"] == ["JUSTICE A. B. EXAMPLE"] and hc["cnr"] == "HCBM000000012024"


# ---------------------------------------------------------------- ingestion


def test_supreme_court_import_streams_tar_stores_provenance_and_versions(fake_bucket):
    files, calls = fake_bucket
    run = import_sc(files)
    assert (run.status, run.added, run.failed) == ("done", 2, 0)
    j = Judgment.objects.get(neutral_citation="2023INSC900")
    assert j.case_name == "ASHA DEMO versus RAMESH SAMPLE"
    assert j.court.code == "supreme-court" and j.decision_date == dt.date(2023, 7, 5)
    assert j.source.code == "sc-open-data" and j.licence == "CC-BY-4.0" and j.version == 1
    assert j.source_url.endswith("/data/pdf/year=2023/english/2023_1_1_10_EN.pdf")
    assert j.retrieved_at and j.content_hash and j.ingest_run_id == run.pk
    paras = list(j.paragraphs.values_list("number", "label", "page"))
    assert paras[:2] == [(1, "", 1), (2, "1", 1)] and paras[-1] == (5, "4", 2)
    assert all(p.embedding for p in j.paragraphs.all())  # embedded after import
    assert not Judgment.objects.filter(source_key__contains="2023_9_99_99").exists()

    # same data again -> skipped; changed text -> new version, paragraphs replaced
    run2 = import_sc(files)
    assert (run2.added, run2.skipped) == (0, 2)
    sc_dataset(files, extra="Costs of Rs. 5000.")
    run3 = services.start_run(IngestRun.Kind.JUDGMENTS, "sc-open-data", {"year": 2023})
    services.run_ingest(run3.pk)
    j.refresh_from_db()
    assert j.version == 2 and "Costs" in j.paragraphs.last().text


def test_import_limit_and_failed_pdf_do_not_leak_text(fake_bucket, caplog):
    files, _ = fake_bucket
    sc_dataset(files)
    run = import_sc(files, limit=1)
    assert run.added == 1
    files[f"{sources.SC_BUCKET}/data/tar/year=2023/english/english.tar"] = tar_bytes(
        {"2023_1_11_20_EN.pdf": b"%PDF-1.4 broken SECRET-CASE-TEXT"}
    )
    with caplog.at_level(logging.INFO):
        run2 = services.start_run(IngestRun.Kind.JUDGMENTS, "sc-open-data", {"year": 2023})
        services.run_ingest(run2.pk)
    run2.refresh_from_db()
    assert run2.status == "done"
    assert "SECRET-CASE-TEXT" not in caplog.text


def test_high_court_import(fake_bucket):
    files, _ = fake_bucket
    base = "year=2024/court=27_1/bench=hcaurdb"
    files[f"{sources.HC_BUCKET}/metadata/tar/{base}/metadata.tar.gz"] = tar_bytes(
        {"HCBM000000012024_1_2024-03-04.json": hc_meta("x")}, gz=True
    )
    files[f"{sources.HC_BUCKET}/data/tar/{base}/data.tar"] = tar_bytes(
        {"HCBM000000012024_1_2024-03-04.pdf": judgment_pdf("demolition notice")}
    )
    run = services.start_run(
        IngestRun.Kind.JUDGMENTS, "hc-open-data", {"year": 2024, "court": "27_1", "bench": "hcaurdb"}
    )
    services.run_ingest(run.pk)
    j = Judgment.objects.get()
    assert (j.court_level, j.court_name, j.court.code) == (
        "high",
        "Bombay High Court",
        "bombay-hc-aurangabad",
    )
    assert j.cnr == "HCBM000000012024" and j.case_number == "WP/12/2024"
    assert j.source.attribution.startswith("High Court judgments from the Indian High Court")


def test_act_import_keeps_sections_on_update_and_reports_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(text, "pdf_pages", lambda data: ACT_PAGES)
    monkeypatch.setitem(sources.ACTS, "demo", {"short_title": "The Demo Act, 2023", "year": 2023})
    pdf = tmp_path / "demo.pdf"
    pdf.write_bytes(b"%PDF synthetic")
    params = {"code": "demo", "url": "https://www.indiacode.nic.in/demo", "pdf_path": str(pdf)}
    run = services.start_run(IngestRun.Kind.ACT, "india-code", params)
    services.run_ingest(run.pk)
    run.refresh_from_db()
    assert run.added == 1 and "4" in run.message
    act = Act.objects.get(code="demo")
    assert (act.text_as_on, act.act_number, act.sections.count()) == ("1st January, 2025", "99 of 2023", 3)
    assert act.source.code == "india-code" and act.source_url == "https://www.indiacode.nic.in/demo"
    s1 = act.sections.get(number="1")
    bookmark = Bookmark.objects.create(owner=make_user("bm@example.test"), section=s1)
    changed = [*ACT_PAGES]
    changed[1] = changed[1].replace("made-up thing", "made-up thing, amended")
    monkeypatch.setattr(text, "pdf_pages", lambda data: changed)
    run2 = services.start_run(IngestRun.Kind.ACT, "india-code", params)
    services.run_ingest(run2.pk)
    act.refresh_from_db()
    assert act.version == 2 and Bookmark.objects.filter(pk=bookmark.pk, section=s1).exists()
    assert "amended" in act.sections.get(number="2").text


def make_act(code, title, numbers, status="in_force"):
    src = services.source("india-code")
    act = Act.objects.create(
        code=code, short_title=title, year=2023, status=status, source=src, source_key=code,
        source_url=f"https://www.indiacode.nic.in/{code}", licence=src.licence, retrieved_at=timezone.now(),
        content_hash="x",
    )  # fmt: skip
    for i, (num, heading, body) in enumerate(numbers, start=1):
        Section.objects.create(act=act, number=num, order=i, heading=heading, text=body)
    return act


@pytest.fixture
def codes():
    ipc = make_act("ipc", "The Indian Penal Code, 1860", [
        ("302", "Punishment for murder", "Whoever commits murder shall be punished with death."),
        ("379", "Punishment for theft", "Whoever commits theft shall be punished."),
        ("498A", "Cruelty by husband", "Whoever being the husband subjects a woman to cruelty."),
    ], status="repealed")  # fmt: skip
    bns = make_act("bns", "The Bharatiya Nyaya Sanhita, 2023", [
        ("85", "Cruelty by husband", "Whoever being the husband subjects a woman to cruelty."),
        ("86", "Cruelty defined", "Cruelty means wilful conduct."),
        ("103", "Punishment for murder", "Whoever commits murder shall be punished with death."),
        ("303", "Theft", "Whoever commits theft shall be punished; community service for first offence."),
    ])  # fmt: skip
    return ipc, bns


def test_mapping_import_is_many_to_many_with_source_and_never_creates_sections(codes):
    csv_text = (
        "old_act,old_section,new_act,new_section,relation,note\n"
        "ipc,302,bns,103,same,\n"
        "ipc,498A,bns,85,part,\n"
        "ipc,498A,bns,86,part,explanation moved\n"
        "ipc,379,bns,303,modified,community service added\n"
        "ipc,999,bns,1,same,\n"
    )
    with pytest.raises(services.IngestError):
        services.import_mapping(csv_text, "  ")
    result = services.import_mapping(csv_text, "Synthetic test table", "https://example.test/table")
    assert result["added"] == 4 and any("ipc section 999" in p for p in result["problems"])
    assert not Section.objects.filter(number="999").exists()
    assert SectionMapping.objects.filter(old_section__number="498A").count() == 2
    assert services.import_mapping(csv_text, "Synthetic test table")["added"] == 0  # idempotent


# ---------------------------------------------------------------- API: search, read, save


def test_library_is_for_advocates_and_staff_only(api):
    client = client_for(make_user("lib.client@example.test", account_type=AccountType.CLIENT))
    assert client.get("/api/v1/library/search/").status_code == 403
    from rest_framework.test import APIClient

    assert APIClient().get("/api/v1/library/acts/").status_code in (401, 403)
    staff = client_for(make_user("lib.staff@example.test", account_type=AccountType.STAFF))
    assert staff.get("/api/v1/library/acts/").status_code == 200
    assert api.get("/api/v1/library/ingest-runs/").status_code == 403
    admin = client_for(make_user("lib.admin@example.test", account_type=AccountType.ADMIN))
    assert admin.get("/api/v1/library/ingest-runs/").status_code == 200


def test_judgment_search_modes_and_filters(api, fake_bucket):
    files, _ = fake_bucket
    import_sc(files)
    r = api.get("/api/v1/library/search/", {"q": "tenancy admitted"}).json()
    assert r["count"] == 2  # both synthetic judgments mention the admitted tenancy
    r = api.get("/api/v1/library/search/", {"q": "anticipatory bail"}).json()
    assert [x["neutral_citation"] for x in r["results"]] == ["2023INSC901"]
    hit = r["results"][0]
    assert hit["paragraph"]["label"] == "2" and "anticipatory bail" in hit["snippet"]
    assert hit["decision_date"] == "2023-08-10" and hit["added_at"]
    # exact phrase vs all words
    assert (
        api.get("/api/v1/library/search/", {"q": "bail anticipatory", "mode": "phrase"}).json()["count"] == 0
    )
    assert api.get("/api/v1/library/search/", {"q": "bail anticipatory"}).json()["count"] == 1
    # case name, citation, judge, dates, court level
    assert api.get("/api/v1/library/search/", {"case_name": "asha demo"}).json()["count"] == 1
    assert api.get("/api/v1/library/search/", {"citation": "2023INSC900"}).json()["count"] == 1
    j = Judgment.objects.get(neutral_citation="2023INSC900")
    j.neutral_citation = "2023 INSC 900"  # as the source prints it
    j.save()
    for typed in ("2023INSC900", "2023 INSC 900", "2023 INSC900"):
        assert api.get("/api/v1/library/search/", {"citation": typed}).json()["count"] == 1, typed
    # both synthetic judgments carry the reported citation "[2023] 1 S.C.R. 1"
    assert api.get("/api/v1/library/search/", {"citation": "[2023]1 S.C.R.1"}).json()["count"] == 2
    assert api.get("/api/v1/library/search/", {"judge": "justice three"}).json()["count"] == 1
    assert api.get("/api/v1/library/search/", {"from": "2023-08-01"}).json()["count"] == 1
    assert api.get("/api/v1/library/search/", {"court_level": "high"}).json()["count"] == 0
    assert api.get("/api/v1/library/search/", {"from": "not-a-date"}).status_code == 400
    # semantic (offline hashing engine) ranks the bail judgment first
    r = api.get("/api/v1/library/search/", {"q": "bail granted to accused", "mode": "semantic"}).json()
    assert r["results"][0]["neutral_citation"] == "2023INSC901" and r["results"][0]["score"] > 0


def test_read_judgment_with_paragraphs_and_attribution(api, fake_bucket):
    files, _ = fake_bucket
    import_sc(files)
    j = Judgment.objects.get(neutral_citation="2023INSC900")
    r = api.get(f"/api/v1/library/judgments/{j.public_id}/").json()
    assert r["source"]["licence"] == "CC-BY-4.0" and "CC-BY-4.0" in r["source"]["attribution"]
    assert r["decision_date"] == "2023-07-05" and r["added_at"] and r["version"] == 1
    assert [p["number"] for p in r["paragraphs"]] == [1, 2, 3, 4, 5]
    assert r["paragraphs"][1]["label"] == "1"


def test_acts_sections_and_old_new_mapping(api, codes):
    services.import_mapping(
        "old_act,old_section,new_act,new_section,relation,note\nipc,498A,bns,85,part,\nipc,498A,bns,86,part,\n",
        "Synthetic test table",
    )
    acts_list = api.get("/api/v1/library/acts/").json()
    assert {a["code"]: a["sections"] for a in acts_list} == {"bns": 4, "ipc": 3}
    act = api.get("/api/v1/library/acts/bns/").json()
    assert [s["number"] for s in act["sections"]] == ["85", "86", "103", "303"]
    old = api.get("/api/v1/library/acts/ipc/sections/498a/").json()
    assert old["act"]["status"] == "repealed"
    assert [m["section"]["number"] for m in old["new_equivalents"]] == ["85", "86"]
    assert old["new_equivalents"][0]["source_name"] == "Synthetic test table"
    new = api.get("/api/v1/library/acts/bns/sections/85/").json()
    assert new["old_equivalents"][0]["section"]["number"] == "498A"
    assert (new["previous"], new["next"]) == (None, "86")
    r = api.get("/api/v1/library/search/", {"type": "acts", "q": "community service"}).json()
    assert [x["number"] for x in r["results"]] == ["303"]
    r = api.get("/api/v1/library/search/", {"type": "acts", "act": "ipc", "section": "302"}).json()
    assert r["results"][0]["heading"] == "Punishment for murder"
    assert api.get("/api/v1/library/acts/bns/sections/999/").status_code == 404


def test_folders_bookmarks_highlights_notes_are_private(api, advocate, fake_bucket, codes):
    files, _ = fake_bucket
    import_sc(files)
    j = Judgment.objects.get(neutral_citation="2023INSC900")
    folder = api.post("/api/v1/library/folders/", {"name": "Tenancy"}, format="json").json()
    assert api.post("/api/v1/library/folders/", {"name": "tenancy"}, format="json").status_code == 400
    b = api.post(
        "/api/v1/library/bookmarks/",
        {"judgment": str(j.public_id), "paragraph": 4, "folder": folder["public_id"], "note": "Key para"},
        format="json",
    )
    assert b.status_code == 201
    bm = b.json()
    assert bm["paragraph"]["number"] == 4 and bm["folder"]["name"] == "Tenancy"
    s = api.post("/api/v1/library/bookmarks/", {"act": "bns", "section": "103"}, format="json").json()
    assert s["type"] == "section" and s["section"]["number"] == "103"
    assert api.post("/api/v1/library/bookmarks/", {"note": "x"}, format="json").status_code == 400
    listed = api.get("/api/v1/library/bookmarks/", {"folder": folder["public_id"]}).json()
    assert [x["note"] for x in listed] == ["Key para"]
    detail = api.get(f"/api/v1/library/judgments/{j.public_id}/").json()
    assert detail["bookmarks"][0]["paragraph"]["number"] == 4

    other = client_for(make_user("lib.other@example.test"))
    assert other.get("/api/v1/library/bookmarks/").json() == []
    assert (
        other.patch(f"/api/v1/library/bookmarks/{bm['public_id']}/", {"note": "x"}, format="json").status_code
        == 404
    )
    assert other.delete(f"/api/v1/library/bookmarks/{bm['public_id']}/").status_code == 404
    assert other.delete(f"/api/v1/library/folders/{folder['public_id']}/").status_code == 404
    assert other.get(f"/api/v1/library/judgments/{j.public_id}/").json()["bookmarks"] == []
    # cannot file into someone else's folder
    theirs = other.post("/api/v1/library/folders/", {"name": "Mine"}, format="json").json()
    r = api.patch(
        f"/api/v1/library/bookmarks/{bm['public_id']}/", {"folder": theirs["public_id"]}, format="json"
    )
    assert r.status_code == 404
    # deleting a folder keeps its bookmarks
    assert api.delete(f"/api/v1/library/folders/{folder['public_id']}/").status_code == 204
    assert Bookmark.objects.get(public_id=bm["public_id"]).folder is None


def test_follow_topics_and_digest(api, advocate, fake_bucket):
    r = api.post(
        "/api/v1/library/follows/", {"query": "anticipatory bail", "frequency": "weekly"}, format="json"
    )
    assert r.status_code == 201
    assert api.post("/api/v1/library/follows/", {"query": "  !! "}, format="json").status_code == 400
    other = client_for(make_user("lib.other2@example.test"))
    assert other.delete(f"/api/v1/library/follows/{r.json()['public_id']}/").status_code == 404

    now = timezone.now()
    assert tasks.send_digests("weekly", now=now) == 0  # nothing new yet - no empty digests
    files, _ = fake_bucket
    import_sc(files)
    later = now + dt.timedelta(days=7)
    mail.outbox.clear()
    assert tasks.send_digests("weekly", now=later) == 1
    note = Notification.objects.get(user=advocate, kind="library_digest")
    assert "2023INSC901" in note.body and "judgment dated 10-08-2023" in note.body and "added" in note.body
    assert note.link.startswith("/app/research?q=anticipatory+bail")
    assert len(mail.outbox) == 1
    assert tasks.send_digests("weekly", now=later) == 0  # already sent; nothing new
    assert tasks.send_digests("monthly", now=later) == 0  # this topic is weekly


def test_embeddings_adapter(monkeypatch):
    from apps.ai_assistant import providers
    from apps.ai_assistant.models import AISettings

    a, b = embeddings.embed(["bail granted", "bail granted"])
    assert a.shape == (embeddings.HASHING_DIMS,) and abs(float(a @ a) - 1) < 1e-5 and float(a @ b) > 0.999
    cfg = AISettings.current()
    cfg.embeddings_engine = "ollama"
    cfg.save()

    def boom(*args, **kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr(providers.urllib.request, "urlopen", boom)
    with pytest.raises(embeddings.EmbeddingError):
        embeddings.embed(["x"])
    assert embeddings.model_name() == "ollama:bge-m3"


def test_needs_ocr_when_pdf_has_no_text(fake_bucket):
    files, _ = fake_bucket
    sc_dataset(files)
    files[f"{sources.SC_BUCKET}/data/tar/year=2023/english/english.tar"] = tar_bytes(
        {"2023_1_1_10_EN.pdf": mini_pdf([])}
    )
    run = services.start_run(IngestRun.Kind.JUDGMENTS, "sc-open-data", {"year": 2023})
    services.run_ingest(run.pk)
    j = Judgment.objects.get()
    assert j.text_status == "needs_ocr" and not JudgmentParagraph.objects.exists()


def test_management_command_imports_and_refuses_unconfirmed_act_urls(fake_bucket, codes, tmp_path):
    from django.core.management import CommandError, call_command

    files, _ = fake_bucket
    sc_dataset(files)
    out = io.StringIO()
    call_command(
        "library_ingest", "judgments", "--source", "sc", "--year", "2023", "--limit", "5", stdout=out
    )
    assert out.getvalue().startswith("done: added 2")
    with pytest.raises(CommandError, match="--bench"):
        call_command("library_ingest", "judgments", "--source", "hc", "--year", "2024")
    with pytest.raises(CommandError, match="No confirmed India Code URL"):
        call_command("library_ingest", "act", "--code", "ipc")  # never guesses a URL
    csv_file = tmp_path / "map.csv"
    csv_file.write_text(
        "old_act,old_section,new_act,new_section,relation,note\nipc,302,bns,103,same,\n", encoding="utf-8"
    )
    out = io.StringIO()
    call_command(
        "library_ingest", "mapping", "--csv", str(csv_file), "--source-name", "Synthetic", stdout=out
    )
    assert "added 1" in out.getvalue()
    out = io.StringIO()
    call_command("library_ingest", "embed", stdout=out)
    assert out.getvalue().startswith("done")


def test_network_drop_keeps_imported_judgments_and_says_how_to_resume(fake_bucket, monkeypatch):
    files, _ = fake_bucket
    sc_dataset(files)
    real = sources._stream_tar

    def dropping(url):
        for i, item in enumerate(real(url)):
            if url.endswith("english.tar") and i == 1:
                raise TimeoutError("read timed out")
            yield item

    monkeypatch.setattr(sources, "_stream_tar", dropping)
    run = services.start_run(IngestRun.Kind.JUDGMENTS, "sc-open-data", {"year": 2023})
    services.run_ingest(run.pk)
    run.refresh_from_db()
    assert run.status == "failed" and Judgment.objects.count() == 1
    assert "after 1 judgments; they are kept" in run.message and "Run the same import again" in run.message
    assert JudgmentParagraph.objects.filter(embedding__isnull=True).count() == 0


def test_act_search_puts_sections_named_after_the_words_first(api):
    make_act("demo2", "The Demo Act, 2023", [
        ("2", "Definitions", "In this Act, cheating has the meaning given in section 9."),
        ("9", "Cheating", "Whoever deceives any person is said to cheat."),
    ])  # fmt: skip
    r = api.get("/api/v1/library/search/", {"type": "acts", "q": "cheating"}).json()
    assert [x["number"] for x in r["results"]] == ["9", "2"]
