"""Drafts on the review engine, fill from case, exports (PDF/DOCX, Marathi-safe), presets, templates."""

import io

import pytest

from apps.documents.models import DownloadItem
from apps.drafting.models import CourtPreset, Template

from .conftest import client_for, make_case, make_client
from .test_ledger import _chromium_available

CONJUNCTS = ["श्री", "क्ष", "ज्ञ", "द्ध"]


@pytest.fixture
def case(world):
    c = make_case(
        world["chamber_a"],
        title="Patil vs. Joshi",
        client=make_client(world["chamber_a"], name="श्री. रमेश पाटील"),
        court_case_number="RCS 12/2025",
        opposite_party="श्री. सुरेश जोशी",
    )
    c.assigned_members.add(world["m_junior_a"])
    _profile(world["owner_a"], enrolment_number="MAH/1234/2010")
    return c


def _profile(user, **fields):
    """Update the user's (cached) advocate profile the way the app would see it."""
    profile = user.advocate_profile
    for key, value in fields.items():
        setattr(profile, key, value)
    profile.save()


def para(text, block_id=None):
    node = {"type": "paragraph", "content": [{"type": "text", "text": text}]}
    if block_id:
        node["attrs"] = {"blockId": block_id}
    return node


def new_draft(api, case, **body):
    return api.post(f"/api/v1/cases/{case.public_id}/drafts/", {"title": "Draft", **body}, format="json")


def test_built_in_library_is_unverified(db):
    assert CourtPreset.objects.filter(chamber=None).count() == 3
    builtin = Template.objects.filter(chamber=None)
    assert builtin.count() == 18
    assert set(builtin.values_list("approval_status", flat=True)) == {"unverified"}
    assert set(builtin.values_list("language", flat=True)) == {"en", "mr"}
    assert builtin.filter(category="vakalatnama").count() == 2


def test_new_draft_from_vakalatnama_fills_from_case_and_reports_gaps(world, case):
    owner = client_for(world["owner_a"])
    tpl = Template.objects.get(code="vakalatnama-mr")
    r = new_draft(owner, case, title="वकीलपत्र", template=str(tpl.public_id))
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["language"] == "mr" and body["template"]["approval_status"] == "unverified"
    assert (
        "advocate_address" in body["missing_placeholders"]
    )  # profile has no address: left visible, not invented
    detail = owner.get(f"/api/v1/drafts/{body['public_id']}/").json()
    text = str(detail["official_doc"])
    assert "श्री. रमेश पाटील" in text and "MAH/1234/2010" in text and "Senior A" in text
    assert "{{advocate_address}}" in text


def test_owner_edits_own_copy_autosaves_and_publishes(world, case):
    owner = client_for(world["owner_a"])
    draft = new_draft(owner, case).json()
    mine = owner.post(f"/api/v1/drafts/{draft['public_id']}/my-copy/", {}, format="json").json()
    doc = {"type": "doc", "content": [para("श्री. रमेश पाटील यांचे म्हणणे", "b1")]}
    auto = owner.post(f"/api/v1/copies/{mine['copy']}/doc/", {"doc": doc, "autosave": True}, format="json")
    assert auto.status_code == 200
    again = owner.post(f"/api/v1/drafts/{draft['public_id']}/my-copy/", {}, format="json").json()
    assert again["autosave_doc"]["content"][0]["content"][0]["text"] == "श्री. रमेश पाटील यांचे म्हणणे"
    assert (
        owner.post(f"/api/v1/copies/{mine['copy']}/doc/", {"doc": doc}, format="json").json()["code"]
        == "invalid"
    )
    saved = owner.post(
        f"/api/v1/copies/{mine['copy']}/doc/", {"doc": doc, "message": "Opening para"}, format="json"
    )
    assert saved.status_code == 201
    pub = owner.post(f"/api/v1/copies/{mine['copy']}/publish/", {"message": "Final"}, format="json")
    assert pub.status_code == 201
    detail = owner.get(f"/api/v1/drafts/{draft['public_id']}/").json()
    assert detail["official_doc"]["content"][0]["attrs"]["blockId"] == "b1"
    assert [h["message"] for h in detail["history"]][:1] == ["Final"]


def test_junior_draft_goes_through_review_with_rich_text(world, case):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    draft = new_draft(owner, case).json()
    owner_copy = owner.post(f"/api/v1/drafts/{draft['public_id']}/my-copy/", {}, format="json").json()["copy"]
    owner.post(
        f"/api/v1/copies/{owner_copy}/doc/",
        {"doc": {"type": "doc", "content": [para("मूळ", "b1")]}, "message": "v1"},
        format="json",
    )
    owner.post(f"/api/v1/copies/{owner_copy}/publish/", {}, format="json")

    copy = junior.post(f"/api/v1/drafts/{draft['public_id']}/my-copy/", {}, format="json").json()["copy"]
    bold = {
        "type": "paragraph",
        "attrs": {"blockId": "b1"},
        "content": [{"type": "text", "text": "मूळ बदल", "marks": [{"type": "bold"}]}],
    }
    junior.post(
        f"/api/v1/copies/{copy}/doc/",
        {"doc": {"type": "doc", "content": [bold]}, "message": "Edit"},
        format="json",
    )
    assert (
        junior.post(f"/api/v1/copies/{copy}/publish/", {}, format="json").json()["code"]
        == "approval_required"
    )
    review = junior.post(f"/api/v1/copies/{copy}/submit/", {"note": "Please check"}, format="json").json()
    rows = owner.get(f"/api/v1/reviews/{review['public_id']}/").json()["rows"]
    assert rows[0]["status"] == "changed"
    assert (
        owner.post(
            f"/api/v1/reviews/{review['public_id']}/decide/", {"decision": "approve"}, format="json"
        ).status_code
        == 200
    )
    official = owner.get(f"/api/v1/drafts/{draft['public_id']}/").json()["official_doc"]
    assert official["content"][0]["content"][0]["marks"] == [
        {"type": "bold"}
    ]  # formatting kept through merge


def test_compare_any_two_versions(world, case):
    owner = client_for(world["owner_a"])
    draft = new_draft(owner, case).json()
    copy = owner.post(f"/api/v1/drafts/{draft['public_id']}/my-copy/", {}, format="json").json()["copy"]
    for text in ("एक", "एक दोन"):
        owner.post(
            f"/api/v1/copies/{copy}/doc/",
            {"doc": {"type": "doc", "content": [para(text, "b1")]}, "message": text},
            format="json",
        )
    commits = owner.get(f"/api/v1/copies/{copy}/").json()["commits"]
    record = draft["record"]
    cmp = owner.get(
        f"/api/v1/records/{record}/compare/", {"from": commits[1]["public_id"], "to": commits[0]["public_id"]}
    ).json()
    assert cmp["rows"][0]["status"] == "changed"
    assert [s["text"].strip() for s in cmp["rows"][0]["right"] if s["op"] == "insert"] == ["दोन"]


def test_fill_and_preset_blocks(world, case):
    owner = client_for(world["owner_a"])
    preset = CourtPreset.objects.get(code="maharashtra-district")
    draft = new_draft(owner, case, preset=str(preset.public_id), language="mr").json()
    assert draft["page_setup"]["margins"]["left"] == preset.margin_left_mm
    filled = owner.post(
        f"/api/v1/drafts/{draft['public_id']}/fill/",
        {"doc": {"type": "doc", "content": [para("{{client_name}} विरुद्ध {{opposite_party}}")]}},
        format="json",
    ).json()
    assert filled["doc"]["content"][0]["content"][0]["text"] == "श्री. रमेश पाटील विरुद्ध श्री. सुरेश जोशी"
    blocks = owner.get(f"/api/v1/drafts/{draft['public_id']}/preset-blocks/").json()
    assert "RCS 12/2025" in blocks["blocks"]["cause_title"] and blocks["approval_status"] == "unverified"


def test_page_setup_is_validated(world, case):
    owner = client_for(world["owner_a"])
    draft = new_draft(owner, case).json()
    bad = owner.patch(
        f"/api/v1/drafts/{draft['public_id']}/", {"page_setup": {"margins": {"top": 500}}}, format="json"
    )
    assert bad.status_code == 400 and bad.json()["code"] == "invalid_page_setup"
    ok = owner.patch(
        f"/api/v1/drafts/{draft['public_id']}/",
        {"page_setup": {"paper": "Legal", "header": "शीर्षक"}},
        format="json",
    )
    assert ok.json()["page_setup"]["paper"] == "Legal" and ok.json()["page_setup"]["header"] == "शीर्षक"


def _publish(owner, draft, nodes):
    copy = owner.post(f"/api/v1/drafts/{draft['public_id']}/my-copy/", {}, format="json").json()["copy"]
    owner.post(
        f"/api/v1/copies/{copy}/doc/",
        {"doc": {"type": "doc", "content": nodes}, "message": "m"},
        format="json",
    )
    owner.post(f"/api/v1/copies/{copy}/publish/", {}, format="json")


def test_docx_export_keeps_marathi_text_fonts_and_page_setup(world, case):
    import docx
    from docx.oxml.ns import qn

    owner = client_for(world["owner_a"])
    owner.put(
        "/api/v1/me/letterhead/",
        {"heading": "Adv. Senior A", "subheading": "", "address": "Pune", "contact": ""},
        format="json",
    )
    draft = new_draft(owner, case, language="mr").json()
    owner.patch(
        f"/api/v1/drafts/{draft['public_id']}/",
        {"page_setup": {"paper": "Legal", "letterhead": True, "font_family": "Mukta", "footer": "पान"}},
        format="json",
    )
    table = {
        "type": "table",
        "content": [
            {
                "type": "tableRow",
                "content": [
                    {"type": "tableCell", "content": [para("ज्ञ")]},
                    {"type": "tableCell", "content": [para("द्ध")]},
                ],
            }
        ],
    }
    _publish(owner, draft, [para(" ".join(CONJUNCTS)), table])
    r = owner.get(f"/api/v1/drafts/{draft['public_id']}/export/", {"fmt": "docx"})
    assert r.status_code == 200 and "filename*=UTF-8''Draft.docx" in r["Content-Disposition"]
    document = docx.Document(io.BytesIO(r.content))
    texts = [p.text for p in document.paragraphs]
    assert "Adv. Senior A" in texts and " ".join(CONJUNCTS) in texts  # exact Unicode, conjuncts intact
    assert [c.text for c in document.tables[0].rows[0].cells] == ["ज्ञ", "द्ध"]
    assert round(document.sections[0].page_height.mm) == 356
    fonts = document.styles["Normal"].element.rPr.find(qn("w:rFonts"))
    assert (
        fonts.get(qn("w:cs")) == "Mukta" and fonts.get(qn("w:ascii")) == "Mukta"
    )  # Devanagari uses our font
    assert "PAGE" in document.sections[0].footer._element.xml


@pytest.mark.skipif(not _chromium_available(), reason="Chromium for Playwright is not installed")
def test_pdf_export_has_page_numbers_header_and_embedded_font(world, case):
    from pypdf import PdfReader

    owner = client_for(world["owner_a"])
    draft = new_draft(owner, case, language="en").json()
    owner.patch(
        f"/api/v1/drafts/{draft['public_id']}/", {"page_setup": {"header": "IN THE COURT"}}, format="json"
    )
    _publish(owner, draft, [para("श्री. रमेश पाटील")] * 70)
    r = owner.get(f"/api/v1/drafts/{draft['public_id']}/export/", {"fmt": "pdf"})
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf"
    reader = PdfReader(io.BytesIO(r.content))
    assert len(reader.pages) >= 2
    first = reader.pages[0].extract_text()
    assert "IN THE COURT" in first and f"Page 1 of {len(reader.pages)}" in first
    fonts = reader.pages[0]["/Resources"]["/Font"].get_object()
    assert any("NotoSansDevanagari" in str(f.get_object().get("/BaseFont", "")) for f in fonts.values())


@pytest.mark.skipif(not _chromium_available(), reason="Chromium for Playwright is not installed")
@pytest.mark.parametrize("font", ["Noto Sans Devanagari", "Mukta"])
@pytest.mark.parametrize("word", CONJUNCTS)
def test_draft_pdf_shapes_marathi_conjuncts(word, font):
    """Same visual check as receipts, through the draft renderer and both draft fonts."""
    import pypdfium2 as pdfium

    from apps.drafting import render

    def bitmap(text):
        setup = render.clean_setup({"font_family": font, "font_size": 20, "page_numbers": False})
        doc = {"type": "doc", "content": [para(text)]}
        page = pdfium.PdfDocument(render.to_pdf(doc, setup, title="t"))[0]
        return bytes(page.render(scale=2, grayscale=True).buffer)

    halant = word.index("्")
    broken = word[: halant + 1] + "‌" + word[halant + 1 :]
    assert bitmap(word) != bitmap(broken)


def test_save_export_to_downloads_area(world, case):
    owner = client_for(world["owner_a"])
    tpl = Template.objects.get(code="vakalatnama-en")
    draft = new_draft(owner, case, template=str(tpl.public_id)).json()
    r = owner.post(f"/api/v1/drafts/{draft['public_id']}/save-to-downloads/", {"fmt": "docx"}, format="json")
    assert r.status_code == 201
    item = DownloadItem.objects.get(public_id=r.json()["public_id"])
    assert item.kind == "vakalatnama" and item.owner == world["owner_a"]


def test_presets_copy_edit_approve_owner_only(world):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    builtin = CourtPreset.objects.get(code="bombay-hc")
    assert junior.post(f"/api/v1/presets/{builtin.public_id}/copy/", {}, format="json").status_code == 403
    assert (
        owner.patch(f"/api/v1/presets/{builtin.public_id}/", {"paper": "Legal"}, format="json").status_code
        == 404
    )
    copy = owner.post(f"/api/v1/presets/{builtin.public_id}/copy/", {}, format="json").json()
    approved = owner.post(f"/api/v1/presets/{copy['public_id']}/approve/", {}, format="json").json()
    assert (
        approved["approval_status"] == "approved_by_advocate" and approved["approved_by_name"] == "Senior A"
    )
    edited = owner.patch(
        f"/api/v1/presets/{copy['public_id']}/", {"margin_left_mm": 40}, format="json"
    ).json()
    assert edited["approval_status"] == "unverified"  # any change needs approval again
    bad = owner.patch(f"/api/v1/presets/{copy['public_id']}/", {"margin_left_mm": 200}, format="json")
    assert bad.status_code == 400
    assert len(client_for(world["owner_b"]).get("/api/v1/presets/").json()) == 3  # not chamber A's copy


def test_templates_approve_save_own_and_remove(world, case):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    builtin = Template.objects.get(code="notice-mr")
    assert (
        junior.post(f"/api/v1/templates/{builtin.public_id}/approve/", {}, format="json").status_code == 403
    )
    approved = owner.post(f"/api/v1/templates/{builtin.public_id}/approve/", {}, format="json").json()
    assert approved["approval_status"] == "approved_by_advocate" and approved["is_builtin"] is False
    assert Template.objects.get(pk=builtin.pk).approval_status == "unverified"  # shared library untouched
    draft = new_draft(owner, case, template=str(builtin.public_id)).json()
    own = junior.post(
        f"/api/v1/drafts/{draft['public_id']}/save-as-template/",
        {"title": "Our notice", "category": "notice"},
        format="json",
    ).json()
    assert own["approval_status"] == "unverified" and own["is_builtin"] is False
    titles = [t["title"] for t in client_for(world["owner_b"]).get("/api/v1/templates/").json()]
    assert "Our notice" not in titles  # chamber templates stay in the chamber
    assert junior.delete(f"/api/v1/templates/{builtin.public_id}/").status_code == 403
    assert junior.delete(f"/api/v1/templates/{own['public_id']}/").status_code == 204
    assert "Our notice" not in [t["title"] for t in owner.get("/api/v1/templates/").json()]


def test_letterhead_suggests_from_profile(world):
    owner = client_for(world["owner_a"])
    _profile(world["owner_a"], enrolment_number="MAH/9/2001", city="Pune")
    suggestion = owner.get("/api/v1/me/letterhead/").json()
    assert suggestion["saved"] is False and "MAH/9/2001" in suggestion["subheading"]
    saved = owner.put("/api/v1/me/letterhead/", {**suggestion, "heading": "Adv. A"}, format="json").json()
    assert saved["saved"] is True and owner.get("/api/v1/me/letterhead/").json()["heading"] == "Adv. A"


@pytest.mark.parametrize(
    "method,url",
    [
        ("get", "/api/v1/cases/{case}/drafts/"),
        ("post", "/api/v1/cases/{case}/drafts/"),
        ("get", "/api/v1/drafts/{draft}/"),
        ("patch", "/api/v1/drafts/{draft}/"),
        ("post", "/api/v1/drafts/{draft}/my-copy/"),
        ("post", "/api/v1/drafts/{draft}/fill/"),
        ("get", "/api/v1/drafts/{draft}/preset-blocks/"),
        ("get", "/api/v1/drafts/{draft}/export/"),
        ("post", "/api/v1/drafts/{draft}/save-to-downloads/"),
        ("post", "/api/v1/drafts/{draft}/save-as-template/"),
        ("post", "/api/v1/copies/{copy}/doc/"),
        ("get", "/api/v1/templates/{template}/"),
        ("post", "/api/v1/presets/{preset}/approve/"),
    ],
)
def test_other_chamber_cannot_reach_drafts(world, case, method, url):
    owner = client_for(world["owner_a"])
    draft = new_draft(owner, case).json()
    copy = owner.post(f"/api/v1/drafts/{draft['public_id']}/my-copy/", {}, format="json").json()["copy"]
    own_tpl = owner.post(
        f"/api/v1/drafts/{draft['public_id']}/save-as-template/", {"title": "T"}, format="json"
    ).json()
    preset = owner.post(
        f"/api/v1/presets/{CourtPreset.objects.first().public_id}/copy/", {}, format="json"
    ).json()
    ids = {
        "case": case.public_id,
        "draft": draft["public_id"],
        "copy": copy,
        "template": own_tpl["public_id"],
        "preset": preset["public_id"],
    }
    body = {"title": "x", "doc": {"type": "doc", "content": []}, "message": "x"}
    for who in ("owner_b", "junior_b"):
        r = getattr(client_for(world[who]), method)(url.format(**ids), body, format="json")
        assert r.status_code in (403, 404), (who, url, r.status_code)
        if who == "owner_b":
            assert r.status_code == 404, (who, url, r.status_code)
