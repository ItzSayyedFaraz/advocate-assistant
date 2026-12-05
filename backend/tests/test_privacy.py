"""Phase 11: export my data, delete my account, erasure and retention (D-135 to D-137)."""

import datetime as dt
import io
import json
import zipfile

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AccountType, AdvocateProfile, User
from apps.audit.models import AuditEvent
from apps.cases.models import Case
from apps.chambers.models import Chamber, Membership
from apps.clients.models import Client
from apps.documents.models import CaseDocument, DocumentVersion
from apps.forum.models import Discussion, Topic
from apps.notifications.models import Notification
from apps.privacy import erase
from apps.privacy.models import DataExport, DeletionRequest
from apps.subscriptions.models import Invoice

from .conftest import PASSWORD, client_for, make_case, make_client, make_user, session_client
from .test_documents import post_doc


@pytest.fixture(autouse=True)
def _run_on_commit_now(monkeypatch):
    """Exports, emails and file deletion run after commit; tests never commit, so run them at once."""
    monkeypatch.setattr("django.db.transaction.on_commit", lambda func, using=None, robust=False: func())


@pytest.fixture
def case(world):
    c = make_case(
        world["chamber_a"], title="Patil vs. Joshi (synthetic)", client=make_client(world["chamber_a"])
    )
    c.assigned_members.add(world["m_junior_a"])
    return c


def export(api, scope):
    r = api.post("/api/v1/privacy/exports/", {"scope": scope}, format="json")
    assert r.status_code == 201, r.content
    listing = api.get("/api/v1/privacy/exports/").json()["exports"]
    item = next(e for e in listing if e["public_id"] == r.json()["public_id"])
    assert item["status"] == "done", item
    return item


def zip_of(api, item):
    r = api.get(item["download_url"])
    assert r.status_code == 200
    assert r["Content-Type"] == "application/zip"
    assert "no-store" in r["Cache-Control"]
    return zipfile.ZipFile(io.BytesIO(b"".join(r.streaming_content)))


def test_personal_export_has_own_data_and_no_secrets(world):
    owner = client_for(world["owner_a"])
    item = export(owner, "personal")
    z = zip_of(owner, item)
    names = z.namelist()
    assert "README.txt" in names and "account.json" in names
    account = json.loads(z.read("account.json"))[0]
    assert account["email"] == "senior.a@example.test"
    raw = b"".join(z.read(n) for n in names)
    for secret in (b'"password"', b"totp_secret", b"storage_key", b"pbkdf2"):
        assert secret not in raw
    # nobody else can download it, and juniors cannot export the chamber
    assert client_for(world["owner_b"]).get(item["download_url"]).status_code == 404
    r = client_for(world["junior_a"]).post("/api/v1/privacy/exports/", {"scope": "chamber"}, format="json")
    assert r.status_code == 400 and r.json()["code"] == "owner_only"


def test_chamber_export_has_records_and_files_of_that_chamber_only(world, case):
    owner = client_for(world["owner_a"])
    assert post_doc(owner, case, name="plaint.pdf").status_code == 201
    other = make_case(world["chamber_b"], title="Other chamber matter")
    make_client(world["chamber_b"], name="Other Client")
    z = zip_of(owner, export(owner, "chamber"))
    names = z.namelist()
    assert any(n.startswith("files/cases/T-0001/") and n.endswith("plaint.pdf") for n in names), names
    cases = json.loads(z.read("records/cases.case.json"))
    assert [c["title"] for c in cases] == ["Patil vs. Joshi (synthetic)"]
    clients = json.loads(z.read("records/clients.client.json"))
    assert {c["name"] for c in clients} == {"Ramesh Patil"}
    assert other.title.encode() not in b"".join(z.read(n) for n in names if n.endswith(".json"))
    assert AuditEvent.objects.filter(action="privacy.export_downloaded", actor=world["owner_a"]).exists()


def test_export_limits(world):
    owner = client_for(world["owner_a"])
    for _ in range(3):
        export(owner, "personal")
    r = owner.post("/api/v1/privacy/exports/", {"scope": "personal"}, format="json")
    assert r.status_code == 400 and r.json()["code"] == "export_limit"


def test_owner_must_export_then_deletion_locks_account_and_chamber(world, case):
    owner = session_client(world["owner_a"])
    body = {"password": PASSWORD, "confirm": "DELETE"}
    r = owner.post("/api/v1/privacy/deletion/", body, format="json")
    assert r.status_code == 400 and r.json()["code"] == "export_required"
    export(owner, "chamber")
    assert (
        owner.post("/api/v1/privacy/deletion/", {**body, "password": "wrong"}, format="json").status_code
        == 400
    )
    assert (
        owner.post("/api/v1/privacy/deletion/", {**body, "confirm": "yes"}, format="json").status_code == 400
    )
    r = owner.post("/api/v1/privacy/deletion/", body, format="json")
    assert r.status_code == 201, r.content
    assert r.json()["pending"]["chamber"] is True
    assert "will be deleted on" in mail.outbox[-1].subject

    # this browser still works for the allowed calls; everything else is refused
    assert owner.get("/api/v1/auth/me/").json()["deletion_due_at"]
    r = owner.get("/api/v1/cases/")
    assert r.status_code == 403 and r.json()["code"] == "account_deletion_pending"
    # the junior loses access at once and is told
    junior = client_for(world["junior_a"])
    r = junior.get("/api/v1/cases/")
    assert r.status_code == 403 and r.json()["code"] == "chamber_closing"
    assert Notification.objects.filter(user=world["junior_a"], kind="chamber_closing").exists()
    # unlisted from the directory while waiting
    assert not AdvocateProfile.objects.get(user=world["owner_a"]).listed_in_directory

    # cancel restores everything
    r = owner.post("/api/v1/privacy/deletion/cancel/", {}, format="json")
    assert r.status_code == 200 and r.json()["pending"] is None
    assert owner.get("/api/v1/cases/").status_code == 200
    assert junior.get("/api/v1/cases/").status_code == 200


def test_other_sessions_are_logged_out_on_request(world):
    first = session_client(world["junior_a"])
    second = session_client(world["junior_a"])
    assert (
        first.post(
            "/api/v1/privacy/deletion/", {"password": PASSWORD, "confirm": "DELETE"}, format="json"
        ).status_code
        == 201
    )
    assert first.get("/api/v1/auth/me/").status_code == 200
    assert second.get("/api/v1/auth/me/").status_code == 403


def test_two_factor_code_required_and_admins_cannot_self_delete(world, db):
    user = world["junior_a"]
    user.totp_enabled = True
    user.save()
    r = client_for(user).post(
        "/api/v1/privacy/deletion/",
        {"password": PASSWORD, "confirm": "DELETE", "code": "000000"},
        format="json",
    )
    assert r.status_code == 400 and "code" in r.json()["errors"]
    admin = make_user("platform.admin@example.test", AccountType.ADMIN, is_staff=True)
    r = client_for(admin).post(
        "/api/v1/privacy/deletion/", {"password": PASSWORD, "confirm": "DELETE"}, format="json"
    )
    assert r.status_code == 400 and r.json()["code"] == "admin_cannot_self_delete"


def test_erasure_after_30_days_wipes_chamber_keeps_invoices_and_anonymises(world, case, settings):
    owner_user, chamber = world["owner_a"], world["chamber_a"]
    owner = session_client(owner_user)
    assert post_doc(owner, case, name="plaint.pdf").status_code == 201
    key = DocumentVersion.objects.get(document__chamber=chamber).storage_key
    path = settings.PRIVATE_MEDIA_ROOT / key
    assert path.exists()
    topic = Topic.objects.first()
    post = Discussion.objects.create(
        author=owner_user,
        topic=topic,
        title="Bail practice (synthetic)",
        body="A question.",
        last_activity_at=timezone.now(),
    )
    from apps.subscriptions.models import Plan, Subscription

    sub = Subscription.objects.create(
        chamber=chamber,
        plan=Plan.objects.get(code="solo"),
        period="monthly",
        status="active",
        provider="simulated",
        provider_subscription_id="sim_x",
        created_by=owner_user,
    )
    inv = Invoice.objects.create(
        number="AA/2026-27/000001",
        subscription=sub,
        chamber=chamber,
        provider_payment_id="pay_1",
        plan_name="Solo",
        period="monthly",
        taxable_amount=499,
        gst_rate=18,
        total="588.82",
        buyer={"name": "Chamber A"},
        supplier={},
        issued_at=timezone.now(),
    )
    export(owner, "chamber")
    assert (
        owner.post(
            "/api/v1/privacy/deletion/", {"password": PASSWORD, "confirm": "DELETE"}, format="json"
        ).status_code
        == 201
    )

    # nothing happens before the 30 days are over
    assert erase.housekeeping(now=timezone.now() + dt.timedelta(days=29))["erased"] == 0
    assert Case.objects.filter(chamber=chamber).exists()

    counts = erase.housekeeping(now=timezone.now() + dt.timedelta(days=31))
    assert counts["erased"] == 1
    assert not Case.objects.filter(chamber=chamber).exists()
    assert not Client.objects.filter(chamber=chamber).exists()
    assert not CaseDocument.objects.filter(chamber=chamber).exists()
    assert not Membership.objects.filter(chamber=chamber).exists()
    assert not path.exists()  # the stored file is gone too
    chamber = Chamber.objects.get(pk=chamber.pk)
    assert chamber.name == "Closed chamber" and chamber.erased_at
    assert Invoice.objects.filter(pk=inv.pk).exists()  # kept for tax law
    sub.refresh_from_db()
    assert sub.status == "cancelled"
    u = User.objects.get(pk=owner_user.pk)
    assert u.full_name == "Former member" and u.email.endswith("@erased.invalid") and not u.is_active
    assert not u.has_usable_password()
    assert not AdvocateProfile.objects.filter(user=u).exists()
    assert DeletionRequest.objects.get(user=u).status == "done"
    # forum text stays, shown as a former member
    post.refresh_from_db()
    assert post.body == "A question." and post.author.full_name == "Former member"
    assert not DataExport.objects.filter(user=u).exists()
    # cannot log in any more
    r = APIClient().post(
        "/api/v1/auth/login/", {"email": "senior.a@example.test", "password": PASSWORD}, format="json"
    )
    assert r.status_code == 400
    # the other chamber is untouched
    assert Membership.objects.filter(chamber=world["chamber_b"]).count() == 2


def test_junior_erasure_keeps_chamber_records(world, case):
    junior_user = world["junior_a"]
    junior = client_for(junior_user)
    assert post_doc(junior, case, name="draft.pdf").status_code == 201
    assert (
        junior.post(
            "/api/v1/privacy/deletion/", {"password": PASSWORD, "confirm": "DELETE"}, format="json"
        ).status_code
        == 201
    )
    erase.housekeeping(now=timezone.now() + dt.timedelta(days=31))
    v = DocumentVersion.objects.get(document__chamber=world["chamber_a"])
    assert v.uploaded_by.full_name == "Former member"  # the chamber keeps its file; the name is gone
    assert not Membership.objects.filter(user=junior_user).exists()
    assert Case.objects.filter(pk=case.pk).exists()


def test_retention_removes_logs_after_180_days_and_old_exports(world, case):
    owner_user, chamber = world["owner_a"], world["chamber_a"]
    owner = session_client(owner_user)
    export(owner, "chamber")
    owner.post("/api/v1/privacy/deletion/", {"password": PASSWORD, "confirm": "DELETE"}, format="json")
    t0 = timezone.now() + dt.timedelta(days=31)
    erase.housekeeping(now=t0)
    assert AuditEvent.objects.filter(chamber=chamber).exists()  # kept for 180 days
    erase.housekeeping(now=t0 + dt.timedelta(days=181))
    assert not AuditEvent.objects.filter(chamber=chamber).exists()
    assert not AuditEvent.objects.filter(actor=owner_user, chamber__isnull=True).exists()

    other = client_for(world["owner_b"])
    item = export(other, "personal")
    erase.housekeeping(now=timezone.now() + dt.timedelta(days=8))
    assert not DataExport.objects.filter(public_id=item["public_id"]).exists()


def test_deletion_api_needs_login(db, api):
    assert api.get("/api/v1/privacy/deletion/").status_code == 403
    assert api.post("/api/v1/privacy/exports/", {"scope": "personal"}, format="json").status_code == 403
