"""Phase 10: admin console (B9), support tickets, time-limited support access, AI feedback (D-120 2b)."""

from __future__ import annotations

import datetime as dt

import pytest
from django.utils import timezone

from apps.accounts.models import AccountType, VerificationRequest
from apps.ai_assistant.models import AnswerClaim, AnswerFeedback, EvalCase, ResearchMessage, ResearchSession
from apps.audit.models import AuditEvent
from apps.core.adapters import email as email_adapter
from apps.notifications.models import Notification
from apps.subscriptions.models import Plan

from .conftest import client_for, make_case, make_client, make_user
from .test_ai_assistant import library  # noqa: F401 - pytest fixture

A = "/api/v1/admin/"


@pytest.fixture
def admin(db):
    return make_user("admin@example.test", AccountType.ADMIN, is_staff=True, full_name="Platform Admin")


@pytest.fixture
def staff_api(admin):
    return client_for(admin)


# ------------------------------------------------------------------------------- access


def test_only_platform_admins_can_use_the_console(world, admin, settings):
    moderator = make_user("mod@example.test", AccountType.MODERATOR)
    not_staff = make_user("admin2@example.test", AccountType.ADMIN)
    for u in (world["owner_a"], world["junior_a"], world["client"], moderator, not_staff):
        assert client_for(u).get(f"{A}overview/").status_code == 403, u.email
    assert client_for(admin).get(f"{A}overview/").status_code == 200
    settings.ADMIN_CONSOLE_REQUIRE_2FA = True
    r = client_for(admin).get(f"{A}overview/")
    assert r.status_code == 403 and r.json()["code"] == "admin_2fa_required"
    admin.totp_enabled = True
    admin.save()
    assert client_for(admin).get(f"{A}overview/").status_code == 200


# ------------------------------------------------------------------------------- verification


def _pending(user, number="MAH/1234/2015"):
    p = user.advocate_profile
    p.enrolment_number, p.enrolment_date = number, dt.date(2015, 6, 20)
    p.verification_status = "pending"
    p.save()
    return VerificationRequest.objects.create(
        profile=p, certificate_key="k", certificate_mime="application/pdf", certificate_size=10,
        enrolment_number=number, enrolment_date=dt.date(2015, 6, 20),
    )  # fmt: skip


def test_verification_workflow_with_reason(world, staff_api):
    vr = _pending(world["owner_a"])
    rows = staff_api.get(f"{A}verifications/").json()["results"]
    assert rows[0]["public_id"] == str(vr.public_id) and rows[0]["profile_matches"] is True
    r = staff_api.post(f"{A}verifications/{vr.public_id}/decide/", {"decision": "reject"}, format="json")
    assert r.status_code == 400 and "reason" in r.json()["errors"]
    r = staff_api.post(f"{A}verifications/{vr.public_id}/decide/", {"decision": "approve"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "verified"
    world["owner_a"].advocate_profile.refresh_from_db()
    assert world["owner_a"].advocate_profile.verification_status == "verified"
    assert Notification.objects.filter(user=world["owner_a"], kind="verification.decided").exists()
    again = staff_api.post(f"{A}verifications/{vr.public_id}/decide/", {"decision": "approve"}, format="json")
    assert again.status_code == 400
    vr2 = _pending(world["owner_b"], "MAH/5555/2016")
    r = staff_api.post(f"{A}verifications/{vr2.public_id}/decide/",
                       {"decision": "reject", "reason": "Certificate is not readable."}, format="json")  # fmt: skip
    assert r.json()["status"] == "rejected" and r.json()["reason"] == "Certificate is not readable."


# ------------------------------------------------------------------------------- users, chambers, plans


def test_deactivate_user_logs_them_out(world, staff_api, admin):
    u = world["junior_a"]
    epoch = u.session_epoch
    r = staff_api.post(f"{A}users/{u.public_id}/active/", {"active": False}, format="json")
    assert r.status_code == 400  # reason required
    r = staff_api.post(f"{A}users/{u.public_id}/active/", {"active": False, "reason": "Asked by the chamber."},
                       format="json")  # fmt: skip
    u.refresh_from_db()
    assert r.status_code == 200 and not u.is_active and u.session_epoch == epoch + 1
    assert staff_api.post(f"{A}users/{admin.public_id}/active/", {"active": False, "reason": "xxxxx"},
                          format="json").status_code == 400  # fmt: skip
    assert AuditEvent.objects.filter(action="admin.user_active").exists()
    found = staff_api.get(f"{A}users/", {"q": "junior.a"}).json()["results"]
    assert [x["email"] for x in found] == ["junior.a@example.test"]


def test_chamber_detail_has_no_case_data(world, staff_api):
    make_case(world["chamber_a"], title="Secret Matter vs. State", client=make_client(world["chamber_a"]))
    r = staff_api.get(f"{A}chambers/{world['chamber_a'].public_id}/")
    assert r.status_code == 200
    text = r.content.decode()
    assert "Secret Matter" not in text and "Ramesh" not in text
    assert r.json()["usage"]["active_cases"] == 1  # numbers only
    assert staff_api.get(f"{A}chambers/").json()["count"] == 2


def test_plans_are_edited_in_the_console(staff_api):
    r = staff_api.patch(f"{A}plans/solo/", {"price_monthly": "599", "limits": {"juniors": 2, "active_cases": ""}},
                        format="json")  # fmt: skip
    assert r.status_code == 200
    p = Plan.objects.get(code="solo")
    assert str(p.price_monthly) == "599.00" and p.limits["juniors"] == 2 and p.limits["active_cases"] is None
    assert staff_api.patch(f"{A}plans/free/", {"is_active": False}, format="json").status_code == 400
    assert staff_api.patch(f"{A}plans/solo/", {"limits": {"bogus": 1}}, format="json").status_code == 400
    assert AuditEvent.objects.filter(action="admin.plan_update").exists()
    r = staff_api.put(f"{A}billing-settings/", {"legal_name": "Platform Pvt Ltd", "gstin": "bad", "address": "Pune",
                                                "state": "Maharashtra", "sac_code": "", "invoice_prefix": "AA"},
                      format="json")  # fmt: skip
    assert r.status_code == 400


# ------------------------------------------------------------------------------- tickets


def test_support_ticket_round_trip(world, staff_api, admin):
    user = client_for(world["owner_a"])
    r = user.post("/api/v1/support/tickets/", {"category": "billing", "subject": "Invoice question",
                                               "body": "Where do I download my invoice?"}, format="json")  # fmt: skip
    assert r.status_code == 201
    tid = r.json()["public_id"]
    assert Notification.objects.filter(user=admin, kind="support.new_ticket").exists()
    assert client_for(world["owner_b"]).get(f"/api/v1/support/tickets/{tid}/").status_code == 404
    r = staff_api.post(
        f"{A}tickets/{tid}/", {"body": "Settings > Plan > Invoices.", "assign_to_me": True}, format="json"
    )
    assert r.json()["status"] == "waiting" and r.json()["assignee"]["email"] == admin.email
    assert Notification.objects.filter(user=world["owner_a"], kind="support.reply").exists()
    r = user.post(f"/api/v1/support/tickets/{tid}/", {"body": "Thanks, found it."}, format="json")
    assert r.json()["status"] == "open" and len(r.json()["messages"]) == 3
    r = user.post(f"/api/v1/support/tickets/{tid}/", {"close": True}, format="json")
    assert r.json()["status"] == "closed"


# ------------------------------------------------------------------------------- templates


def test_template_review_and_email_wording(staff_api):
    from apps.drafting.models import Template

    builtin = Template.objects.filter(chamber__isnull=True).first()
    if builtin is not None:
        r = staff_api.post(
            f"{A}templates/{builtin.public_id}/review/", {"review": "needs_changes"}, format="json"
        )
        assert r.status_code == 400
        r = staff_api.post(f"{A}templates/{builtin.public_id}/review/", {"review": "reviewed"}, format="json")
        assert r.json()["platform_review"] == "reviewed"
    url = f"{A}email-templates/password_reset/en/"
    bad = staff_api.put(url, {"subject": "Reset", "body": "Hi {name.__class__} {link}"}, format="json")
    assert bad.status_code == 400 and bad.json()["code"] == "bad_placeholder"
    assert (
        staff_api.put(url, {"subject": "Reset", "body": "Hi {name}, no link"}, format="json").status_code
        == 400
    )
    ok = staff_api.put(
        url, {"subject": "Reset your password", "body": "Dear {name},\nOpen {link}"}, format="json"
    )
    assert ok.status_code == 200
    msg = email_adapter.render("password_reset", "en", name="Asha", link="https://x.test/r")
    assert msg.subject == "Reset your password" and "Dear Asha" in msg.body
    assert staff_api.delete(url).status_code == 204
    assert "Dear Asha" not in email_adapter.render("password_reset", "en", name="Asha", link="l").body


def test_jobs_and_audit_search(world, staff_api):
    jobs = staff_api.get(f"{A}jobs/").json()
    assert {"tool_jobs", "ai_answers", "library_imports", "emails_24h", "payments_24h"} <= set(jobs)
    staff_api.patch(f"{A}plans/solo/", {"sort_order": 5}, format="json")
    rows = staff_api.get(f"{A}audit/", {"action": "admin.plan"}).json()["results"]
    assert rows and all(r["action"].startswith("admin.plan") for r in rows)


# ------------------------------------------------------------------------------- support access


def test_support_access_is_granted_by_owner_time_limited_and_logged(world, staff_api, admin, settings):
    case = make_case(world["chamber_a"], title="Patil vs. Joshi", client=make_client(world["chamber_a"]))
    owner = client_for(world["owner_a"])
    assert (
        client_for(world["junior_a"])
        .post("/api/v1/chamber/support-access/", {"hours": 2}, format="json")
        .status_code
        == 403
    )
    assert owner.post("/api/v1/chamber/support-access/", {"hours": settings.SUPPORT_ACCESS_MAX_HOURS + 1},
                      format="json").status_code == 400  # fmt: skip
    r = owner.post(
        "/api/v1/chamber/support-access/", {"hours": 2, "reason": "Hearing date not showing"}, format="json"
    )
    assert r.status_code == 201
    gid = r.json()["public_id"]
    assert Notification.objects.filter(user=admin, kind="support.grant").exists()
    r = staff_api.get(f"{A}support/{gid}/cases/")
    assert r.status_code == 200 and r.json()["cases"][0]["title"] == "Patil vs. Joshi"
    assert "Ramesh" not in r.content.decode()  # no client details
    detail = staff_api.get(f"{A}support/{gid}/cases/{case.public_id}/").json()["case"]
    assert "hearings" in detail and "notes" not in detail and "documents" not in detail
    # every look is in the chamber's own audit log; the owner is told once
    assert (
        AuditEvent.objects.filter(chamber=world["chamber_a"], action__startswith="support.view").count() == 2
    )
    assert Notification.objects.filter(user=world["owner_a"], kind="support.used").count() == 1
    # another chamber's case is not reachable through this grant
    other = make_case(world["chamber_b"], title="Other chamber")
    assert staff_api.get(f"{A}support/{gid}/cases/{other.public_id}/").status_code == 404
    # revoke
    owner.post(f"/api/v1/chamber/support-access/{gid}/revoke/", format="json")
    assert staff_api.get(f"{A}support/{gid}/cases/").status_code == 404
    # expiry
    r = owner.post("/api/v1/chamber/support-access/", {"hours": 1}, format="json")
    from apps.adminconsole.models import SupportAccessGrant

    SupportAccessGrant.objects.filter(public_id=r.json()["public_id"]).update(
        expires_at=timezone.now() - dt.timedelta(minutes=1)
    )
    assert staff_api.get(f"{A}support/{r.json()['public_id']}/cases/").status_code == 404
    # non-admins never
    assert client_for(world["owner_b"]).get(f"{A}support/{gid}/cases/").status_code == 403


# ------------------------------------------------------------------------------- AI feedback (D-120 2b)


@pytest.fixture
def answer(world, library):  # noqa: F811
    s = ResearchSession.objects.create(chamber=world["chamber_a"], user=world["junior_a"], title="Dowry death",
                                       facts="Client Sunita Pawar died ...", language="en")  # fmt: skip
    m = ResearchMessage.objects.create(
        session=s, question="Which section applies to Sunita?", status="done", mode="ai"
    )
    AnswerClaim.objects.create(message=m, part="law", position=0, text="Sunita's case falls under s.80.",
                               label="verified_source", section=library["s80"])  # fmt: skip
    return m


def test_feedback_is_private_until_the_owner_agrees_and_shares_only_signals(world, staff_api, answer):
    junior = client_for(world["junior_a"])
    url = f"/api/v1/ai/messages/{answer.public_id}/feedback/"
    r = junior.post(url, {"kind": "wrong_source", "part": "law", "position": 0, "note": "Sunita's facts differ"},
                    format="json")  # fmt: skip
    assert r.status_code == 201 and r.json()["shared"] is False
    fb = AnswerFeedback.objects.get()
    assert fb.sources == ["section:bns:80"]
    assert staff_api.get(f"{A}feedback/").json()["count"] == 0  # not shared: admins never see it
    # only the owner decides
    assert junior.put("/api/v1/ai/feedback-sharing/", {"enabled": True}, format="json").status_code == 403
    r = client_for(world["owner_a"]).put("/api/v1/ai/feedback-sharing/", {"enabled": True}, format="json")
    assert r.json()["enabled"] is True and r.json()["agreed_at"]
    junior.post(url, {"kind": "missing_law", "missing_act": "Dowry Prohibition Act, 1961", "missing_section": "3"},
                format="json")  # fmt: skip
    r = junior.post(url, {"kind": "missing_law", "missing_act": ""}, format="json")
    assert r.status_code == 400
    queue = staff_api.get(f"{A}feedback/")
    assert queue.json()["count"] == 1
    text = queue.content.decode()
    assert "Sunita" not in text and "Which section" not in text and "Chamber A" not in text  # signals only
    item = queue.json()["results"][0]
    assert item["kind"] == "missing_law" and item["missing_act"].startswith("Dowry Prohibition")
    # review: becomes a synthetic evaluation question
    r = staff_api.post(f"{A}feedback/{item['public_id']}/review/", {"review": "eval_case", "eval": {
        "code": "fb-dowry-3", "question": "A man demanded dowry before the wedding. Which law applies?",
        "expected_sections": "dpa:3"}}, format="json")  # fmt: skip
    assert r.status_code == 200 and r.json()["eval_case"] == "fb-dowry-3"
    assert EvalCase.objects.get(code="fb-dowry-3").expected == [{"section": "dpa:3"}]
    # stopping sharing stops future sharing
    client_for(world["owner_a"]).put("/api/v1/ai/feedback-sharing/", {"enabled": False}, format="json")
    r = junior.post(url, {"kind": "useful_source", "part": "law", "position": 0}, format="json")
    assert r.json()["shared"] is False  # the same statement's mark was replaced, not duplicated
    assert AnswerFeedback.objects.filter(position=0).count() == 1


def test_feedback_respects_chamber_boundaries(world, answer):
    url = f"/api/v1/ai/messages/{answer.public_id}/feedback/"
    r = client_for(world["owner_b"]).post(
        url, {"kind": "useful_source", "part": "law", "position": 0}, format="json"
    )
    assert r.status_code == 404
    r = client_for(world["junior_a"]).post(
        url, {"kind": "useful_source", "part": "law", "position": 9}, format="json"
    )
    assert r.status_code == 400
    session = client_for(world["junior_a"]).get(f"/api/v1/ai/sessions/{answer.session.public_id}/").json()
    assert session["messages"][0]["parts"]["law"][0]["position"] == 0
