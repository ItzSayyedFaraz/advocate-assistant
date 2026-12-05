"""Phase 11 security regression: every API route that takes an id, tried against another chamber's
records; junior escalation; file access; forged webhooks; booking race (PROMPT Phase 11)."""

import datetime as dt
import json
import threading

import pytest
from django.db import connection
from django.urls import URLPattern, URLResolver, get_resolver
from django.utils import timezone

from apps.accounts.models import AccountType
from apps.clients.models import Payment
from apps.core import signed_links
from apps.hearings.models import Hearing
from apps.privacy.export import _chamber_models
from apps.subscriptions import providers

from .conftest import PASSWORD, client_for, make_case, make_client, make_user
from .test_documents import post_doc
from .test_subscriptions import billing_details, subscribe

METHODS = ("get", "post", "put", "patch", "delete")
OK_REFUSALS = {403, 404, 405}


@pytest.fixture(autouse=True)
def _run_on_commit_now(monkeypatch):
    monkeypatch.setattr("django.db.transaction.on_commit", lambda func, using=None, robust=False: func())


def _routes(patterns=None, prefix=""):
    for p in patterns if patterns is not None else get_resolver().url_patterns:
        if isinstance(p, URLResolver):
            yield from _routes(p.url_patterns, prefix + str(p.pattern))
        elif isinstance(p, URLPattern):
            route = prefix + str(p.pattern)
            if route.startswith("api/v1/") and "<uuid:" in route:
                yield route, p.callback


@pytest.fixture
def chamber_a(world):
    """Chamber A with one record of most kinds, made through the API as a real owner would."""
    owner_user = world["owner_a"]
    owner = client_for(owner_user)
    client = make_client(world["chamber_a"], "A's client (synthetic)")
    case = make_case(world["chamber_a"], "A's case (synthetic)", client=client)
    case.assigned_members.add(world["m_junior_a"])
    Hearing.objects.create(chamber=world["chamber_a"], case=case, hearing_date="2031-01-10")
    Payment.objects.create(chamber=world["chamber_a"], client=client, case=case, date="2030-11-01", amount=100,
                           mode="cash", receipt_number=1)  # fmt: skip
    assert (
        owner.post(
            f"/api/v1/cases/{case.public_id}/notes/", {"body": "Private note"}, format="json"
        ).status_code
        == 201
    )
    assert post_doc(owner, case, name="plaint.pdf").status_code == 201
    assert owner.post("/api/v1/tasks/", {"title": "File reply", "case": str(case.public_id),
                                          "assignee": str(world["m_junior_a"].public_id)}, format="json").status_code == 201  # fmt: skip
    assert owner.post(f"/api/v1/cases/{case.public_id}/records/", {"title": "Written statement",
                      "content": {"blocks": [{"id": "b1", "text": "The plaintiff states (synthetic)."}]}}, format="json").status_code in (200, 201)  # fmt: skip
    assert (
        owner.post(f"/api/v1/cases/{case.public_id}/drafts/", {"title": "Draft"}, format="json").status_code
        == 201
    )
    assert owner.post("/api/v1/chambers/current/invites/", {"email": "new.junior@example.test", "role": "junior"},
                      format="json").status_code in (200, 201)  # fmt: skip
    billing_details(owner_user)
    subscribe(owner_user, plan="solo")
    t = owner.post(
        "/api/v1/support/tickets/",
        {"category": "technical", "subject": "Help with dates", "body": "Something looks wrong."},
        format="json",
    )
    assert t.status_code == 201, t.content
    assert owner.post("/api/v1/chamber/support-access/", {"hours": 1, "reason": "", "ticket": t.json()["public_id"]},
                      format="json").status_code == 201  # fmt: skip
    assert owner.post("/api/v1/privacy/exports/", {"scope": "chamber"}, format="json").status_code == 201
    return {"case": case, "client": client}


def _chamber_ids(chamber) -> list[str]:
    ids = []
    for model, lookup in _chamber_models():
        if any(f.name == "public_id" for f in model._meta.concrete_fields):
            ids += [
                str(x)
                for x in model._default_manager.filter(**{lookup: chamber}).values_list(
                    "public_id", flat=True
                )[:2]
            ]
    return ids


@pytest.mark.parametrize("who", ["owner_b", "junior_b", "client"])
def test_no_route_reaches_another_chambers_records(world, chamber_a, who):
    from apps.privacy.models import DataExport

    ids = _chamber_ids(world["chamber_a"]) + [
        str(e.public_id) for e in DataExport.objects.filter(user=world["owner_a"])
    ]
    assert len(ids) >= 15, ids  # the fixture really made a varied chamber
    api = client_for(world[who])
    failures = []
    routes = list(_routes())
    assert len(routes) > 60
    for route, callback in routes:
        view = getattr(callback, "view_class", None) or getattr(callback, "cls", None)
        methods = [m for m in METHODS if view is None or hasattr(view, m)]
        n = route.count("<")
        for pid in ids:
            path = "/" + route
            for _ in range(n):
                start = path.index("<")
                path = path[:start] + pid + path[path.index(">", start) + 1 :]
            for m in methods:
                r = getattr(api, m)(path, {}, format="json")
                if r.status_code not in OK_REFUSALS:
                    failures.append((m.upper(), route, r.status_code))
    assert not sorted(set(failures)), sorted(set(failures))[:20]


@pytest.mark.parametrize(
    "method,url,body",
    [
        (
            "patch",
            "/api/v1/chambers/current/members/{m_junior_a}/",
            {"permissions": {"fees.view": True, "reviews.approve": True}},
        ),
        ("patch", "/api/v1/chambers/current/members/{m_junior_a}/", {"role": "owner"}),
        ("post", "/api/v1/chambers/current/invites/", {"email": "x@example.test", "role": "junior"}),
        ("put", "/api/v1/subscription/billing/", {"legal_name": "Junior", "state": "Maharashtra"}),
        ("post", "/api/v1/subscription/checkout/", {"plan": "pro", "period": "monthly"}),
        ("post", "/api/v1/chamber/support-access/", {"hours": 72, "reason": "x"}),
        ("put", "/api/v1/ai/feedback-sharing/", {"enabled": True}),
        ("post", "/api/v1/privacy/exports/", {"scope": "chamber"}),
        ("get", "/api/v1/admin/overview/", {}),
        ("get", "/api/v1/admin/users/", {}),
        ("put", "/api/v1/admin/billing-settings/", {"legal_name": "x"}),
    ],
)
def test_junior_cannot_escalate(world, method, url, body):
    path = url.format(m_junior_a=world["m_junior_a"].public_id)
    r = getattr(client_for(world["junior_a"]), method)(path, body, format="json")
    assert r.status_code in (400, 403, 404), (path, r.status_code, r.content[:200])
    if r.status_code == 400:  # refused for the right reason, not merely a missing field
        assert r.json()["code"] in {"owner_only", "permission_denied"}, r.json()
    world["m_junior_a"].refresh_from_db()
    assert world["m_junior_a"].role == "junior"
    assert not world["m_junior_a"].permissions.get("fees.view")


# ------------------------------------------------------------------------------------ files


def test_signed_links_are_personal_tamper_proof_and_end_with_access(world, chamber_a, settings):
    from apps.documents.models import DocumentVersion

    v = DocumentVersion.objects.get(document__chamber=world["chamber_a"])
    junior = client_for(world["junior_a"])
    url = junior.get(f"/api/v1/document-versions/{v.public_id}/link/").json()["url"]
    assert junior.get(url).status_code == 200
    # another person, even in the same chamber, cannot use it
    assert client_for(world["owner_b"]).get(url).status_code == 404
    # changing one character breaks it
    token = url.rstrip("/").rsplit("/", 1)[-1]
    forged = url.replace(token, token[:-2] + ("AA" if token[-2:] != "AA" else "BB"))
    assert junior.get(forged).status_code == 404
    # a token signed for someone else's id is refused
    assert junior.get(signed_links.make("doc", v.public_id, world["owner_b"])).status_code == 404
    # suspended membership or a closing chamber ends access at once
    world["m_junior_a"].status = "suspended"
    world["m_junior_a"].save()
    assert junior.get(url).status_code == 404
    world["m_junior_a"].status = "active"
    world["m_junior_a"].save()
    world["chamber_a"].closing_due_at = timezone.now() + dt.timedelta(days=30)
    world["chamber_a"].save()
    assert junior.get(url).status_code == 404
    # expired
    world["chamber_a"].closing_due_at = None
    world["chamber_a"].save()
    settings.SIGNED_LINK_MAX_AGE = -1
    assert junior.get(url).status_code == 404


def test_other_chamber_cannot_get_any_file(world, chamber_a):
    from apps.documents.models import DocumentVersion
    from apps.subscriptions.models import Invoice

    b = client_for(world["owner_b"])
    v = DocumentVersion.objects.get(document__chamber=world["chamber_a"])
    assert b.get(f"/api/v1/document-versions/{v.public_id}/link/").status_code == 404
    inv = Invoice.objects.get(chamber=world["chamber_a"])
    assert b.get(f"/api/v1/subscription/invoices/{inv.public_id}/pdf/").status_code == 404
    pay = Payment.objects.get(chamber=world["chamber_a"])
    assert b.get(f"/api/v1/payments/{pay.public_id}/receipt/").status_code == 404
    # logged out: nothing
    from rest_framework.test import APIClient

    anon = APIClient()
    assert anon.get(f"/api/v1/document-versions/{v.public_id}/link/").status_code == 403
    assert anon.get(f"/api/v1/subscription/invoices/{inv.public_id}/pdf/").status_code == 403


# ------------------------------------------------------------------------------------ webhooks

WEBHOOK = "/api/v1/payments/webhook/razorpay/"


def _event(sub_id: str, kind="subscription.activated"):
    t = int(timezone.now().timestamp())
    return {"event": kind, "created_at": t,
            "payload": {"subscription": {"entity": {"id": sub_id, "current_start": t, "current_end": t + 86400 * 30}}}}  # fmt: skip


@pytest.mark.parametrize("case_", ["no_signature", "wrong_secret", "body_changed", "too_big"])
def test_forged_webhooks_change_nothing(world, case_, api):
    from apps.subscriptions.models import PaymentEvent, Subscription

    billing_details(world["owner_a"])
    sub = subscribe(world["owner_a"], plan="pro", pay=False)
    body = json.dumps(_event(sub.provider_subscription_id)).encode()
    headers = {"HTTP_X_RAZORPAY_SIGNATURE": providers.sign(body), "HTTP_X_RAZORPAY_EVENT_ID": "evt_forged_1"}
    if case_ == "no_signature":
        headers.pop("HTTP_X_RAZORPAY_SIGNATURE")
    elif case_ == "wrong_secret":
        import hashlib
        import hmac

        headers["HTTP_X_RAZORPAY_SIGNATURE"] = hmac.new(b"guessed-secret", body, hashlib.sha256).hexdigest()
    elif case_ == "body_changed":
        body = body.replace(b"subscription.activated", b"subscription.charged")
    elif case_ == "too_big":
        body = body[:-1] + b',"pad":"' + b"x" * (1024 * 1024 + 10) + b'"}'
        headers["HTTP_X_RAZORPAY_SIGNATURE"] = providers.sign(body)
    r = api.post(WEBHOOK, data=body, content_type="application/json", **headers)
    assert r.status_code in (400, 413), (case_, r.status_code)
    sub.refresh_from_db()
    assert sub.status == Subscription.Status.CREATED
    assert not PaymentEvent.objects.filter(event_id="evt_forged_1", signature_valid=True).exists()


def test_replayed_webhook_applies_once(world, api):
    from apps.subscriptions.models import Invoice

    billing_details(world["owner_a"])
    sub = subscribe(world["owner_a"], plan="pro", pay=False)
    ev = _event(sub.provider_subscription_id, "subscription.charged")
    t = ev["created_at"]
    ev["payload"]["payment"] = {
        "entity": {"id": "pay_replay", "amount": 117882, "status": "captured", "created_at": t}
    }
    body = json.dumps(ev).encode()
    for _ in range(3):
        r = api.post(WEBHOOK, data=body, content_type="application/json",
                     HTTP_X_RAZORPAY_SIGNATURE=providers.sign(body), HTTP_X_RAZORPAY_EVENT_ID="evt_replay")  # fmt: skip
        assert r.status_code == 200
    assert Invoice.objects.filter(provider_payment_id="pay_replay").count() == 1
    # without an event id the body's hash is the key, so a repeat is still applied once
    for _ in range(2):
        r = api.post(
            WEBHOOK,
            data=body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=providers.sign(body),
        )
        assert r.status_code == 200
    assert Invoice.objects.filter(provider_payment_id="pay_replay").count() == 1


# ------------------------------------------------------------------------------------ booking race


@pytest.fixture
def advocate_with_hours(db):
    from apps.accounts.models import AdvocateProfile
    from apps.appointments.models import AvailabilityRule

    adv = make_user("race.advocate@example.test", AccountType.ADVOCATE)
    AdvocateProfile.objects.filter(user=adv).update(enrolment_date="2015-01-01", listed_in_directory=True,
                                                    consultation_modes=["online"])  # fmt: skip
    for weekday in range(7):
        AvailabilityRule.objects.create(
            advocate=adv,
            weekday=weekday,
            start_time="10:00",
            end_time="13:00",
            slot_minutes=30,
            modes=["online"],
        )
    return adv


def _next_slot(adv):
    from apps.appointments import services

    day = timezone.localdate() + dt.timedelta(days=2)
    return services.slots(adv, day, 1)[0]


def test_race_past_the_availability_check_is_stopped_by_the_database(advocate_with_hours, monkeypatch):
    """Two requests both pass "is it free?" before either saves: the second must still fail cleanly."""
    from rest_framework.exceptions import ValidationError

    from apps.appointments import services
    from apps.appointments.models import Appointment

    slot = _next_slot(advocate_with_hours)
    c1 = make_user("race.c1@example.test", AccountType.CLIENT)
    c2 = make_user("race.c2@example.test", AccountType.CLIENT)
    services.hold(advocate_with_hours, c1, slot["start"], "online")
    monkeypatch.setattr(services, "find_slot", lambda adv, start, mode: slot)  # the stale check says "free"
    with pytest.raises(ValidationError) as exc:
        services.hold(advocate_with_hours, c2, slot["start"], "online")
    assert exc.value.get_codes() == {"start": ["slot_taken"]}
    assert Appointment.objects.filter(advocate=advocate_with_hours, start=slot["start"]).count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_clients_booking_the_same_slot_at_once(advocate_with_hours):
    """Real threads; needs PostgreSQL row locks (CI). SQLite serialises the whole database instead."""
    if connection.vendor != "postgresql":
        pytest.skip("concurrency test runs on PostgreSQL (CI)")
    from apps.appointments import services
    from apps.appointments.models import Appointment

    slot = _next_slot(advocate_with_hours)
    clients = [make_user(f"race.t{i}@example.test", AccountType.CLIENT) for i in range(6)]
    results, barrier = [], threading.Barrier(len(clients))

    def book(client):
        from django.db import connections

        barrier.wait()
        try:
            services.hold(advocate_with_hours, client, slot["start"], "online")
            results.append("ok")
        except Exception as exc:
            results.append(exc.get_codes() if hasattr(exc, "get_codes") else type(exc).__name__)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=book, args=(c,)) for c in clients]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("ok") == 1, results
    assert Appointment.objects.filter(advocate=advocate_with_hours, start=slot["start"]).count() == 1


def test_login_is_rate_limited(db, api):
    make_user("brute@example.test")
    codes = [api.post("/api/v1/auth/login/", {"email": "brute@example.test", "password": "wrong"}, format="json").status_code
             for _ in range(12)]  # fmt: skip
    assert codes[-1] in (403, 429)
    # the right password is refused while locked
    r = api.post("/api/v1/auth/login/", {"email": "brute@example.test", "password": PASSWORD}, format="json")
    assert r.status_code in (403, 429)
