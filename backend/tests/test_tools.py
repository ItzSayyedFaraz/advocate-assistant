"""PDF & document tools, OCR, Word <-> PDF, saving results, and access rules (Phase 5)."""

import io
import json
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from pypdf import PdfReader, PdfWriter

from apps.audit.models import AuditEvent
from apps.chambers.permissions import normalise
from apps.core.storage import get_storage
from apps.documents.models import DocumentVersion
from apps.utilities import convert, ocr, pdfops
from apps.utilities.models import ToolJob

from .conftest import client_for, make_case, make_client

HAS_TESSERACT = ocr.get_engine().available() and {"eng", "mar"} <= ocr.get_engine().languages()


def blank_pdf(*widths: int) -> bytes:
    """One blank page per width - widths tell the pages apart after reordering."""
    writer = PdfWriter()
    for w in widths:
        writer.add_blank_page(width=w, height=400)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def widths(data: bytes) -> list[int]:
    return [round(float(p.mediabox.width)) for p in PdfReader(io.BytesIO(data)).pages]


def text_pdf(*paragraphs: str) -> bytes:
    from apps.drafting import render

    doc = {
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": t}]} for t in paragraphs],
    }
    setup = dict(render.DEFAULT_SETUP, font_size=16, page_numbers=False)
    return render.to_pdf(doc, setup, title="t")


def scanned(data: bytes) -> bytes:
    """Turn a PDF into an image-only 'scan' (no text layer)."""
    import pypdfium2 as pdfium

    pages = [
        p.render(scale=300 / 72, grayscale=True).to_pil().convert("RGB") for p in pdfium.PdfDocument(data)
    ]
    buf = io.BytesIO()
    pages[0].save(buf, "PDF", save_all=True, append_images=pages[1:], resolution=300)
    return buf.getvalue()


def image_bytes(fmt: str, size=(400, 300), mode="RGB") -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new(mode, size, (200, 30, 30, 128) if mode == "RGBA" else (200, 30, 30)).save(buf, fmt)
    return buf.getvalue()


def up(name: str, data: bytes):
    return SimpleUploadedFile(name, data, content_type="application/octet-stream")


@pytest.fixture
def case(world):
    c = make_case(world["chamber_a"], title="Patil vs. Joshi", client=make_client(world["chamber_a"]))
    c.assigned_members.add(world["m_junior_a"])
    return c


@pytest.fixture
def run_jobs(django_capture_on_commit_callbacks):
    """Jobs start after commit; run those callbacks (the test runner is 'inline')."""

    def start(api, tool, files=(), versions=(), params=None, order=None):
        data = {"tool": tool, "params": json.dumps(params or {})}
        if files:
            data["files"] = [up(n, d) for n, d in files]
        if versions:
            data["versions"] = ",".join(str(v) for v in versions)
        if order is not None:
            data["order"] = json.dumps(order)
        with django_capture_on_commit_callbacks(execute=True):
            r = api.post("/api/v1/tools/jobs/", data, format="multipart")
        return r

    return start


def output(api, job_id) -> bytes:
    link = api.get(f"/api/v1/tools/jobs/{job_id}/link/").json()["url"]
    r = api.get(link)
    assert r.status_code == 200
    return b"".join(r.streaming_content)


def finished(api, r) -> dict:
    assert r.status_code == 201, r.json()
    job = api.get(f"/api/v1/tools/jobs/{r.json()['public_id']}/").json()
    assert job["status"] == "done", job
    assert job["progress"] == 100
    return job


# --- page ranges ---------------------------------------------------------------------------
def test_parse_pages():
    assert pdfops.parse_pages("1-3, 5, 8-", 9) == [1, 2, 3, 5, 8, 9]
    assert pdfops.parse_pages("", 3) == [1, 2, 3]
    assert pdfops.parse_pages("3,1,2", 3) == [3, 1, 2]
    for bad, code in (
        ("0", "pages_out_of_range"),
        ("4", "pages_out_of_range"),
        ("a-b", "bad_pages"),
        ("1,1", "bad_pages"),
        ("3-1", "pages_out_of_range"),
    ):
        with pytest.raises(pdfops.ToolError) as err:
            pdfops.parse_pages(bad, 3)
        assert err.value.code == code
    assert pdfops.parse_groups("1-2; 3", 3) == [[1, 2], [3]]


# --- page tools ----------------------------------------------------------------------------
def test_merge_split_extract_reorder_rotate(world, run_jobs):
    api = client_for(world["junior_a"])
    merged = finished(
        api,
        run_jobs(
            api,
            "merge",
            files=[("b.pdf", blank_pdf(200, 210)), ("a.pdf", blank_pdf(100))],
            order=["file:1", "file:0"],
        ),
    )
    assert widths(output(api, merged["public_id"])) == [100, 200, 210]
    assert merged["result_name"] == "a (merged).pdf" and merged["result_pages"] == 3

    src = blank_pdf(100, 200, 300, 400)
    job = finished(
        api, run_jobs(api, "split", files=[("bundle.pdf", src)], params={"mode": "ranges", "pages": "1-2; 4"})
    )
    with zipfile.ZipFile(io.BytesIO(output(api, job["public_id"]))) as zf:
        parts = {n: widths(zf.read(n)) for n in zf.namelist()}
    assert parts == {"bundle - pages 1-2.pdf": [100, 200], "bundle - pages 4.pdf": [400]}
    each = finished(api, run_jobs(api, "split", files=[("bundle.pdf", src)]))
    assert len(zipfile.ZipFile(io.BytesIO(output(api, each["public_id"]))).namelist()) == 4

    ext = finished(api, run_jobs(api, "extract", files=[("bundle.pdf", src)], params={"pages": "4, 1"}))
    assert widths(output(api, ext["public_id"])) == [400, 100]

    re_ = finished(api, run_jobs(api, "reorder", files=[("bundle.pdf", src)], params={"order": "4,3,1,2"}))
    assert widths(output(api, re_["public_id"])) == [400, 300, 100, 200]
    bad = api.get(
        f"/api/v1/tools/jobs/{run_jobs(api, 'reorder', files=[('bundle.pdf', src)], params={'order': '1,2'}).json()['public_id']}/"
    ).json()
    assert bad["status"] == "failed" and bad["error_code"] == "order_incomplete"

    rot = finished(
        api, run_jobs(api, "rotate", files=[("bundle.pdf", src)], params={"pages": "2-3", "angle": 90})
    )
    pages = PdfReader(io.BytesIO(output(api, rot["public_id"]))).pages
    assert [p.rotation for p in pages] == [0, 90, 90, 0]


def test_images_to_pdf_and_compress(world, run_jobs):
    api = client_for(world["junior_a"])
    job = finished(
        api,
        run_jobs(
            api,
            "images_to_pdf",
            files=[("photo.jpg", image_bytes("JPEG")), ("stamp.png", image_bytes("PNG", mode="RGBA"))],
        ),
    )
    pages = PdfReader(io.BytesIO(output(api, job["public_id"]))).pages
    assert len(pages) == 2
    # A4 at 200 dpi; the landscape photo gets a landscape page
    assert round(float(pages[0].mediabox.width)) == 842 and round(float(pages[0].mediabox.height)) == 595

    from PIL import Image

    noisy = Image.effect_noise((2400, 2400), 90).convert("RGB")
    buf = io.BytesIO()
    noisy.save(buf, "PDF", resolution=150, quality=100)
    big = buf.getvalue()
    small = finished(api, run_jobs(api, "compress", files=[("scan.pdf", big)], params={"level": "strong"}))
    assert small["result_size"] < len(big) and small["warnings"][0]["code"] == "compressed"
    same = finished(api, run_jobs(api, "compress", files=[("blank.pdf", blank_pdf(100))]))
    assert same["warnings"] == [{"code": "not_smaller", "params": {}}]


def test_extract_text_warns_about_pages_without_text(world, run_jobs):
    api = client_for(world["junior_a"])
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(text_pdf("The plaintiff states as follows"))))
    writer.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    writer.write(buf)
    job = finished(api, run_jobs(api, "extract_text", files=[("plaint.pdf", buf.getvalue())]))
    text = output(api, job["public_id"]).decode("utf-8")
    assert "--- Page 1 ---" in text and "plaintiff states" in text
    assert job["result_mime"] == "text/plain"
    assert job["warnings"] == [{"code": "no_text_pages", "params": {"pages": "2"}}]


def test_bad_inputs(world, run_jobs):
    api = client_for(world["junior_a"])
    r = run_jobs(api, "merge", files=[("evil.pdf", b"MZ\x90\x00not a pdf"), ("a.pdf", blank_pdf(100))])
    assert r.status_code == 400 and r.json()["code"] == "file_type"
    r = run_jobs(api, "rotate", files=[("a.jpg", image_bytes("JPEG"))])
    assert r.status_code == 400 and r.json()["code"] == "file_type"
    r = run_jobs(
        api, "extract", files=[("a.pdf", blank_pdf(100)), ("b.pdf", blank_pdf(100))], params={"pages": "1"}
    )
    assert r.status_code == 400 and r.json()["code"] == "one_file"
    assert run_jobs(api, "extract", files=[("a.pdf", blank_pdf(100))]).status_code == 400  # pages required
    assert run_jobs(api, "nope", files=[("a.pdf", blank_pdf(100))]).status_code == 400

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(blank_pdf(100))))
    writer.encrypt("secret")
    buf = io.BytesIO()
    writer.write(buf)
    job = api.get(
        f"/api/v1/tools/jobs/{run_jobs(api, 'compress', files=[('locked.pdf', buf.getvalue())]).json()['public_id']}/"
    ).json()
    assert job["status"] == "failed" and job["error_code"] == "pdf_encrypted"
    broken = api.get(
        f"/api/v1/tools/jobs/{run_jobs(api, 'compress', files=[('broken.pdf', b'%PDF-1.4 garbage')]).json()['public_id']}/"
    ).json()
    assert broken["status"] == "failed" and broken["error_code"] == "pdf_unreadable"


def test_page_limit_and_active_job_limit(world, run_jobs, settings):
    api = client_for(world["junior_a"])
    settings.TOOL_MAX_PAGES = 3
    job = api.get(
        f"/api/v1/tools/jobs/{run_jobs(api, 'rotate', files=[('long.pdf', blank_pdf(1, 2, 3, 4))]).json()['public_id']}/"
    ).json()
    assert job["error_code"] == "too_many_pages"
    settings.TOOL_MAX_ACTIVE_JOBS = 1
    ToolJob.objects.create(owner=world["junior_a"], chamber=world["chamber_a"], tool="merge")  # still queued
    r = run_jobs(api, "rotate", files=[("a.pdf", blank_pdf(1))])
    assert r.status_code == 400 and r.json()["code"] == "too_many_jobs"


# --- OCR -----------------------------------------------------------------------------------
@pytest.mark.skipif(not HAS_TESSERACT, reason="Tesseract with mar+eng is not installed")
def test_ocr_makes_a_scan_searchable_and_keeps_the_original(world, case, run_jobs):
    api = client_for(world["junior_a"])
    scan = scanned(text_pdf("VAKALATNAMA IN THE COURT OF CIVIL JUDGE PUNE", "न्यायालय पुणे येथे दावा"))
    assert not pdfops.has_text(PdfReader(io.BytesIO(scan)).pages[0].extract_text())
    doc = api.post(
        f"/api/v1/cases/{case.public_id}/documents/",
        {"file": up("scan.pdf", scan), "title": "Scan"},
        format="multipart",
    ).json()
    v1 = doc["current_version"]
    assert api.get(f"/api/v1/cases/{case.public_id}/documents/", {"q": "VAKALATNAMA"}).json() == []

    job = finished(
        api, run_jobs(api, "ocr", versions=[v1["public_id"]], params={"languages": ["mar", "eng"]})
    )
    assert job["ocr_pages"] == 1 and job["engine"].startswith("tesseract")
    assert job["case"]["public_id"] == str(case.public_id) and job["can_save_version"] is True
    assert any(w["code"] == "confidence" for w in job["warnings"])
    out = output(api, job["public_id"])
    page = PdfReader(io.BytesIO(out)).pages[0]
    assert "VAKALATNAMA" in page.extract_text()
    original = PdfReader(io.BytesIO(scan)).pages[0]
    assert (float(page.mediabox.width), float(page.mediabox.height)) == (
        float(original.mediabox.width),
        float(original.mediabox.height),
    )

    saved = api.post(f"/api/v1/tools/jobs/{job['public_id']}/save/", {"target": "version"}, format="json")
    assert saved.status_code == 201, saved.json()
    versions = DocumentVersion.objects.filter(document__public_id=doc["public_id"]).order_by("number")
    assert [v.number for v in versions] == [1, 2]
    assert versions[0].text_content == "" and "VAKALATNAMA" in versions[1].text_content  # v1 kept as it was
    with get_storage().open(versions[0].storage_key) as fh:
        assert fh.read() == scan
    found = api.get(f"/api/v1/cases/{case.public_id}/documents/", {"q": "VAKALATNAMA"}).json()
    assert [d["title"] for d in found] == ["Scan"]
    # The OCR text never goes into the audit log
    assert not any("VAKALATNAMA" in json.dumps(e.metadata) for e in AuditEvent.objects.all())


@pytest.mark.skipif(not HAS_TESSERACT, reason="Tesseract with mar+eng is not installed")
def test_ocr_recognises_marathi(world, run_jobs):
    api = client_for(world["junior_a"])
    scan = scanned(text_pdf("न्यायालय पुणे येथे दावा दाखल केला आहे"))
    job = finished(api, run_jobs(api, "ocr", files=[("scan.pdf", scan)], params={"languages": ["mar"]}))
    text = PdfReader(io.BytesIO(output(api, job["public_id"]))).pages[0].extract_text()
    assert "पुणे" in text or "न्यायालय" in text


def test_ocr_low_confidence_and_blank_pages_are_reported(world, run_jobs, monkeypatch):
    class FakeEngine:
        name = "fake"

        def available(self):
            return True

        def languages(self):
            return {"eng", "mar", "hin"}

        def recognise(self, image_path, langs, dpi):
            page = int(image_path.stem[1:])
            text_pdf_ = blank_pdf(612)
            if page == 1:
                return ocr.PageResult(text_pdf_, "", None, 0)
            return ocr.PageResult(text_pdf_, "blurred", 41.0, 3)

    monkeypatch.setattr(ocr, "get_engine", lambda: FakeEngine())
    api = client_for(world["junior_a"])
    job = finished(api, run_jobs(api, "ocr", files=[("scan.pdf", blank_pdf(612, 612))]))
    codes = {w["code"]: w["params"] for w in job["warnings"]}
    assert codes["low_confidence"] == {"pages": "1", "threshold": 70}
    assert codes["no_text_found"] == {"pages": "2"}
    assert codes["confidence"] == {"average": 41}


def test_ocr_unavailable_is_refused_up_front(world, run_jobs, monkeypatch):
    class Missing:
        name = "tesseract"

        def available(self):
            return False

        def languages(self):
            return set()

    monkeypatch.setattr("apps.utilities.views.get_engine", lambda: Missing())
    api = client_for(world["junior_a"])
    assert api.get("/api/v1/tools/capabilities/").json()["ocr"] == {
        "available": False,
        "languages": [],
        "engine": "tesseract",
    }
    r = run_jobs(api, "ocr", files=[("scan.pdf", blank_pdf(100))])
    assert r.status_code == 400 and r.json()["code"] == "ocr_unavailable"


def test_tesseract_tsv_parsing():
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t0\t0\t1\t1\t90\tश्री.\n"
        "5\t1\t1\t1\t1\t2\t0\t0\t1\t1\t70\tरमेश\n"
        "4\t1\t1\t1\t2\t0\t0\t0\t1\t1\t-1\t\n"
        "5\t1\t1\t1\t2\t1\t0\t0\t1\t1\t80\tपाटील\n"
    )
    assert ocr.parse_tsv(tsv) == ("श्री. रमेश\nपाटील", 80.0, 3)


# --- Word <-> PDF -----------------------------------------------------------------------------
def rich_docx() -> bytes:
    import docx

    d = docx.Document()
    d.add_heading("Written Statement", level=1)
    p = d.add_paragraph()
    p.add_run("The defendant ").bold = True
    p.add_run("श्री. सुरेश जोशी denies the claim.")
    d.add_paragraph("First point", style="List Number")
    d.add_paragraph("Second point", style="List Number")
    table = d.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Date"
    table.rows[0].cells[1].text = "Event"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_docx_to_doc_keeps_structure():
    doc, setup, dropped = convert.docx_to_doc(rich_docx())
    types = [n["type"] for n in doc["content"]]
    assert types == ["heading", "paragraph", "orderedList", "table"]
    assert doc["content"][1]["content"][0] == {
        "type": "text",
        "text": "The defendant ",
        "marks": [{"type": "bold"}],
    }
    assert len(doc["content"][2]["content"]) == 2
    assert setup["paper"] in ("A4", "Legal") and dropped == []


def test_word_to_pdf_builtin(world, run_jobs, settings):
    settings.DOC_CONVERTER = "builtin"
    api = client_for(world["junior_a"])
    job = finished(api, run_jobs(api, "word_to_pdf", files=[("statement.docx", rich_docx())]))
    assert job["engine"] == "builtin" and job["result_name"] == "statement.pdf"
    assert job["warnings"][0]["code"] == "layout_may_change"
    text = PdfReader(io.BytesIO(output(api, job["public_id"]))).pages[0].extract_text()
    assert "Written Statement" in text and "Second point" in text


def test_pdf_to_word_builtin_and_scans_need_ocr(world, run_jobs, settings):
    import docx

    settings.DOC_CONVERTER = "builtin"
    api = client_for(world["junior_a"])
    job = finished(
        api,
        run_jobs(
            api,
            "pdf_to_word",
            files=[("notice.pdf", text_pdf("Legal notice under section 80", "Second paragraph"))],
        ),
    )
    assert job["warnings"][0]["code"] == "text_only"
    paragraphs = [p.text for p in docx.Document(io.BytesIO(output(api, job["public_id"]))).paragraphs]
    assert any("Legal notice" in p for p in paragraphs) and any("Second paragraph" in p for p in paragraphs)
    r = run_jobs(api, "pdf_to_word", files=[("scan.pdf", blank_pdf(612))])
    assert api.get(f"/api/v1/tools/jobs/{r.json()['public_id']}/").json()["error_code"] == "needs_ocr"


def test_libreoffice_adapter_runs_headless_without_a_shell(monkeypatch, settings, tmp_path):
    settings.DOC_CONVERTER = "auto"
    settings.LIBREOFFICE_CMD = str(tmp_path / "soffice")
    (tmp_path / "soffice").write_text("")
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        out = args[args.index("--outdir") + 1]
        import pathlib

        pathlib.Path(out).mkdir(parents=True, exist_ok=True)
        (pathlib.Path(out) / "input.pdf").write_bytes(blank_pdf(100))

    monkeypatch.setattr(convert.subprocess, "run", fake_run)
    assert convert.libreoffice_enabled()
    result = pdfops.word_to_pdf([pdfops.InputFile("a.docx", "x", rich_docx())], {}, lambda _p: None)
    args, kwargs = calls[0]
    assert (
        "--headless" in args
        and "--convert-to" in args
        and "shell" not in kwargs
        and kwargs["timeout"] == settings.CONVERT_TIMEOUT
    )
    assert result.engine == "libreoffice" and widths(result.data) == [100]
    settings.DOC_CONVERTER = "builtin"
    assert not convert.libreoffice_enabled()


# --- case files, saving, access -------------------------------------------------------------
def test_save_results_to_case_downloads_and_rules(world, case, run_jobs):
    api = client_for(world["junior_a"])
    job = finished(api, run_jobs(api, "merge", files=[("a.pdf", blank_pdf(100)), ("b.pdf", blank_pdf(200))]))
    r = api.post(
        f"/api/v1/tools/jobs/{job['public_id']}/save/",
        {"target": "case", "case": str(case.public_id), "title": "Annexures"},
        format="json",
    )
    assert r.status_code == 201, r.json()
    assert (
        r.json()["document"]["title"] == "Annexures"
        and r.json()["document"]["current_version"]["note"] == "Merge PDFs"
    )
    assert (
        api.post(
            f"/api/v1/tools/jobs/{job['public_id']}/save/", {"target": "version"}, format="json"
        ).status_code
        == 400
    )
    d = api.post(f"/api/v1/tools/jobs/{job['public_id']}/save/", {"target": "downloads"}, format="json")
    assert d.status_code == 201 and world["junior_a"].downloads.count() == 1

    zipped = finished(api, run_jobs(api, "split", files=[("a.pdf", blank_pdf(100, 200))]))
    r = api.post(f"/api/v1/tools/jobs/{zipped['public_id']}/save/", {"target": "downloads"}, format="json")
    assert r.status_code == 400 and r.json()["code"] == "cannot_save"

    # Without the upload permission a junior cannot add to case files
    m = world["m_junior_a"]
    m.permissions = {**normalise(m.role, m.permissions), "documents.upload": False}
    m.save()
    r = api.post(
        f"/api/v1/tools/jobs/{job['public_id']}/save/",
        {"target": "case", "case": str(case.public_id)},
        format="json",
    )
    assert r.status_code == 403


def test_delete_job_removes_only_its_own_files(world, case, run_jobs, django_capture_on_commit_callbacks):
    api = client_for(world["junior_a"])
    doc = api.post(
        f"/api/v1/cases/{case.public_id}/documents/",
        {"file": up("p.pdf", blank_pdf(100, 200))},
        format="multipart",
    ).json()
    version = DocumentVersion.objects.get(public_id=doc["current_version"]["public_id"])
    job = finished(api, run_jobs(api, "rotate", versions=[version.public_id], params={"angle": 180}))
    result_key = ToolJob.objects.get(public_id=job["public_id"]).result_key
    storage = get_storage()
    assert storage.exists(result_key)
    with django_capture_on_commit_callbacks(execute=True):
        assert api.delete(f"/api/v1/tools/jobs/{job['public_id']}/").status_code == 204
    assert not storage.exists(result_key)
    assert storage.exists(version.storage_key)  # the case document is untouched
    assert not ToolJob.objects.filter(public_id=job["public_id"]).exists()


def test_other_chambers_and_people_cannot_reach_jobs_or_case_files(world, case, run_jobs):
    junior = client_for(world["junior_a"])
    doc = junior.post(
        f"/api/v1/cases/{case.public_id}/documents/",
        {"file": up("p.pdf", blank_pdf(100))},
        format="multipart",
    ).json()
    vid = doc["current_version"]["public_id"]
    job = finished(junior, run_jobs(junior, "rotate", versions=[vid]))
    link = junior.get(f"/api/v1/tools/jobs/{job['public_id']}/link/").json()["url"]

    other = client_for(world["junior_b"])
    assert other.get(f"/api/v1/tools/jobs/{job['public_id']}/").status_code == 404
    assert other.get(f"/api/v1/tools/jobs/{job['public_id']}/link/").status_code == 404
    assert (
        other.post(
            f"/api/v1/tools/jobs/{job['public_id']}/save/", {"target": "downloads"}, format="json"
        ).status_code
        == 404
    )
    assert other.delete(f"/api/v1/tools/jobs/{job['public_id']}/").status_code == 404
    assert other.get(link).status_code == 404  # a link is bound to the person it was made for
    assert other.get("/api/v1/tools/jobs/").json() == []
    assert run_jobs(other, "rotate", versions=[vid]).status_code == 404  # cannot use chamber A's file

    # Same chamber, but the senior's own job is private to the senior
    owner = client_for(world["owner_a"])
    assert owner.get(f"/api/v1/tools/jobs/{job['public_id']}/").status_code == 404

    # A junior not assigned to the case cannot use its files
    case.assigned_members.clear()
    assert run_jobs(junior, "rotate", versions=[vid]).status_code == 404

    assert (
        client_for(world["client"]).get("/api/v1/tools/capabilities/").status_code == 404
    )  # not in any chamber
    assert client_for(world["client"]).get("/api/v1/tools/jobs/").status_code == 404  # not in any chamber


def test_stale_jobs_are_failed(world):
    import datetime as dt

    from django.utils import timezone

    from apps.utilities.tasks import fail_stale_tool_jobs

    old = ToolJob.objects.create(
        owner=world["junior_a"], chamber=world["chamber_a"], tool="ocr", status="running"
    )
    ToolJob.objects.filter(pk=old.pk).update(created_at=timezone.now() - dt.timedelta(hours=2))
    fresh = ToolJob.objects.create(owner=world["junior_a"], chamber=world["chamber_a"], tool="ocr")
    assert fail_stale_tool_jobs() == 1
    old.refresh_from_db()
    fresh.refresh_from_db()
    assert old.status == "failed" and old.error_code == "timed_out" and fresh.status == "queued"


def test_new_draft_from_dictated_text(world, case):
    api = client_for(world["owner_a"])
    r = api.post(
        f"/api/v1/cases/{case.public_id}/drafts/",
        {"title": "Dictated note", "language": "mr", "text": "पहिला परिच्छेद.\n\nदुसरा परिच्छेद\nपुढची ओळ"},
        format="json",
    )
    assert r.status_code == 201, r.json()
    draft = api.get(f"/api/v1/drafts/{r.json()['public_id']}/").json()
    paras = draft["official_doc"]["content"]
    assert len(paras) == 2
    assert paras[0]["content"][0]["text"] == "पहिला परिच्छेद."
    assert [n["type"] for n in paras[1]["content"]] == ["text", "hardBreak", "text"]
