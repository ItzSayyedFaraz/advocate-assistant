"""Phase 10: plans and limits, webhook-verified activation, invoices, plan changes, directory neutrality."""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.chambers.models import Role
from apps.notifications.models import Notification
from apps.subscriptions import billing, invoice_pdf, limits, providers
from apps.subscriptions.models import BillingProfile, Invoice, PaymentEvent, Plan, Subscription, UsageCounter

from .conftest import client_for, make_case, make_chamber, make_user

URL = "/api/v1/subscription/"
WEBHOOK = "/api/v1/payments/webhook/razorpay/"


@pytest.fixture
def enforce(settings):
    settings.SUBSCRIPTIONS_ENFORCE_LIMITS = True


def set_limits(code="free", **values):
    p = Plan.objects.get(code=code)
    p.limits = {**p.limits, **values}
    p.save()


def billing_details(owner, state="Maharashtra"):
    r = client_for(owner).put(
        f"{URL}billing/", {"legal_name": "Adv. Senior A", "state": state}, format="json"
    )
    assert r.status_code == 200, r.json()


def subscribe(owner, plan="pro", period="monthly", pay=True):
    r = client_for(owner).post(f"{URL}checkout/", {"plan": plan, "period": period}, format="json")
    assert r.status_code == 201, r.json()
    sub = r.json()["subscription"]
    if pay:
        r = client_for(owner).post(
            f"{URL}items/{sub['public_id']}/simulate/", {"outcome": "success"}, format="json"
        )
        assert r.status_code == 200, r.json()
        sub = r.json()["subscription"]
    return Subscription.objects.get(public_id=sub["public_id"])


def signed_post(api, event: dict, event_id: str, secret_ok=True):
    body = json.dumps(event).encode()
    sig = providers.sign(body) if secret_ok else "0" * 64
    return api.post(WEBHOOK, data=body, content_type="application/json",
                    HTTP_X_RAZORPAY_SIGNATURE=sig, HTTP_X_RAZORPAY_EVENT_ID=event_id)  # fmt: skip


def event(sub, kind, when=None, payment_id=None, amount=117882):
    t = int((when or timezone.now()).timestamp())
    ent = {"id": sub.provider_subscription_id, "current_start": t, "current_end": t + 30 * 86400}
    payload = {"subscription": {"entity": ent}}
    if payment_id:
        payload["payment"] = {"entity": {"id": payment_id, "amount": amount, "status": "captured", "created_at": t,
                                         "email": "client@example.test", "card": {"last4": "1111"}}}  # fmt: skip
    return {"event": kind, "created_at": t, "payload": payload}


# ------------------------------------------------------------------------------- plans & limits


def test_plans_are_in_the_database_and_free_applies_without_subscription(world):
    data = client_for(world["owner_a"]).get(URL).json()
    assert [p["code"] for p in data["plans"]] == ["free", "solo", "pro", "chamber", "ai_addon"]
    assert data["base"] is None and data["limits"] == Plan.objects.get(code="free").limits
    assert data["can_manage"] is True and "billing" in data
    junior = client_for(world["junior_a"]).get(URL).json()
    assert junior["can_manage"] is False and "billing" not in junior  # juniors see the plan, not billing


def test_case_limit_is_enforced_on_the_server(world, enforce):
    set_limits(active_cases=2)
    make_case(world["chamber_a"], title="One")
    make_case(world["chamber_a"], title="Two", status="disposed")  # disposed cases do not count
    from .conftest import make_client
    from .test_cases import new_case_payload

    owner = client_for(world["owner_a"])
    client_a = make_client(world["chamber_a"])
    assert owner.post("/api/v1/cases/", new_case_payload(client_a), format="json").status_code == 201
    r = owner.post("/api/v1/cases/", new_case_payload(client_a), format="json")
    assert r.status_code == 403 and r.json()["code"] == "plan_limit"
    # re-opening a disposed case counts too
    disposed = world["chamber_a"].cases.get(title="Two")
    r = owner.patch(f"/api/v1/cases/{disposed.public_id}/", {"status": "active"}, format="json")
    assert r.status_code == 403 and r.json()["code"] == "plan_limit"
    # the other chamber is not affected
    other = client_for(world["owner_b"]).post(
        "/api/v1/cases/", new_case_payload(make_client(world["chamber_b"])), format="json"
    )
    assert other.status_code == 201


def test_junior_limit_counts_members_and_pending_invites(world, enforce):
    set_limits(juniors=2)  # chamber A already has one junior
    owner = client_for(world["owner_a"])
    r = owner.post(
        "/api/v1/chambers/current/invites/", {"email": "j2@example.test", "role": "junior"}, format="json"
    )
    assert r.status_code == 201, r.json()
    r = owner.post(
        "/api/v1/chambers/current/invites/", {"email": "j3@example.test", "role": "junior"}, format="json"
    )
    assert r.status_code == 403 and r.json()["code"] == "plan_limit"
    # staff are not juniors
    r = owner.post(
        "/api/v1/chambers/current/invites/", {"email": "staff@example.test", "role": "staff"}, format="json"
    )
    assert r.status_code == 201


def test_storage_limit_blocks_uploads(world, enforce):
    set_limits(storage_mb=0)
    case = make_case(world["chamber_a"])
    pdf = SimpleUploadedFile("a.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n")
    r = client_for(world["owner_a"]).post(
        f"/api/v1/cases/{case.public_id}/documents/", {"file": pdf}, format="multipart"
    )
    assert r.status_code == 403 and r.json()["code"] == "plan_limit"


def test_monthly_ai_questions_are_counted_and_capped(world, enforce):
    set_limits(ai_queries_month=2)
    chamber = world["chamber_a"]
    limits.consume(chamber, "ai_queries_month")
    limits.consume(chamber, "ai_queries_month")
    with pytest.raises(limits.PlanLimitReached):
        limits.consume(chamber, "ai_queries_month")
    assert UsageCounter.objects.get(chamber=chamber, metric="ai_queries_month").count == 2
    # the API refuses before any work starts
    r = client_for(world["owner_a"]).post("/api/v1/ai/sessions/", {"facts": "x" * 30, "question": "What applies?"},
                                          format="json")  # fmt: skip
    assert r.status_code == 403 and r.json()["code"] == "plan_limit"


def test_ocr_pages_are_recorded_and_left_is_reported(world, enforce):
    set_limits(ocr_pages_month=10)
    chamber = world["chamber_a"]
    assert limits.remaining(chamber, "ocr_pages_month") == 10
    limits.record(chamber, "ocr_pages_month", 7)
    assert limits.remaining(chamber, "ocr_pages_month") == 3
    from apps.utilities.views import clean_params

    assert "plan_pages_left" not in clean_params("ocr", {"plan_pages_left": 999})  # never from the request


def test_limits_not_enforced_when_switched_off(world, settings):
    settings.SUBSCRIPTIONS_ENFORCE_LIMITS = False
    set_limits(active_cases=0)
    limits.check(world["chamber_a"], "active_cases")  # no error


# ------------------------------------------------------------------------------- checkout and webhooks


def test_checkout_needs_billing_details_and_owner(world):
    r = client_for(world["owner_a"]).post(
        f"{URL}checkout/", {"plan": "pro", "period": "monthly"}, format="json"
    )
    assert r.status_code == 400 and r.json()["code"] == "billing_details_required"
    r = client_for(world["junior_a"]).post(
        f"{URL}checkout/", {"plan": "pro", "period": "monthly"}, format="json"
    )
    assert r.status_code == 403
    bad = client_for(world["owner_a"]).put(f"{URL}billing/", {"legal_name": "X Y", "state": "Maharashtra",
                                                               "gstin": "NOT-A-GSTIN"}, format="json")  # fmt: skip
    assert bad.status_code == 400 and "gstin" in bad.json()["errors"]
    r = client_for(world["owner_a"]).put(f"{URL}billing/", {"legal_name": "X Y", "state": "Maharashtra",
                                                             "gstin": "27abcde1234f1z5"}, format="json")  # fmt: skip
    assert r.status_code == 200 and r.json()["gstin"] == "27ABCDE1234F1Z5"


def test_plan_activates_only_after_verified_webhook_and_invoice_has_gst(world):
    owner = world["owner_a"]
    billing_details(owner)
    sub = subscribe(owner, "pro", pay=False)
    assert sub.status == "created"
    assert limits.limits_for(world["chamber_a"]) == Plan.objects.get(code="free").limits  # not yet
    r = client_for(owner).post(f"{URL}items/{sub.public_id}/simulate/", {"outcome": "success"}, format="json")
    assert r.json()["subscription"]["status"] == "active"
    assert limits.limits_for(world["chamber_a"])["juniors"] == 3
    inv = Invoice.objects.get(subscription=sub)
    # 999 + 18% = 1178.82; same state as the platform: CGST + SGST
    assert inv.total == Decimal("1178.82") and inv.taxable_amount == Decimal("999.00")
    assert inv.cgst == inv.sgst == Decimal("89.91") and inv.igst == 0
    assert inv.test_mode and inv.number.startswith("AA/") and inv.number.endswith("/000001")
    assert Notification.objects.filter(user=owner, kind="subscription.active").exists()
    ev = PaymentEvent.objects.filter(subscription=sub, event_type="subscription.charged").get()
    assert "card" not in json.dumps(ev.payload)  # only ids/amounts are stored


def test_other_state_buyer_gets_igst():
    assert billing.split_gst(Decimal("1178.82"), Decimal("18"), same_state=False)["igst"] == Decimal("179.82")
    parts = billing.split_gst(Decimal("100.00"), Decimal("18"), same_state=True)
    assert parts["taxable_amount"] + parts["cgst"] + parts["sgst"] == Decimal("100.00")


def test_forged_webhook_is_rejected_and_not_stored(world, api):
    billing_details(world["owner_a"])
    sub = subscribe(world["owner_a"], pay=False)
    r = signed_post(api, event(sub, "subscription.activated"), "evt_forged", secret_ok=False)
    assert r.status_code == 400
    assert not PaymentEvent.objects.filter(event_id="evt_forged").exists()  # cannot block the real id
    sub.refresh_from_db()
    assert sub.status == "created"
    assert AuditEvent.objects.filter(action="payment.webhook_rejected").exists()
    # unsigned
    r = api.post(WEBHOOK, data=b"{}", content_type="application/json")
    assert r.status_code == 400


def test_duplicate_and_late_webhooks(world, api):
    billing_details(world["owner_a"])
    sub = subscribe(world["owner_a"], pay=False)
    charged = event(sub, "subscription.charged", payment_id="pay_1")
    assert signed_post(api, charged, "evt_1").json()["result"] == "applied"
    assert signed_post(api, charged, "evt_1").json()["result"] == "duplicate"  # same delivery again
    assert Invoice.objects.filter(provider_payment_id="pay_1").count() == 1
    sub.refresh_from_db()
    assert sub.status == "active"
    # an old "cancelled" arriving late does not undo the newer state
    old = event(sub, "subscription.cancelled", when=timezone.now() - dt.timedelta(hours=2))
    assert signed_post(api, old, "evt_old").json()["result"] == "late"
    sub.refresh_from_db()
    assert sub.status == "active"
    # a payment reported late still gets exactly one invoice
    late_charge = event(
        sub, "subscription.charged", when=timezone.now() - dt.timedelta(hours=3), payment_id="pay_0"
    )
    assert signed_post(api, late_charge, "evt_late_charge").json()["result"] == "late"
    assert Invoice.objects.filter(provider_payment_id="pay_0").count() == 1
    # unknown subscription: acknowledged, ignored
    other = Subscription(provider_subscription_id="sub_unknown")
    assert signed_post(api, event(other, "subscription.activated"), "evt_x").json()["result"] == "ignored"


def test_failed_payment_does_not_activate(world):
    owner = world["owner_a"]
    billing_details(owner)
    sub = subscribe(owner, pay=False)
    r = client_for(owner).post(f"{URL}items/{sub.public_id}/simulate/", {"outcome": "failure"}, format="json")
    assert r.json()["subscription"]["status"] == "created"
    assert Notification.objects.filter(user=owner, kind="subscription.payment_failed").exists()
    assert limits.live(world["chamber_a"], "base") is None


def test_upgrade_replaces_the_current_plan_when_paid(world):
    owner = world["owner_a"]
    billing_details(owner)
    solo = subscribe(owner, "solo")
    pro = subscribe(owner, "pro")
    solo.refresh_from_db()
    assert pro.status == "active" and solo.status == "cancelled"
    assert (
        Subscription.objects.filter(
            chamber=world["chamber_a"], kind="base", status__in=Subscription.LIVE
        ).count()
        == 1
    )
    assert Invoice.objects.filter(chamber=world["chamber_a"]).count() == 2


def test_downgrade_waits_for_the_period_end(world):
    owner = world["owner_a"]
    billing_details(owner)
    pro = subscribe(owner, "pro")
    solo = subscribe(owner, "solo")
    pro.refresh_from_db()
    assert solo.status == "authenticated" and solo.starts_at == pro.current_period_end
    assert pro.status == "active" and pro.cancel_at_period_end  # stops renewing; still in force
    assert limits.limits_for(world["chamber_a"])["juniors"] == 3
    later = pro.current_period_end + dt.timedelta(hours=1)
    billing.housekeeping(now=later)
    pro.refresh_from_db()
    solo.refresh_from_db()
    assert pro.status == "cancelled" and solo.status == "active"
    assert limits.limits_for(world["chamber_a"])["juniors"] == 1
    assert not Notification.objects.filter(
        user=owner, kind="subscription.ended"
    ).exists()  # not "now on Free"


def test_cancel_runs_to_period_end_then_free(world):
    owner = world["owner_a"]
    billing_details(owner)
    sub = subscribe(owner, "pro")
    r = client_for(owner).post(f"{URL}items/{sub.public_id}/cancel/", format="json")
    assert r.status_code == 200 and r.json()["cancel_at_period_end"] is True
    assert limits.limits_for(world["chamber_a"])["juniors"] == 3  # paid period continues
    assert client_for(owner).post(f"{URL}items/{sub.public_id}/cancel/", format="json").status_code == 400
    billing.housekeeping(now=sub.current_period_end + dt.timedelta(minutes=1))
    sub.refresh_from_db()
    assert sub.status == "cancelled"
    assert limits.limits_for(world["chamber_a"]) == Plan.objects.get(code="free").limits
    assert Notification.objects.filter(user=owner, kind="subscription.ended").exists()


def test_unrenewed_subscription_expires_after_grace(world):
    billing_details(world["owner_a"])
    sub = subscribe(world["owner_a"], "pro")
    billing.housekeeping(now=sub.current_period_end + dt.timedelta(days=1))
    sub.refresh_from_db()
    assert sub.status == "active"  # within the 3-day grace for a late renewal
    billing.housekeeping(now=sub.current_period_end + dt.timedelta(days=4))
    sub.refresh_from_db()
    assert sub.status == "expired"


def test_addon_adds_to_base_limits(world):
    billing_details(world["owner_a"])
    subscribe(world["owner_a"], "solo")
    subscribe(world["owner_a"], "ai_addon")
    got = limits.limits_for(world["chamber_a"])
    assert got["ai_queries_month"] == 100 + 500 and got["juniors"] == 1


def test_invoices_are_owner_only_and_pdf_downloads(world, monkeypatch):
    billing_details(world["owner_a"])
    sub = subscribe(world["owner_a"], "pro")
    inv = Invoice.objects.get(subscription=sub)
    html = invoice_pdf.invoice_html(inv)
    assert "TEST MODE" in html and "not a tax invoice" in html and "CGST" in html
    monkeypatch.setattr(invoice_pdf, "html_to_pdf", lambda *a, **k: b"%PDF-1.4 fake")
    data = client_for(world["owner_a"]).get(f"{URL}invoices/").json()
    assert data["invoices"][0]["number"] == inv.number and data["payments"][0]["outcome"] == "paid"
    r = client_for(world["owner_a"]).get(f"{URL}invoices/{inv.public_id}/pdf/")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert client_for(world["owner_b"]).get(f"{URL}invoices/{inv.public_id}/pdf/").status_code == 404
    assert client_for(world["junior_a"]).get(f"{URL}invoices/").status_code == 403


def test_invoice_numbers_are_sequential_per_financial_year(world):
    billing_details(world["owner_a"])
    subscribe(world["owner_a"], "solo")
    subscribe(world["owner_a"], "pro")
    numbers = sorted(Invoice.objects.values_list("number", flat=True))
    assert [n[-6:] for n in numbers] == ["000001", "000002"]
    assert billing.financial_year(dt.datetime(2027, 3, 31, 12, tzinfo=dt.UTC)) == "2026-27"
    assert billing.financial_year(dt.datetime(2027, 4, 1, 12, tzinfo=dt.UTC)) == "2027-28"


def test_simulated_checkout_is_refused_outside_demo(world, settings):
    billing_details(world["owner_a"])
    sub = subscribe(world["owner_a"], pay=False)
    settings.PAYMENTS_SIMULATED_ALLOWED = False
    r = client_for(world["owner_a"]).post(f"{URL}items/{sub.public_id}/simulate/", format="json")
    assert r.status_code == 404


def test_razorpay_without_keys_gives_a_clear_error(world, settings):
    settings.PAYMENTS_PROVIDER = "razorpay"
    settings.RAZORPAY_KEY_ID = settings.RAZORPAY_KEY_SECRET = ""
    billing_details(world["owner_a"])
    r = client_for(world["owner_a"]).post(
        f"{URL}checkout/", {"plan": "pro", "period": "monthly"}, format="json"
    )
    assert r.status_code == 400 and r.json()["code"] == "provider_error"


def test_directory_order_is_independent_of_plan(db, api, settings):
    """Free and paid advocates are listed equally (A6.5, D-088 extended for real plans)."""
    from apps.directory import ordering

    from .test_client_door import advocate

    settings.FEATURE_PUBLIC_DIRECTORY = True

    users = [advocate(f"adv{i}@example.test", f"Adv {i}") for i in range(6)]
    before = [a["public_id"] for a in api.get("/api/v1/directory/advocates/").json()["results"]]
    for i, u in enumerate(users[:3]):
        chamber = make_chamber(u, f"Chamber {i}")
        BillingProfile.objects.create(chamber=chamber, legal_name=u.full_name, state="Maharashtra")
        subscribe(u, ["chamber", "pro", "solo"][i])
    assert Subscription.objects.filter(status="active").count() == 3
    after = [a["public_id"] for a in api.get("/api/v1/directory/advocates/").json()["results"]]
    assert after == before
    assert "subscription" not in json.dumps(api.get("/api/v1/directory/advocates/").json()).lower()
    import inspect

    assert "subscriptions" not in inspect.getsource(ordering)


def test_juniors_cannot_join_over_the_limit(world, enforce):
    """The plan may change between invitation and acceptance."""
    set_limits(juniors=5)
    owner = client_for(world["owner_a"])
    assert owner.post("/api/v1/chambers/current/invites/", {"email": "new.junior@example.test", "role": "junior"},
                      format="json").status_code == 201  # fmt: skip
    set_limits(juniors=1)
    newbie = make_user("new.junior@example.test", account_type="junior")
    from apps.chambers.models import Invite

    inv = Invite.objects.get(email="new.junior@example.test")
    import hashlib
    import secrets

    token = secrets.token_urlsafe(32)
    inv.token_hash = hashlib.sha256(token.encode()).hexdigest()
    inv.save()
    r = client_for(newbie).post("/api/v1/invites/accept/", {"token": token}, format="json")
    assert r.status_code == 403 and r.json()["code"] == "plan_limit"
    assert not world["chamber_a"].memberships.filter(user=newbie, role=Role.JUNIOR).exists()
