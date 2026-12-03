"""Phase 6: public directory (flag, opt-in, neutral order), triage, appointments, chat, dashboard."""

import datetime as dt
import inspect
import json
from zoneinfo import ZoneInfo

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import AccountType, AdvocateProfile, VerificationStatus
from apps.appointments import services as booking
from apps.appointments.models import Appointment
from apps.core.models import Court, PracticeArea
from apps.directory import ordering, triage
from apps.directory.models import ProblemDescription
from apps.notifications.models import Notification

from .conftest import client_for, make_user

IST = ZoneInfo("Asia/Kolkata")
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


@pytest.fixture(autouse=True)
def _open(settings):
    settings.FEATURE_PUBLIC_DIRECTORY = True


def advocate(email, name, *, district="Pune", areas=("family",), years=10, listed=True, languages=("mr", "en"),
             modes=("online", "in_person"), verified=False, fee=None, courts=("district-pune",)):  # fmt: skip
    user = make_user(email, full_name=name)
    today = timezone.localdate()
    profile, _ = AdvocateProfile.objects.update_or_create(
        user=user,
        defaults=dict(
            enrolment_number=f"MAH/{abs(hash(email)) % 9999}/2010",
            enrolment_date=today.replace(year=today.year - years) - dt.timedelta(days=1),
            district=district,
            city=district,
            languages=list(languages),
            consultation_modes=list(modes),
            contact_phone="9876543210",
            contact_email=f"office.{email}",
            office_address="12, Court Road",
            consultation_fee=fee,
            listed_in_directory=listed,
            verification_status=VerificationStatus.VERIFIED if verified else VerificationStatus.UNVERIFIED,
        ),
    )
    profile.practice_areas.set(PracticeArea.objects.filter(code__in=areas))
    profile.courts.set(Court.objects.filter(code__in=courts))
    return user


def next_weekday(weekday: int) -> dt.date:
    today = timezone.localdate()
    days = (weekday - today.weekday()) % 7 or 7
    return today + dt.timedelta(days=days)


def open_hours(api, weekday=0):
    r = api.put(
        "/api/v1/me/availability/",
        {
            "rules": [
                {
                    "weekday": weekday,
                    "start_time": "17:00",
                    "end_time": "19:00",
                    "slot_minutes": 30,
                    "modes": ["online", "in_person"],
                }
            ]
        },
        format="json",
    )
    assert r.status_code == 200, r.json()


def at(day: dt.date, hh: int, mm: int = 0) -> dt.datetime:
    return dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=IST)


@pytest.fixture
def people(db):
    adv = advocate("meera@example.test", "Adv. Meera Joshi", fee="1000.00")
    client = make_user("ramesh@example.test", AccountType.CLIENT, full_name="Ramesh Patil")
    other_client = make_user("sunita@example.test", AccountType.CLIENT, full_name="Sunita More")
    open_hours(client_for(adv))
    return {"adv": adv, "client": client, "other_client": other_client}


# --- directory -------------------------------------------------------------------------------
def test_directory_is_behind_the_flag(people, settings, api):
    settings.FEATURE_PUBLIC_DIRECTORY = False
    assert api.get("/api/v1/site/config/").json() == {"public_directory": False}
    adv = people["adv"].public_id
    for url in (
        "/api/v1/directory/advocates/",
        f"/api/v1/directory/advocates/{adv}/",
        f"/api/v1/directory/advocates/{adv}/slots/",
    ):
        assert api.get(url).status_code == 404
    assert api.post("/api/v1/directory/triage/", {"text": "divorce"}, format="json").status_code == 404
    c = client_for(people["client"])
    assert c.post("/api/v1/appointments/hold/", {}, format="json").status_code == 404
    settings.FEATURE_PUBLIC_DIRECTORY = True
    assert api.get("/api/v1/site/config/").json() == {"public_directory": True}
    assert api.get("/api/v1/directory/advocates/").status_code == 200


def test_listing_is_opt_in_and_profiles_are_factual_without_contact(people, api):
    advocate("hidden@example.test", "Adv. Not Listed", listed=False)
    data = api.get("/api/v1/directory/advocates/").json()
    assert [a["full_name"] for a in data["results"]] == ["Adv. Meera Joshi"]
    profile = data["results"][0]
    assert profile["years_of_experience"] == 10 and profile["verified"] is False
    for private in ("contact_phone", "contact_email", "office_address", "pincode", "phone", "email"):
        assert private not in profile
    for forbidden in ("rating", "reviews", "rank", "plan"):
        assert forbidden not in json.dumps(profile)
    detail = api.get(f"/api/v1/directory/advocates/{profile['public_id']}/").json()
    assert detail["consultation_fee"] == "1000.00" and "directly to the advocate" in detail["fee_note"]


def test_listing_needs_the_facts_clients_filter_on(db):
    user = make_user("new@example.test", full_name="Adv. New")
    api = client_for(user)
    r = api.patch("/api/v1/advocate-profile/", {"listed_in_directory": True}, format="json")
    assert r.status_code == 400 and "listed_in_directory" in r.json()["errors"]
    r = api.patch(
        "/api/v1/advocate-profile/",
        {
            "listed_in_directory": True,
            "enrolment_date": "2015-06-01",
            "district": "Pune",
            "practice_areas": ["civil"],
        },
        format="json",
    )
    assert r.status_code == 200, r.json()
    assert r.json()["listed_in_directory"] is True and r.json()["listed_at"]
    r = api.patch("/api/v1/advocate-profile/", {"listed_in_directory": False}, format="json")
    assert r.json()["listed_at"] is None


def test_filters(people, api):
    advocate("a2@example.test", "Adv. Criminal Nagpur", district="Nagpur", areas=("criminal",), years=3,
             languages=("hi",), modes=("in_person",), verified=True, courts=("district-nagpur",))  # fmt: skip

    def names(**q):
        return sorted(a["full_name"] for a in api.get("/api/v1/directory/advocates/", q).json()["results"])

    assert names(district="nagpur") == ["Adv. Criminal Nagpur"]
    assert names(practice_area="family") == ["Adv. Meera Joshi"]
    assert names(court="district-nagpur") == ["Adv. Criminal Nagpur"]
    assert names(language="hi") == ["Adv. Criminal Nagpur"]
    assert names(mode="online") == ["Adv. Meera Joshi"]
    assert names(min_experience=5) == ["Adv. Meera Joshi"]
    assert names(verified="true") == ["Adv. Criminal Nagpur"]
    assert names(available_within=14) == ["Adv. Meera Joshi"]  # only she has consultation hours
    assert names(q="meera") == ["Adv. Meera Joshi"]


def test_order_is_neutral_and_never_uses_plan_or_payment(db, api):
    """Free and paid advocates are listed equally (A6.1, A6.5)."""
    users = [
        advocate(f"adv{i}@example.test", f"Adv {i}", fee=str(i * 500), verified=i % 2 == 0) for i in range(8)
    ]
    expected = sorted(users, key=lambda u: ordering.rotation_key(u.public_id))
    got = [a["public_id"] for a in api.get("/api/v1/directory/advocates/").json()["results"]]
    assert got == [str(u.public_id) for u in expected]
    # Anything a paid plan could change (fee, verification, profile edits, sign-up order) does not move anyone
    for u in users:
        p = AdvocateProfile.objects.get(user=u)
        p.consultation_fee, p.qualifications = 99999, "Paid plan, premium"
        p.save()
    assert [a["public_id"] for a in api.get("/api/v1/directory/advocates/").json()["results"]] == got
    # The order module only uses the day and the advocate id, and never reads billing code
    source = inspect.getsource(ordering)
    assert "subscription" not in source.replace("Nothing about subscription", "").lower()
    assert "import apps.subscriptions" not in source and "from apps.subscriptions" not in source
    # Daily rotation: a different day gives a different (still neutral) order
    other_day = timezone.localdate() + dt.timedelta(days=1)
    profiles = list(AdvocateProfile.objects.filter(user__in=users).select_related("user"))
    assert ordering.neutral_order(profiles, day=other_day) != ordering.neutral_order(profiles)


def test_clients_district_comes_first(db, api):
    advocate("p1@example.test", "Adv Pune")
    advocate("n1@example.test", "Adv Nagpur", district="Nagpur")
    results = api.get("/api/v1/directory/advocates/", {"near": "Nagpur"}).json()["results"]
    assert results[0]["full_name"] == "Adv Nagpur"


# --- describe your problem ---------------------------------------------------------------------
def test_triage_suggests_areas_and_district_with_disclaimer(db, api):
    r = api.post(
        "/api/v1/directory/triage/",
        {"text": "माझ्या पतीने घटस्फोटाची नोटीस पाठवली, पोटगी हवी आहे. पुणे", "language": "mr"},
        format="json",
    )
    data = r.json()
    assert data["practice_areas"][0] == "family" and data["district"] == "Pune"
    assert data["disclaimer"] == "हे फक्त योग्य वकील शोधण्यासाठी मदत आहे. हा कायदेशीर सल्ला नाही."
    assert 2 <= len(data["follow_up"]) <= 4 and all(q["question"] for q in data["follow_up"])
    en = api.post(
        "/api/v1/directory/triage/",
        {"text": "My cheque bounce case, the cheque bounced twice"},
        format="json",
    ).json()
    assert en["practice_areas"][0] == "cheque-bounce" and en["disclaimer"].endswith("It is not legal advice.")
    nothing = api.post("/api/v1/directory/triage/", {"text": "hello"}, format="json").json()
    assert nothing["practice_areas"] == [] and any(q["key"] == "type" for q in nothing["follow_up"])
    assert ProblemDescription.objects.count() == 0  # triage alone stores nothing


def test_ollama_adapter_only_accepts_codes_from_our_list(db, settings, monkeypatch):
    settings.TRIAGE_ENGINE = "ollama"

    class Resp:
        def __init__(self, payload):
            self.payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"response": json.dumps(self.payload)}).encode()

    monkeypatch.setattr(
        triage.urllib.request,
        "urlopen",
        lambda req, timeout: Resp({"areas": ["property", "made-up", "civil"]}),
    )
    result = triage.triage("land dispute with neighbour")
    assert result.practice_areas == ["property", "civil"] and result.source == "ollama"

    def broken(req, timeout):
        raise OSError("connection refused")

    monkeypatch.setattr(triage.urllib.request, "urlopen", broken)
    result = triage.triage("police arrested my brother, need bail")
    assert result.source == "rules" and result.practice_areas[0] == "criminal"


def test_saved_problem_is_private_to_the_client(people):
    c = client_for(people["client"])
    r = c.post(
        "/api/v1/me/problems/",
        {"text": "Property partition with brothers in Satara", "language": "en", "answers": {"when": "2025"}},
        format="json",
    )
    assert r.status_code == 201, r.json()
    assert r.json()["suggested_practice_areas"][0] == "property" and r.json()["district"] == "Satara"
    assert "not legal advice" in r.json()["disclaimer"]
    assert client_for(people["other_client"]).get("/api/v1/me/problems/").json() == []
    assert (
        client_for(people["adv"]).post("/api/v1/me/problems/", {"text": "x"}, format="json").status_code
        == 403
    )


# --- availability & slots ----------------------------------------------------------------------
def test_availability_rules_and_free_slots(people, api):
    adv_api = client_for(people["adv"])
    r = adv_api.put(
        "/api/v1/me/availability/",
        {
            "rules": [
                {
                    "weekday": 0,
                    "start_time": "17:00",
                    "end_time": "19:00",
                    "slot_minutes": 30,
                    "modes": ["online"],
                },
                {
                    "weekday": 0,
                    "start_time": "18:00",
                    "end_time": "20:00",
                    "slot_minutes": 30,
                    "modes": ["online"],
                },
            ]
        },  # fmt: skip
        format="json",
    )
    assert r.status_code == 400 and r.json()["code"] == "overlap"
    monday = next_weekday(0)
    adv_api.put(
        "/api/v1/me/availability/",
        {
            "rules": [
                {
                    "weekday": 0,
                    "start_time": "17:00",
                    "end_time": "19:00",
                    "slot_minutes": 30,
                    "modes": ["online", "in_person"],
                }
            ],
            "days_off": [{"date": (monday + dt.timedelta(days=7)).isoformat(), "note": "Court vacation"}],
        },  # fmt: skip
        format="json",
    )
    slots = api.get(
        f"/api/v1/directory/advocates/{people['adv'].public_id}/slots/",
        {"from": monday.isoformat(), "days": 14},
    ).json()
    starts = [s["start"] for s in slots]
    assert len(starts) == 4  # 17:00, 17:30, 18:00, 18:30 on the first Monday; the second Monday is off
    assert starts[0] == at(monday, 17).isoformat()
    assert client_for(people["client"]).get("/api/v1/me/availability/").status_code == 403


# --- booking --------------------------------------------------------------------------------
def hold(api, adv, start, mode="online"):
    return api.post(
        "/api/v1/appointments/hold/",
        {"advocate": str(adv.public_id), "start": start.isoformat(), "mode": mode},
        format="json",
    )


def test_request_accept_shares_contact_and_video_link(people):
    adv, client = people["adv"], people["client"]
    c, a = client_for(client), client_for(adv)
    problem = c.post(
        "/api/v1/me/problems/", {"text": "Divorce and custody", "language": "en"}, format="json"
    ).json()
    start = at(next_weekday(0), 17, 30)
    r = hold(c, adv, start)
    assert r.status_code == 201, r.json()
    appt = r.json()
    assert appt["status"] == "held" and appt["fee_display"] == "1000.00"
    r = c.post(
        f"/api/v1/appointments/{appt['public_id']}/request/",
        {"note": "Need advice on custody", "problem": problem["public_id"]},
        format="json",
    )
    assert r.status_code == 200 and r.json()["status"] == "requested"
    assert r.json()["advocate"].get("phone") is None and r.json()["meeting_url"] == ""
    assert Notification.objects.filter(user=adv, kind="appointment_requested").exists()

    seen = a.get(f"/api/v1/appointments/{appt['public_id']}/").json()
    assert seen["problem"]["text"] == "Divorce and custody" and seen["note"] == "Need advice on custody"
    assert seen["client"]["email"] == "ramesh@example.test"
    assert (
        c.post(f"/api/v1/appointments/{appt['public_id']}/accept/", format="json").status_code == 403
    )  # client can't accept
    r = a.post(f"/api/v1/appointments/{appt['public_id']}/accept/", format="json")
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    mine = c.get(f"/api/v1/appointments/{appt['public_id']}/").json()
    assert mine["meeting_url"].startswith("https://meet.jit.si/AdvocateAssistant-")
    assert mine["advocate"]["phone"] == "9876543210"
    assert Notification.objects.filter(user=client, kind="appointment_accepted").exists()
    upcoming = c.get("/api/v1/appointments/", {"as": "client"}).json()
    assert [x["public_id"] for x in upcoming] == [appt["public_id"]]


def test_no_double_booking(people):
    adv = people["adv"]
    start = at(next_weekday(0), 18)
    assert hold(client_for(people["client"]), adv, start).status_code == 201
    r = hold(client_for(people["other_client"]), adv, start)
    assert r.status_code == 400 and r.json()["code"] == "slot_taken"
    # The database itself refuses a second active appointment at the same time
    with pytest.raises(IntegrityError), transaction.atomic():
        Appointment.objects.create(
            advocate=adv,
            client=people["other_client"],
            start=start,
            end=start + dt.timedelta(minutes=30),
            mode="online",
            status="requested",
        )
    # An expired hold frees the slot again
    Appointment.objects.filter(status="held").update(hold_expires_at=timezone.now() - dt.timedelta(minutes=1))
    assert hold(client_for(people["other_client"]), adv, start).status_code == 201


def test_hold_rules(people):
    adv, c = people["adv"], client_for(people["client"])
    monday = next_weekday(0)
    assert hold(c, adv, at(monday, 10)).json()["code"] == "slot_taken"  # outside consultation hours
    assert hold(client_for(adv), adv, at(monday, 17)).status_code == 403  # advocates don't book here
    appt = hold(c, adv, at(monday, 17)).json()
    Appointment.objects.filter(public_id=appt["public_id"]).update(
        hold_expires_at=timezone.now() - dt.timedelta(seconds=1)
    )
    r = c.post(f"/api/v1/appointments/{appt['public_id']}/request/", {"note": "x"}, format="json")
    assert r.status_code == 400 and r.json()["code"] == "hold_expired"
    # Someone else's saved problem can't be attached
    theirs = (
        client_for(people["other_client"])
        .post("/api/v1/me/problems/", {"text": "Theft"}, format="json")
        .json()
    )
    appt = hold(c, adv, at(monday, 17, 30)).json()
    r = c.post(
        f"/api/v1/appointments/{appt['public_id']}/request/", {"problem": theirs["public_id"]}, format="json"
    )
    assert r.status_code == 404


def test_propose_new_time_decline_and_cancel(people):
    adv, client = people["adv"], people["client"]
    c, a = client_for(client), client_for(adv)
    monday = next_weekday(0)
    appt = hold(c, adv, at(monday, 17)).json()
    c.post(f"/api/v1/appointments/{appt['public_id']}/request/", {"note": "hi"}, format="json")
    r = a.post(
        f"/api/v1/appointments/{appt['public_id']}/propose/",
        {"start": at(monday, 18, 30).isoformat(), "note": "Court till 6"},
        format="json",
    )
    assert r.status_code == 200 and r.json()["status"] == "proposed"
    assert (
        r.json()["start"] == at(monday, 18, 30).isoformat()
        and r.json()["original_start"] == at(monday, 17).isoformat()
    )
    r = c.post(f"/api/v1/appointments/{appt['public_id']}/respond/", {"agree": True}, format="json")
    assert r.json()["status"] == "accepted"
    r = c.post(f"/api/v1/appointments/{appt['public_id']}/cancel/", format="json")
    assert r.json()["status"] == "cancelled"
    assert Notification.objects.filter(user=adv, kind="appointment_cancelled").exists()
    # A declined request frees the slot
    appt2 = hold(c, adv, at(monday, 17)).json()
    c.post(f"/api/v1/appointments/{appt2['public_id']}/request/", {"note": "again"}, format="json")
    r = a.post(
        f"/api/v1/appointments/{appt2['public_id']}/decline/", {"reason": "Not my field"}, format="json"
    )
    assert r.json()["status"] == "declined"
    assert hold(client_for(people["other_client"]), adv, at(monday, 17)).status_code == 201


def test_reminders_are_sent_once(people):
    adv, client = people["adv"], people["client"]
    monday = next_weekday(0)
    appt = hold(client_for(client), adv, at(monday, 17)).json()
    client_for(client).post(
        f"/api/v1/appointments/{appt['public_id']}/request/", {"note": "x"}, format="json"
    )
    client_for(adv).post(f"/api/v1/appointments/{appt['public_id']}/accept/", format="json")
    day_before = at(monday, 17) - dt.timedelta(hours=20)
    assert booking.send_reminders(now=day_before) == 2
    assert booking.send_reminders(now=day_before + dt.timedelta(minutes=15)) == 0  # no duplicates
    assert booking.send_reminders(now=at(monday, 16, 30)) == 2  # one hour before
    assert Notification.objects.filter(kind="appointment_reminder").count() == 4


def test_outsiders_cannot_see_appointments(people):
    adv, client = people["adv"], people["client"]
    appt = hold(client_for(client), adv, at(next_weekday(0), 17)).json()
    other = advocate("other@example.test", "Adv. Other")
    for user in (people["other_client"], other):
        assert client_for(user).get(f"/api/v1/appointments/{appt['public_id']}/").status_code == 404
        assert (
            client_for(user)
            .post(f"/api/v1/appointments/{appt['public_id']}/cancel/", format="json")
            .status_code
            == 404
        )


# --- chat ------------------------------------------------------------------------------------
@pytest.fixture
def thread(people):
    c = client_for(people["client"])
    appt = hold(c, people["adv"], at(next_weekday(0), 17)).json()
    r = c.post(f"/api/v1/appointments/{appt['public_id']}/request/", {"note": "x"}, format="json")
    return r.json()["thread"], appt["public_id"]


def test_chat_messages_read_status_search_and_attachments(people, thread):
    tid, appt_id = thread
    c, a = client_for(people["client"]), client_for(people["adv"])
    r = c.post(f"/api/v1/chats/{tid}/messages/", {"body": "माझ्याकडे विक्री करार आहे"}, format="multipart")
    assert r.status_code == 201 and r.json()["read"] is False
    assert a.get("/api/v1/chats/").json()[0]["unread"] == 1
    # The notification never contains the message text
    note = Notification.objects.get(user=people["adv"], kind="chat_message")
    assert "विक्री" not in note.title + note.body
    a.get(f"/api/v1/chats/{tid}/messages/")  # reading marks it read
    assert a.get("/api/v1/chats/").json()[0]["unread"] == 0
    assert c.get(f"/api/v1/chats/{tid}/messages/").json()["messages"][0]["read"] is True

    r = a.post(
        f"/api/v1/chats/{tid}/messages/",
        {"body": "Please see the checklist", "file": SimpleUploadedFile("checklist.pdf", PDF)},
        format="multipart",
    )
    assert r.status_code == 201 and r.json()["attachment"]["name"] == "checklist.pdf"
    bad = a.post(
        f"/api/v1/chats/{tid}/messages/",
        {"file": SimpleUploadedFile("x.pdf", b"MZ not a pdf")},
        format="multipart",
    )
    assert bad.status_code == 400 and bad.json()["code"] == "file_type"
    assert a.post(f"/api/v1/chats/{tid}/messages/", {"body": "  "}, format="multipart").status_code == 400

    found = c.get(f"/api/v1/chats/{tid}/messages/", {"q": "checklist"}).json()["messages"]
    assert [m["body"] for m in found] == ["Please see the checklist"]
    msg_id = found[0]["public_id"]
    link = c.get(f"/api/v1/chat-messages/{msg_id}/link/").json()["url"]
    got = c.get(link)
    assert got.status_code == 200 and b"".join(got.streaming_content) == PDF

    # Dashboard shows the shared file and upcoming appointment
    dash = c.get("/api/v1/client/dashboard/").json()
    assert [f["name"] for f in dash["shared_files"]] == ["checklist.pdf"]
    assert dash["upcoming"][0]["public_id"] == appt_id and dash["unread_messages"] == 1

    # Outsiders: nothing
    for user in (people["other_client"], advocate("x@example.test", "Adv X")):
        o = client_for(user)
        assert o.get(f"/api/v1/chats/{tid}/messages/").status_code == 404
        assert o.post(f"/api/v1/chats/{tid}/messages/", {"body": "hi"}, format="multipart").status_code == 404
        assert o.get(f"/api/v1/chat-messages/{msg_id}/link/").status_code == 404
        assert o.get(link).status_code == 404
        assert o.get("/api/v1/chats/").json() == []


def test_closed_conversation_keeps_history_but_takes_no_new_messages(people, thread):
    tid, appt_id = thread
    c = client_for(people["client"])
    c.post(f"/api/v1/chats/{tid}/messages/", {"body": "first"}, format="multipart")
    client_for(people["adv"]).post(
        f"/api/v1/appointments/{appt_id}/decline/", {"reason": "busy"}, format="json"
    )
    r = c.post(f"/api/v1/chats/{tid}/messages/", {"body": "second"}, format="multipart")
    assert r.status_code == 400 and r.json()["code"] == "thread_closed"
    assert [m["body"] for m in c.get(f"/api/v1/chats/{tid}/messages/").json()["messages"]] == ["first"]
