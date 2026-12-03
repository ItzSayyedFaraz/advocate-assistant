import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from django.core import mail

from apps.hearings.models import Hearing
from apps.notifications.models import DeliveryLog, Notification, NotificationPreference
from apps.reminders.tasks import dispatch_hearing_reminders

from .conftest import client_for, make_case, make_client

pytestmark = pytest.mark.django_db
IST = ZoneInfo("Asia/Kolkata")
HEARING_DAY = dt.date(2026, 12, 15)


def at(day: dt.date, hour: int) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(hour), tzinfo=IST)


@pytest.fixture
def hearing(world):
    case = make_case(world["chamber_a"], "Patil vs. Joshi", client=make_client(world["chamber_a"]))
    case.assigned_members.add(world["m_junior_a"])
    return Hearing.objects.create(
        chamber=world["chamber_a"], case=case, hearing_date=HEARING_DAY, purpose="Evidence"
    )


def test_seven_day_reminder_once_for_owner_and_assigned_junior(world, hearing):
    seven_before = HEARING_DAY - dt.timedelta(days=7)
    assert dispatch_hearing_reminders(now=at(seven_before, 7)) == 0  # before 08:00
    assert dispatch_hearing_reminders(now=at(seven_before, 9)) == 2
    assert dispatch_hearing_reminders(now=at(seven_before, 10)) == 0  # job re-run: no duplicates
    users = set(Notification.objects.values_list("user__email", flat=True))
    assert users == {"senior.a@example.test", "junior.a@example.test"}
    assert "Hearing in 7 days" in Notification.objects.get(user=world["owner_a"]).title
    assert len(mail.outbox) == 2
    assert DeliveryLog.objects.filter(status="sent").count() == 2


def test_late_entry_gets_only_the_nearest_reminder(world, hearing):
    dispatch_hearing_reminders(now=at(HEARING_DAY - dt.timedelta(days=1), 9))
    titles = list(Notification.objects.filter(user=world["owner_a"]).values_list("title", flat=True))
    assert titles == ["Hearing tomorrow: Patil vs. Joshi"]


def test_morning_of_reminder_in_marathi(world, hearing):
    world["owner_a"].preferred_language = "mr"
    world["owner_a"].save()
    dispatch_hearing_reminders(now=at(HEARING_DAY, 8))
    assert Notification.objects.get(user=world["owner_a"]).title.startswith("आज सुनावणी")


def test_email_preference_off_still_notifies_in_app(world, hearing):
    NotificationPreference.objects.create(user=world["owner_a"], email_hearing_reminders=False)
    dispatch_hearing_reminders(now=at(HEARING_DAY, 9))
    assert Notification.objects.filter(user=world["owner_a"]).exists()
    assert DeliveryLog.objects.get(notification__user=world["owner_a"]).status == "skipped"


def test_unassigned_juniors_and_other_chambers_get_nothing(world, hearing):
    hearing.case.assigned_members.clear()
    dispatch_hearing_reminders(now=at(HEARING_DAY, 9))
    assert set(Notification.objects.values_list("user__email", flat=True)) == {"senior.a@example.test"}


def test_disposed_cases_get_no_reminders(world, hearing):
    hearing.case.status = "disposed"
    hearing.case.save()
    assert dispatch_hearing_reminders(now=at(HEARING_DAY, 9)) == 0


def test_chamber_reminder_settings(world, hearing):
    owner = client_for(world["owner_a"])
    assert owner.patch(
        "/api/v1/reminder-settings/", {"hearing_offsets_days": [3, 0, 3]}, format="json"
    ).json()["hearing_offsets_days"] == [3, 0]
    assert client_for(world["junior_a"]).get("/api/v1/reminder-settings/").status_code == 403
    assert dispatch_hearing_reminders(now=at(HEARING_DAY - dt.timedelta(days=7), 9)) == 0
    assert dispatch_hearing_reminders(now=at(HEARING_DAY - dt.timedelta(days=3), 9)) == 2


def test_notifications_api(world, hearing):
    dispatch_hearing_reminders(now=at(HEARING_DAY, 9))
    owner = client_for(world["owner_a"])
    assert owner.get("/api/v1/notifications/unread-count/").json() == {"unread": 1}
    item = owner.get("/api/v1/notifications/").json()["results"][0]
    assert item["link"] == f"/app/cases/{hearing.case.public_id}"
    other = Notification.objects.get(user=world["junior_a"])
    assert owner.post(f"/api/v1/notifications/{other.pk}/read/").status_code == 404  # not yours
    assert owner.post(f"/api/v1/notifications/{item['id']}/read/").status_code == 204
    assert owner.get("/api/v1/notifications/unread-count/").json() == {"unread": 0}
    assert client_for(world["junior_a"]).post("/api/v1/notifications/read-all/").status_code == 204
    assert owner.patch(
        "/api/v1/notifications/preferences/", {"email_hearing_reminders": False}, format="json"
    ).json() == {"email_hearing_reminders": False}


def test_message_templates(world, hearing):
    owner = client_for(world["owner_a"])
    rows = owner.get("/api/v1/message-templates/").json()
    assert len(rows) == 4 and all(r["is_default"] for r in rows)
    bad = owner.put(
        "/api/v1/message-templates/",
        {"kind": "hearing_date", "language": "en", "body": "Hi {client}, {secret}"},
        format="json",
    )
    assert bad.status_code == 400 and bad.json()["code"] == "unknown_placeholder"
    ok = owner.put(
        "/api/v1/message-templates/",
        {"kind": "hearing_date", "language": "en", "body": "Hello {client}: {date} at {court}."},
        format="json",
    )
    assert ok.status_code == 200
    client = hearing.case.clients.first()
    msg = owner.post(
        f"/api/v1/hearings/{hearing.public_id}/client-message/",
        {"client": str(client.public_id), "channel": "copy", "language": "en"},
        format="json",
    ).json()
    assert msg["text"] == "Hello Ramesh Patil: 15-12-2026 at District and Sessions Court, Pune."
    assert owner.delete("/api/v1/message-templates/?kind=hearing_date&language=en").status_code == 204
    assert client_for(world["junior_a"]).get("/api/v1/message-templates/").status_code == 403
