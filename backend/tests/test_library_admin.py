"""Phase 7b - library administration: sync sources (incremental, daily/weekly schedule, manual),
uploads of other authentic documents, scope fields, AI provider settings. Synthetic data only."""

from __future__ import annotations

import datetime as dt
import io
import json
import zoneinfo

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts.models import AccountType
from apps.ai_assistant import providers
from apps.ai_assistant.models import AISettings
from apps.library import services, sources, text
from apps.library.models import (
    Act,
    Bookmark,
    Document,
    Feed,
    IngestRun,
    Judgment,
    JudgmentParagraph,
    LibrarySettings,
)

from .conftest import client_for, make_user
from .test_library import ACT_PAGES, fake_bucket, hc_meta, judgment_pdf, mini_pdf, sc_meta, tar_bytes  # noqa: F401

pytestmark = pytest.mark.django_db
IST = zoneinfo.ZoneInfo("Asia/Kolkata")


@pytest.fixture
def admin():
    return client_for(make_user("lib.admin@example.test", account_type=AccountType.ADMIN))


@pytest.fixture
def advocate():
    return client_for(make_user("lib.adv2@example.test"))


@pytest.fixture
def run_now(django_capture_on_commit_callbacks):
    """Background runs start after commit; run them now (the test runner is 'inline')."""

    def go(fn, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return fn(*args, **kwargs)

    return go


def sc_parts(files, parts: dict[str, dict[str, bytes]]):
    """Synthetic Supreme Court year with several archive parts; metadata for every judgment."""
    meta_base = f"{sources.SC_BUCKET}/metadata/tar/year=2023"
    data_base = f"{sources.SC_BUCKET}/data/tar/year=2023/english"
    metadata = {}
    for members in parts.values():
        for name in members:
            stem = name[:-4].removesuffix("_EN")
            metadata[f"{stem}.json"] = sc_meta(stem, f"PARTY {stem} versus STATE", f"2023INSC{len(metadata)}",
                                               "05-07-2023", "A. JUSTICE ONE")  # fmt: skip
    files[f"{meta_base}/metadata.tar"] = tar_bytes(metadata)
    files[f"{data_base}/english.index.json"] = json.dumps({"parts": [{"name": n} for n in parts]}).encode()
    for part, members in parts.items():
        files[f"{data_base}/{part}"] = tar_bytes(members)


# ---------------------------------------------------------------- permissions


def test_admin_endpoints_are_for_platform_admins_only(admin, advocate):
    for path in ("/api/v1/library/admin/feeds/", "/api/v1/library/admin/settings/", "/api/v1/library/admin/runs/",
                 "/api/v1/library/admin/courts/", "/api/v1/ai/settings/"):  # fmt: skip
        assert advocate.get(path).status_code == 403, path
        assert admin.get(path).status_code == 200, path
    assert advocate.post("/api/v1/ai/settings/test/").status_code == 403
    assert len(admin.get("/api/v1/library/admin/courts/").json()) == 25  # all High Courts in the dataset


# ---------------------------------------------------------------- feeds


def test_feed_validation_blocks_unofficial_urls_and_bad_config(admin):
    url = "/api/v1/library/admin/feeds/"
    bad = [
        {"name": "x", "kind": "hc_judgments", "config": {"court": "99_9", "bench": "abc", "year": "2024"}},
        {"name": "x", "kind": "hc_judgments", "config": {"court": "27_1", "bench": "../etc", "year": "2024"}},
        {"name": "x", "kind": "sc_judgments", "config": {"year": "1900"}},
        {"name": "x", "kind": "act", "config": {"code": "bnss", "url": "http://169.254.169.254/latest",
                                                "info": {"short_title": "T", "year": 2023}}},
        {"name": "x", "kind": "act", "config": {"code": "bnss", "url": "https://evil.example/a.pdf",
                                                "info": {"short_title": "T", "year": 2023}}},
        {"name": "x", "kind": "act", "config": {"code": "new-act", "url": "https://www.indiacode.nic.in/a.pdf"}},
    ]  # fmt: skip
    for body in bad:
        assert admin.post(url, body, format="json").status_code == 400, body
    ok = admin.post(url, {"name": "Bombay HC Aurangabad (this year)", "kind": "hc_judgments",
                          "config": {"court": "27_1", "bench": "hcaurdb", "year": "current"},
                          "schedule": "daily"}, format="json")  # fmt: skip
    assert ok.status_code == 201 and ok.json()["config"] == {
        "year": "current",
        "court": "27_1",
        "bench": "hcaurdb",
    }
    dup = admin.post(
        url, {"name": "bombay hc aurangabad (this year)", "kind": "sc_judgments", "config": {}}, format="json"
    )
    assert dup.status_code == 400
    act = admin.post(
        url,
        {
            "name": "BNS",
            "kind": "act",
            "config": {
                "code": "bns",
                "url": "https://www.indiacode.nic.in/bitstream/123456789/20062/1/a202345.pdf",
            },
        },
        format="json",
    )
    assert (
        act.status_code == 201
        and act.json()["config"]["info"]["short_title"] == "The Bharatiya Nyaya Sanhita, 2023"
    )


def test_incremental_sync_reads_only_new_archive_parts(admin, fake_bucket, run_now):
    files, calls = fake_bucket
    sc_parts(files, {"english.tar": {"2023_1_1_1_EN.pdf": judgment_pdf("tenancy")},
                     "part-A.tar": {"2023_1_2_2_EN.pdf": judgment_pdf("bail")}})  # fmt: skip
    feed = admin.post("/api/v1/library/admin/feeds/", {"name": "SC 2023", "kind": "sc_judgments",
                      "config": {"year": "2023"}, "schedule": "weekly"}, format="json").json()  # fmt: skip
    r = run_now(admin.post, f"/api/v1/library/admin/feeds/{feed['public_id']}/sync/")
    assert r.status_code == 202
    f = Feed.objects.get(public_id=feed["public_id"])
    assert (
        Judgment.objects.count() == 2
        and f.last_synced_at
        and f.state["parts_2023"] == ["english.tar", "part-A.tar"]
    )
    run = IngestRun.objects.get(feed=f)
    assert (run.trigger, run.added) == ("manual", 2)

    # the dataset publishes a new part: only that part is downloaded
    sc_parts(files, {"english.tar": {"2023_1_1_1_EN.pdf": judgment_pdf("tenancy")},
                     "part-A.tar": {"2023_1_2_2_EN.pdf": judgment_pdf("bail")},
                     "part-B.tar": {"2023_1_3_3_EN.pdf": judgment_pdf("eviction")}})  # fmt: skip
    calls.clear()
    run_now(services.sync_feed, f)
    data_calls = [c for c in calls if "/data/tar/" in c and c.endswith(".tar")]
    assert data_calls == [f"{sources.SC_BUCKET}/data/tar/year=2023/english/part-B.tar"]
    assert Judgment.objects.count() == 3

    # a sync already running cannot be started twice
    IngestRun.objects.create(kind="judgments", source=f.runs.first().source, feed=f, status="running")
    assert admin.post(f"/api/v1/library/admin/feeds/{feed['public_id']}/sync/").status_code == 400


def test_limit_stops_mid_part_without_marking_it_done(fake_bucket, run_now):
    files, _ = fake_bucket
    sc_parts(
        files,
        {"english.tar": {"2023_1_1_1_EN.pdf": judgment_pdf("a"), "2023_1_2_2_EN.pdf": judgment_pdf("b")}},
    )
    feed = Feed.objects.create(name="SC", kind="sc_judgments", config={"year": "2023"}, per_run_limit=1)
    run_now(services.sync_feed, feed)
    feed.refresh_from_db()
    assert Judgment.objects.count() == 1 and "parts_2023" not in feed.state
    run_now(services.sync_feed, feed)  # next run skips the stored one quickly and adds the next
    assert Judgment.objects.count() == 2


def test_schedule_daily_weekly_manual_and_master_switch(monkeypatch):
    cfg = LibrarySettings.current()
    daily = Feed.objects.create(name="d", kind="sc_judgments", schedule="daily")
    weekly = Feed.objects.create(name="w", kind="sc_judgments", schedule="weekly")
    Feed.objects.create(name="m", kind="sc_judgments", schedule="manual")
    Feed.objects.create(name="off", kind="sc_judgments", schedule="daily", enabled=False)
    sunday_3am = dt.datetime(2026, 12, 6, 3, 0, tzinfo=IST)  # a Sunday
    assert services.due_feeds(sunday_3am) == []  # auto-sync is off by default
    cfg.auto_sync, cfg.daily_hour, cfg.weekly_weekday = True, 2, 6
    cfg.save()
    assert {f.name for f in services.due_feeds(sunday_3am)} == {"d", "w"}
    daily.last_synced_at = weekly.last_synced_at = sunday_3am
    daily.save()
    weekly.save()
    assert services.due_feeds(sunday_3am + dt.timedelta(hours=5)) == []  # already done today / this week
    monday_230 = dt.datetime(2026, 12, 7, 2, 30, tzinfo=IST)
    assert [f.name for f in services.due_feeds(monday_230)] == ["d"]
    next_sunday = dt.datetime(2026, 12, 13, 2, 1, tzinfo=IST)
    assert {f.name for f in services.due_feeds(next_sunday)} == {"d", "w"}
    started = []
    monkeypatch.setattr(
        services, "sync_feed", lambda feed, trigger="manual", user=None: started.append(trigger)
    )
    assert services.sync_due(next_sunday) == 2 and started == ["schedule", "schedule"]


def test_sync_settings_api(admin):
    r = admin.patch("/api/v1/library/admin/settings/", {"auto_sync": True, "daily_hour": 3, "weekly_weekday": 0},
                    format="json")  # fmt: skip
    assert r.json() == {"auto_sync": True, "daily_hour": 3, "weekly_weekday": 0}
    assert (
        admin.patch("/api/v1/library/admin/settings/", {"daily_hour": 24}, format="json").status_code == 400
    )


def test_bench_discovery_reads_the_dataset_listing(admin, monkeypatch):
    xml = (b"<ListBucketResult><CommonPrefixes><Prefix>data/tar/year=2024/court=27_1/bench=hcaurdb/</Prefix>"
           b"</CommonPrefixes><CommonPrefixes><Prefix>data/tar/year=2024/court=27_1/bench=newas/</Prefix>"
           b"</CommonPrefixes></ListBucketResult>")  # fmt: skip
    monkeypatch.setattr(sources, "http_open", lambda url, timeout=60: io.BytesIO(xml))
    r = admin.get("/api/v1/library/admin/benches/", {"court": "27_1", "year": "2024"})
    assert r.json() == {"benches": ["hcaurdb", "newas"]}
    assert admin.get("/api/v1/library/admin/benches/", {"court": "x", "year": "2024"}).status_code == 400


def test_high_court_structured_metadata_and_interim_orders(fake_bucket):
    files, _ = fake_bucket
    base = "year=2024/court=27_1/bench=kolhcdb"
    mobile = {"court_code": "27~1", "title": "WP/486/2024 of ASHA DEMO VS STATE OF MAHARASHTRA", "raw_html": None,
              "judge": "HON'BLE SHRI JUSTICE A. B. EXAMPLE , HON'BLE SHRI JUSTICE C. D. SAMPLE",
              "cnr": "HCBM000000092024", "disposal_nature": "Dismissed", "court": "Bombay High Court",
              "petitioner": "ASHA DEMO", "respondent": "STATE OF MAHARASHTRA", "decision_date": "2024-01-18",
              "is_final": False}  # fmt: skip
    files[f"{sources.HC_BUCKET}/metadata/tar/{base}/metadata.index.json"] = json.dumps(
        {"parts": [{"name": "metadata.tar.gz"}, {"name": "part-mobile.tar"}]}
    ).encode()
    files[f"{sources.HC_BUCKET}/metadata/tar/{base}/metadata.tar.gz"] = tar_bytes(
        {"A_1.json": hc_meta("A")}, gz=True
    )
    files[f"{sources.HC_BUCKET}/metadata/tar/{base}/part-mobile.tar"] = tar_bytes(
        {"B_1.json": json.dumps(mobile).encode()}
    )
    files[f"{sources.HC_BUCKET}/data/tar/{base}/data.tar"] = tar_bytes(
        {"A_1.pdf": judgment_pdf("x"), "B_1.pdf": judgment_pdf("y")}
    )
    run = services.start_run(IngestRun.Kind.JUDGMENTS, "hc-open-data",
                             {"year": 2024, "court": "27_1", "bench": "kolhcdb"})  # fmt: skip
    services.run_ingest(run.pk)
    b = Judgment.objects.get(cnr="HCBM000000092024")
    assert b.case_name == "ASHA DEMO Vs STATE OF MAHARASHTRA" and b.case_number == "WP/486/2024"
    assert b.disposal == "Dismissed (interim order)" and b.judges == [
        "JUSTICE A. B. EXAMPLE",
        "JUSTICE C. D. SAMPLE",
    ]
    assert (b.court_code, b.country, b.state) == ("27~1", "IN", "Maharashtra")


# ---------------------------------------------------------------- uploads


def upload(api, kind="document", pdf=None, **fields):
    data = {"kind": kind, "title": "Practice directions on e-filing (synthetic)", "licence": "Government of India",
            "origin_note": "Synthetic test upload", "file": SimpleUploadedFile("pd.pdf", pdf or mini_pdf(
                ["1. All petitions shall be filed online.", "2. Hard copies are not needed for urgent mentioning.", "3. These directions apply from the date of issue."]),
                "application/pdf"), **fields}  # fmt: skip
    return api.post("/api/v1/library/admin/uploads/", data, format="multipart")


def test_upload_document_search_read_bookmark_and_open_original(admin, advocate, run_now):
    assert upload(admin, licence="").status_code == 400  # licence is required
    bad = upload(admin, pdf=b"MZ not a pdf")
    assert bad.status_code == 400
    r = run_now(upload, admin, doc_type="circular", authority="High Court (synthetic)", state="Maharashtra")
    assert r.status_code == 202
    d = Document.objects.get()
    assert (d.doc_type, d.licence, d.origin_note, d.state, d.paragraphs.count()) == (
        "circular", "Government of India", "Synthetic test upload", "Maharashtra", 3)  # fmt: skip
    hits = advocate.get("/api/v1/library/search/", {"type": "documents", "q": "urgent mentioning"}).json()
    assert hits["count"] == 1 and hits["results"][0]["paragraph"]["number"] == 2
    assert advocate.get("/api/v1/library/search/", {"type": "documents", "state": "Goa"}).json()["count"] == 0
    detail = advocate.get(f"/api/v1/library/documents/{d.public_id}/").json()
    assert detail["origin_note"] == "Synthetic test upload" and detail["has_file"] is True
    b = advocate.post(
        "/api/v1/library/bookmarks/", {"document": str(d.public_id), "note": "e-filing"}, format="json"
    )
    assert b.status_code == 201 and b.json()["type"] == "document"
    link = advocate.post(f"/api/v1/library/documents/{d.public_id}/file/").json()["url"]
    resp = advocate.get(link)
    assert resp.status_code == 200 and b"".join(resp.streaming_content).startswith(b"%PDF")
    client = client_for(make_user("lib.client2@example.test", account_type=AccountType.CLIENT))
    assert client.get(f"/api/v1/library/documents/{d.public_id}/").status_code == 403
    assert advocate.post("/api/v1/library/admin/uploads/", {}, format="multipart").status_code == 403


def test_upload_state_act_and_judgment(admin, monkeypatch, run_now):
    monkeypatch.setattr(text, "pdf_pages", lambda data: ACT_PAGES)
    r = run_now(upload, admin, kind="act", code="mh-demo-act", year=2023, level="state", state="Maharashtra",
                title="The Maharashtra Demo Act, 2023")  # fmt: skip
    assert r.status_code == 202
    act = Act.objects.get(code="mh-demo-act")
    assert (act.level, act.state, act.source.code, act.licence) == ("state", "Maharashtra", "admin-upload",
                                                                    "Government of India")  # fmt: skip
    assert act.sections.count() == 3
    assert upload(admin, kind="act", code="", year=2023).status_code == 400
    monkeypatch.undo()
    r = run_now(upload, admin, kind="judgment", court_level="high", court_name="High Court of Delhi",
                title="X DEMO v. Y SAMPLE", decision_date="2024-02-01", citation="2024:DHC:1")  # fmt: skip
    j = Judgment.objects.get(source__code="admin-upload")
    assert (j.court_name, j.neutral_citation, j.decision_date) == (
        "High Court of Delhi",
        "2024:DHC:1",
        dt.date(2024, 2, 1),
    )
    assert j.licence == "Government of India" and JudgmentParagraph.objects.filter(judgment=j).exists()
    assert Bookmark.objects.count() == 0


# ---------------------------------------------------------------- AI settings and providers


def test_ai_settings_never_expose_keys_and_reembed_on_model_change(admin, monkeypatch, settings, run_now):
    settings.SARVAM_API_KEY = "sk_synthetic_secret"
    r = admin.get("/api/v1/ai/settings/").json()
    assert r["sarvam_key_configured"] is True and "sk_synthetic_secret" not in json.dumps(r)
    assert (
        admin.patch(
            "/api/v1/ai/settings/", {"ollama_url": "http://10.0.0.5:11434"}, format="json"
        ).status_code
        == 400
    )
    assert (
        admin.patch("/api/v1/ai/settings/", {"sarvam_model": "bad model; rm"}, format="json").status_code
        == 400
    )
    # a stored vector exists
    services.store_document(mini_pdf(["1. Some text here."]), {"licence": "x", "title": "t"})
    services.embed_pending()

    def fake_embed(texts, cfg=None):
        return [[1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.5] for _ in texts]

    monkeypatch.setattr(providers, "ollama_embed", fake_embed)
    r = run_now(admin.patch, "/api/v1/ai/settings/", {"embeddings_engine": "ollama"}, format="json")
    assert (
        r.status_code == 200
        and r.json()["embedding_dims"] == 8
        and r.json()["embedding_model"] == "ollama:bge-m3"
    )
    from apps.library.models import DocumentParagraph

    vec = DocumentParagraph.objects.get().embedding
    assert vec is not None and len(bytes(vec)) == 8 * 4  # re-embedded with the new model

    def unreachable(texts, cfg=None):
        raise providers.ProviderError("The AI service could not be reached (URLError).")

    monkeypatch.setattr(providers, "ollama_embed", unreachable)
    r = admin.patch("/api/v1/ai/settings/", {"ollama_embed_model": "other-model"}, format="json")
    assert r.status_code == 400 and AISettings.current().ollama_embed_model == "bge-m3"  # unchanged


def test_chat_adapters_send_the_documented_requests(monkeypatch, settings):
    sent = {}

    def fake_post(url, body, headers=None, timeout=60):
        sent.update(url=url, body=body, headers=headers or {})
        if "sarvam" in url:
            return {"choices": [{"message": {"role": "assistant", "content": "ready"}}]}
        return {"message": {"role": "assistant", "content": "ready"}}

    monkeypatch.setattr(providers, "_post", fake_post)
    cfg = AISettings.current()
    with pytest.raises(providers.ProviderError, match="No AI chat model"):
        providers.chat([{"role": "user", "content": "hi"}], cfg)
    cfg.llm_provider = "sarvam"
    settings.SARVAM_API_KEY = ""
    with pytest.raises(providers.ProviderError, match="SARVAM_API_KEY"):
        providers.chat([{"role": "user", "content": "hi"}], cfg)
    settings.SARVAM_API_KEY = "sk_test"
    assert providers.chat([{"role": "user", "content": "hi"}], cfg) == "ready"
    assert sent["url"] == "https://api.sarvam.ai/v1/chat/completions"
    assert sent["headers"]["api-subscription-key"] == "sk_test" and sent["body"]["model"] == "sarvam-105b"
    cfg.llm_provider = "ollama"
    assert providers.chat([{"role": "user", "content": "hi"}], cfg) == "ready"
    assert (
        sent["url"].endswith("/api/chat")
        and sent["body"]["model"] == "llama3"
        and sent["body"]["stream"] is False
    )
    result = providers.test_connection(cfg)
    assert (
        result["llm"] == {"ok": True, "sample": "ready", "model": "ollama:llama3"}
        and result["embeddings"]["model"] == "offline"
    )


def test_sync_due_command(monkeypatch):
    from django.core.management import call_command

    out = io.StringIO()
    call_command("library_sync_due", stdout=out)
    assert "Nothing is due" in out.getvalue()
    cfg = LibrarySettings.current()
    cfg.auto_sync = True
    cfg.save()
    Feed.objects.create(name="Weekly SC", kind="sc_judgments", schedule="daily", config={"year": "2023"})
    started = []

    class FakeRun:
        status = "done"
        added = skipped = failed = 0

        def refresh_from_db(self):
            pass

    monkeypatch.setattr(
        services, "sync_feed", lambda feed, trigger="manual": started.append(trigger) or FakeRun()
    )
    out = io.StringIO()
    call_command("library_sync_due", "--wait", stdout=out)
    assert started == ["schedule"] and "Weekly SC: done" in out.getvalue()
