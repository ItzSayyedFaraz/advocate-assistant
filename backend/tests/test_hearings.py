import datetime as dt
from urllib.parse import unquote

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.cases.models import TimelineEvent
from apps.hearings.models import Hearing
from apps.reminders.models import ClientMessageLog

from .conftest import client_for, make_case, make_client

pytestmark = pytest.mark.django_db
TODAY = timezone.localdate()


def d(days: int) -> str:
    return (TODAY + dt.timedelta(days=days)).isoformat()


@pytest.fixture
def case(world):
    client = make_client(world["chamber_a"], "श्री. रमेश पाटील", phone="98765 43210", language="mr")
    case = make_case(world["chamber_a"], "Patil vs. Joshi", client=client, court_case_number="RCS 12/2025")
    case.assigned_members.add(world["m_junior_a"])
    return case


def record(c, case, **data):
    return c.post(f"/api/v1/cases/{case.public_id}/hearings/", data, format="json")


def test_recording_a_hearing_schedules_the_next_date_and_updates_case(world, case):
    evidence = case.case_type.stages.get(name_en="Evidence")
    response = record(
        client_for(world["owner_a"]),  # juniors need approval by default (tested in test_reviews)
        case,
        hearing_date=d(0),
        purpose="Evidence",
        stage=evidence.id,
        what_happened="PW1 examined",
        next_date=d(14),
        next_purpose="Cross",
    )
    assert response.status_code == 201, response.json()
    case.refresh_from_db()
    assert case.next_hearing_date == TODAY + dt.timedelta(days=14)
    assert case.stage == evidence
    nxt = Hearing.objects.get(case=case, hearing_date=TODAY + dt.timedelta(days=14))
    assert nxt.purpose == "Cross" and not nxt.is_recorded
    kinds = set(TimelineEvent.objects.filter(case=case).values_list("kind", flat=True))
    assert {"hearing_recorded", "hearing_scheduled"} <= kinds or "hearing_recorded" in kinds


def test_editing_a_recorded_hearing_needs_a_reason_and_keeps_history(world, case):
    owner = client_for(world["owner_a"])
    h = record(owner, case, hearing_date=d(-1), what_happened="Adjourned", next_date=d(10)).json()
    url = f"/api/v1/hearings/{h['public_id']}/"
    no_reason = owner.patch(url, {"what_happened": "Adjourned at request of defendant"}, format="json")
    assert no_reason.status_code == 400 and no_reason.json()["code"] == "reason_required"
    ok = owner.patch(
        url, {"what_happened": "Adjourned at request of defendant", "change_reason": "Typo"}, format="json"
    )
    assert ok.status_code == 200 and ok.json()["version"] == 2
    versions = owner.get(f"{url}versions/").json()
    assert [v["version"] for v in versions] == [2, 1]
    assert versions[1]["snapshot"]["what_happened"] == "Adjourned"  # original never lost
    assert versions[0]["change_reason"] == "Typo"


def test_hearing_validation(world, case):
    owner = client_for(world["owner_a"])
    record(owner, case, hearing_date=d(0))
    dup = record(owner, case, hearing_date=d(0))
    assert dup.status_code == 400 and dup.json()["code"] == "hearing_exists"
    backwards = record(owner, case, hearing_date=d(3), next_date=d(1))
    assert backwards.status_code == 400 and "next_date" in backwards.json()["errors"]


def test_junior_without_hearing_permission_cannot_record(world, case):
    world["m_junior_a"].permissions["hearings.record"] = False
    world["m_junior_a"].save()
    assert record(client_for(world["junior_a"]), case, hearing_date=d(0)).status_code == 403


def test_order_copy_upload_and_download(world, case):
    owner = client_for(world["owner_a"])
    h = record(owner, case, hearing_date=d(0)).json()
    url = f"/api/v1/hearings/{h['public_id']}/order-copy/"
    bad = owner.post(url, {"file": SimpleUploadedFile("o.pdf", b"not a pdf")}, format="multipart")
    assert bad.status_code == 400
    ok = owner.post(url, {"file": SimpleUploadedFile("o.pdf", b"%PDF-1.4 order")}, format="multipart")
    assert ok.status_code == 200 and ok.json()["has_order_copy"] and ok.json()["version"] == 2
    response = owner.get(url)
    assert response.status_code == 200 and b"".join(response.streaming_content) == b"%PDF-1.4 order"
    assert client_for(world["owner_b"]).get(url).status_code == 404


def test_client_date_reminder_link_in_marathi(world, case):
    owner = client_for(world["owner_a"])
    h = record(owner, case, hearing_date=d(5), purpose="साक्ष").json()
    client = case.clients.first()
    response = owner.post(
        f"/api/v1/hearings/{h['public_id']}/client-message/",
        {"client": str(client.public_id), "channel": "whatsapp_link"},
        format="json",
    )
    assert response.status_code == 200, response.json()
    data = response.json()
    expected_date = (TODAY + dt.timedelta(days=5)).strftime("%d-%m-%Y")
    assert expected_date in data["text"] and "नमस्कार" in data["text"] and "पुणे" in data["text"]
    assert data["link"].startswith("https://wa.me/919876543210?text=")
    assert unquote(data["link"].split("text=")[1]) == data["text"]
    assert ClientMessageLog.objects.filter(client=client, channel="whatsapp_link").count() == 1
    assert TimelineEvent.objects.filter(case=case, kind="client_message_sent").exists()

    sms = owner.post(
        f"/api/v1/hearings/{h['public_id']}/client-message/",
        {"client": str(client.public_id), "channel": "sms_link", "language": "en"},
        format="json",
    )
    assert sms.json()["link"].startswith("sms:+919876543210?body=") and "Dear" in sms.json()["text"]


def test_client_message_rules(world, case):
    owner = client_for(world["owner_a"])
    h = record(owner, case, hearing_date=d(5)).json()
    url = f"/api/v1/hearings/{h['public_id']}/client-message/"
    stranger = make_client(world["chamber_a"], "Not on this case")
    assert (
        owner.post(url, {"client": str(stranger.public_id), "channel": "copy"}, format="json").status_code
        == 404
    )
    client = case.clients.first()
    client.phone = "12"
    client.save()
    no_phone = owner.post(url, {"client": str(client.public_id), "channel": "whatsapp_link"}, format="json")
    assert no_phone.json()["code"] == "no_phone"
    junior = client_for(world["junior_a"])  # default: messages.send_client off
    assert (
        junior.post(url, {"client": str(client.public_id), "channel": "copy"}, format="json").status_code
        == 403
    )


def test_calendar_shows_visible_hearings_in_range(world, case):
    owner = client_for(world["owner_a"])
    record(owner, case, hearing_date=d(2))
    record(owner, case, hearing_date=d(60))
    other = make_case(world["chamber_a"], "Not assigned")
    Hearing.objects.create(chamber=world["chamber_a"], case=other, hearing_date=TODAY + dt.timedelta(days=3))
    events = owner.get(f"/api/v1/calendar/?start={d(0)}&end={d(30)}").json()["events"]
    assert len(events) == 2
    junior_events = (
        client_for(world["junior_a"]).get(f"/api/v1/calendar/?start={d(0)}&end={d(30)}").json()["events"]
    )
    assert [e["title"] for e in junior_events] == ["Patil vs. Joshi"]
    assert owner.get(f"/api/v1/calendar/?start={d(0)}&end={d(200)}").status_code == 400
    assert (
        client_for(world["owner_b"]).get(f"/api/v1/calendar/?start={d(0)}&end={d(30)}").json()["events"] == []
    )
