"""Case document workspace, signed links, personal downloads area, storage adapters."""

import io
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts.models import AccountType
from apps.chambers.permissions import normalise
from apps.documents.models import CaseDocument, DocumentVersion

from .conftest import client_for, make_case, make_client, make_user

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def docx_bytes(*paragraphs: str, macro: bool = False) -> bytes:
    import docx

    document = docx.Document()
    for text in paragraphs:
        document.add_paragraph(text)
    buf = io.BytesIO()
    document.save(buf)
    if not macro:
        return buf.getvalue()
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as src, zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr("word/vbaProject.bin", b"macro")
    return out.getvalue()


def upload(name, data, content_type="application/octet-stream"):
    return SimpleUploadedFile(name, data, content_type=content_type)


@pytest.fixture
def case(world):
    c = make_case(world["chamber_a"], title="Patil vs. Joshi", client=make_client(world["chamber_a"]))
    c.assigned_members.add(world["m_junior_a"])
    return c


def post_doc(api, case, name="plaint.pdf", data=PDF, **extra):
    return api.post(
        f"/api/v1/cases/{case.public_id}/documents/",
        {"file": upload(name, data), **extra},
        format="multipart",
    )


def test_upload_versions_search_and_text(world, case):
    junior = client_for(world["junior_a"])
    folder = junior.post(
        f"/api/v1/cases/{case.public_id}/folders/", {"name": "Pleadings"}, format="json"
    ).json()
    r = post_doc(junior, case, title="Plaint", tags="plaint, filed", folder=folder["public_id"])
    assert r.status_code == 201, r.json()
    doc = r.json()
    assert doc["tags"] == ["plaint", "filed"] and doc["folder"]["name"] == "Pleadings"
    assert doc["current_version"]["number"] == 1 and doc["current_version"]["previewable"] is True

    word = docx_bytes("श्री. रमेश पाटील यांचे लेखी म्हणणे", "क्षमा याचिका")
    w = post_doc(junior, case, name="म्हणणे.docx", data=word, title="Written statement")
    assert w.status_code == 201, w.json()
    version = DocumentVersion.objects.get(document__public_id=w.json()["public_id"])
    assert "क्षमा याचिका" in version.text_content and version.original_name == "म्हणणे.docx"

    found = junior.get(f"/api/v1/cases/{case.public_id}/documents/", {"q": "क्षमा"}).json()
    assert [d["title"] for d in found] == ["Written statement"]
    assert [
        d["title"] for d in junior.get(f"/api/v1/cases/{case.public_id}/documents/", {"q": "filed"}).json()
    ] == ["Plaint"]

    v2 = junior.post(
        f"/api/v1/documents/{doc['public_id']}/versions/",
        {"file": upload("plaint-v2.pdf", PDF), "note": "Signed copy"},
        format="multipart",
    )
    assert v2.status_code == 201 and v2.json()["current_version"]["number"] == 2
    detail = junior.get(f"/api/v1/documents/{doc['public_id']}/").json()
    assert [v["number"] for v in detail["versions"]] == [2, 1]  # original kept


@pytest.mark.parametrize(
    "name,data,code",
    [
        ("virus.pdf", b"MZ\x90\x00 not a pdf", "file_type"),
        ("macro.docx", None, "file_type"),
        ("empty.pdf", b"", "empty_file"),
        ("fake.docx", b"PK\x03\x04 not really a zip", "file_type"),
    ],
)
def test_file_checks_reject_bad_files(world, case, name, data, code):
    if data is None:
        data = docx_bytes("x", macro=True)
    r = post_doc(client_for(world["owner_a"]), case, name=name, data=data)
    assert r.status_code == 400 and r.json()["code"] == code, r.json()
    assert CaseDocument.objects.count() == 0


def test_size_limit(world, case, settings):
    settings.MAX_DOCUMENT_BYTES = 10
    r = post_doc(client_for(world["owner_a"]), case)
    assert r.json()["code"] == "file_too_large"


def test_upload_needs_permission_and_archive_rules(world, case):
    m = world["m_junior_a"]
    m.permissions = normalise(m.role, {**m.permissions, "documents.upload": False})
    m.save()
    assert post_doc(client_for(world["junior_a"]), case).status_code == 403
    owner = client_for(world["owner_a"])
    doc = post_doc(owner, case).json()
    m.permissions = normalise(m.role, {**m.permissions, "documents.upload": True})
    m.save()
    assert (
        client_for(world["junior_a"])
        .post(f"/api/v1/documents/{doc['public_id']}/archive/", {}, format="json")
        .status_code
        == 403
    )
    assert owner.post(f"/api/v1/documents/{doc['public_id']}/archive/", {}, format="json").status_code == 200
    assert owner.get(f"/api/v1/cases/{case.public_id}/documents/").json() == []
    archived = owner.get(f"/api/v1/cases/{case.public_id}/documents/", {"archived": "true"}).json()
    assert len(archived) == 1
    assert DocumentVersion.objects.count() == 1  # the file itself is never deleted


def test_folder_must_be_empty_to_delete(world, case):
    owner = client_for(world["owner_a"])
    folder = owner.post(f"/api/v1/cases/{case.public_id}/folders/", {"name": "Orders"}, format="json").json()
    assert (
        owner.post(f"/api/v1/cases/{case.public_id}/folders/", {"name": "orders"}, format="json").json()[
            "code"
        ]
        == "duplicate"
    )
    post_doc(owner, case, folder=folder["public_id"])
    r = owner.delete(f"/api/v1/folders/{folder['public_id']}/")
    assert r.json()["code"] == "folder_not_empty"


def test_signed_links_are_short_lived_and_bound_to_the_user(world, case, settings):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    doc = post_doc(owner, case).json()
    vid = doc["current_version"]["public_id"]
    link = owner.get(f"/api/v1/document-versions/{vid}/link/", {"inline": "true"}).json()
    assert link["expires_in"] == 300
    r = owner.get(link["url"])
    assert r.status_code == 200 and b"".join(r.streaming_content).startswith(b"%PDF")
    assert r["Content-Disposition"].startswith("inline") and r["Cache-Control"] == "private, no-store"
    assert junior.get(link["url"]).status_code == 404  # someone else's link
    assert owner.get(link["url"][:-5] + "xxxx/").status_code == 404  # tampered
    settings.SIGNED_LINK_MAX_AGE = -1
    assert owner.get(link["url"]).status_code == 404  # expired


def test_signed_link_rechecks_access_at_download_time(world, case):
    junior = client_for(world["junior_a"])
    doc = post_doc(client_for(world["owner_a"]), case).json()
    link = junior.get(f"/api/v1/document-versions/{doc['current_version']['public_id']}/link/").json()["url"]
    case.assigned_members.remove(world["m_junior_a"])  # access removed after the link was made
    assert junior.get(link).status_code == 404


def test_word_preview_text(world, case):
    owner = client_for(world["owner_a"])
    doc = post_doc(owner, case, name="a.docx", data=docx_bytes("ज्ञापन व द्ध")).json()
    text = owner.get(f"/api/v1/document-versions/{doc['current_version']['public_id']}/text/").json()
    assert "ज्ञापन व द्ध" in text["text"]
    assert doc["current_version"]["previewable"] is False


def test_personal_downloads_area(world):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    r = owner.post(
        "/api/v1/downloads/",
        {"file": upload("letterhead.pdf", PDF), "title": "My letterhead", "kind": "letterhead"},
        format="multipart",
    )
    assert r.status_code == 201
    item = r.json()
    assert [d["title"] for d in owner.get("/api/v1/downloads/").json()] == ["My letterhead"]
    assert junior.get("/api/v1/downloads/").json() == []  # personal
    link = owner.get(f"/api/v1/downloads/{item['public_id']}/link/").json()["url"]
    got = owner.get(link)
    assert got.status_code == 200 and junior.get(link).status_code == 404
    got.close()  # release the file handle (Windows cannot delete an open file)
    assert junior.delete(f"/api/v1/downloads/{item['public_id']}/").status_code == 404
    assert owner.delete(f"/api/v1/downloads/{item['public_id']}/").status_code == 204
    client = client_for(make_user("c@example.test", AccountType.CLIENT))
    assert (
        client.post("/api/v1/downloads/", {"file": upload("x.pdf", PDF)}, format="multipart").status_code
        == 403
    )


@pytest.mark.parametrize(
    "method,url",
    [
        ("get", "/api/v1/cases/{case}/documents/"),
        ("post", "/api/v1/cases/{case}/documents/"),
        ("get", "/api/v1/cases/{case}/folders/"),
        ("post", "/api/v1/cases/{case}/folders/"),
        ("get", "/api/v1/documents/{doc}/"),
        ("patch", "/api/v1/documents/{doc}/"),
        ("post", "/api/v1/documents/{doc}/versions/"),
        ("post", "/api/v1/documents/{doc}/archive/"),
        ("get", "/api/v1/document-versions/{version}/link/"),
        ("get", "/api/v1/document-versions/{version}/text/"),
        ("patch", "/api/v1/folders/{folder}/"),
        ("delete", "/api/v1/folders/{folder}/"),
    ],
)
def test_other_chamber_cannot_reach_documents(world, case, method, url):
    owner = client_for(world["owner_a"])
    folder = owner.post(f"/api/v1/cases/{case.public_id}/folders/", {"name": "F"}, format="json").json()
    doc = post_doc(owner, case).json()
    ids = {
        "case": case.public_id,
        "doc": doc["public_id"],
        "version": doc["current_version"]["public_id"],
        "folder": folder["public_id"],
    }
    for who in ("owner_b", "junior_b"):
        api, path = client_for(world[who]), url.format(**ids)
        if method == "post":
            r = api.post(path, {"file": upload("x.pdf", PDF), "name": "x", "title": "x"}, format="multipart")
        elif method == "patch":
            r = api.patch(path, {"title": "x"}, format="json")
        else:
            r = getattr(api, method)(path)
        assert r.status_code == 404, (who, url, r.status_code)


def test_s3_storage_adapter_round_trip(settings):
    boto3 = pytest.importorskip("boto3")
    moto = pytest.importorskip("moto")
    from apps.core import files, storage

    with moto.mock_aws():
        boto3.client("s3", region_name="ap-south-1").create_bucket(
            Bucket="private-test", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"}
        )
        settings.FILE_STORAGE = "s3"
        settings.S3_BUCKET, settings.S3_REGION = "private-test", "ap-south-1"
        settings.S3_ACCESS_KEY, settings.S3_SECRET_KEY = "test", "test"  # noqa: S105
        storage._configured.cache_clear()
        try:
            key = files.store_private(upload("a.pdf", PDF), "application/pdf", "documents/1")
            store = storage.get_storage()
            assert isinstance(store, storage.S3Storage) and store.exists(key)
            assert files.open_private(key).read() == PDF
            head = store.client.head_object(Bucket="private-test", Key=key)
            assert head["ServerSideEncryption"] == "AES256"
            store.delete(key)
            assert not store.exists(key)
        finally:
            storage._configured.cache_clear()
