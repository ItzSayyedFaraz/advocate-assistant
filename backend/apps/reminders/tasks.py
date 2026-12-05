"""Celery beat job: hearing reminders for advocates (in-app + email).

Runs every 15 minutes. For every upcoming hearing and every configured offset
(e.g. 7 days, 1 day, morning of), once the reminder time has passed it notifies the
chamber owner and the members assigned to the case. The dedupe key makes a retried
or repeated run harmless.
"""

import datetime as dt
from zoneinfo import ZoneInfo

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from apps.chambers.models import Membership
from apps.core.formatting import format_date
from apps.hearings.models import Hearing
from apps.notifications.service import notify

from .models import ReminderSettings, default_offsets

TITLES = {
    "en": {0: "Hearing today: {title}", 1: "Hearing tomorrow: {title}", "n": "Hearing in {n} days: {title}"},
    "mr": {0: "आज सुनावणी: {title}", 1: "उद्या सुनावणी: {title}", "n": "{n} दिवसांनी सुनावणी: {title}"},
}
BODIES = {
    "en": "{case_ref} · {court} · {date}{purpose}",
    "mr": "{case_ref} · {court} · {date}{purpose}",
}


def _fire_time(hearing_date: dt.date, offset: int, hour: int) -> dt.datetime:
    tz = ZoneInfo(settings.TIME_ZONE)
    return dt.datetime.combine(hearing_date - dt.timedelta(days=offset), dt.time(hour=hour), tzinfo=tz)


def _recipients(case):
    members = Membership.objects.filter(
        chamber_id=case.chamber_id, status=Membership.Status.ACTIVE, chamber__closing_due_at__isnull=True
    ).select_related("user")
    owners = [m for m in members if m.is_owner]
    assigned_ids = set(case.assigned_members.values_list("pk", flat=True))
    return [m.user for m in owners] + [m.user for m in members if m.pk in assigned_ids and not m.is_owner]


@shared_task
def dispatch_hearing_reminders(now: dt.datetime | None = None) -> int:
    now = now or timezone.now()
    today = timezone.localdate(now)
    sent = 0
    settings_by_chamber = {s.chamber_id: s for s in ReminderSettings.objects.all()}
    max_offset = max(
        [max(s.hearing_offsets_days or [0]) for s in settings_by_chamber.values()] + default_offsets()
    )
    hearings = (
        Hearing.objects.filter(
            hearing_date__gte=today, hearing_date__lte=today + dt.timedelta(days=max_offset)
        )
        .exclude(case__status="disposed")
        .select_related("case", "case__court", "case__chamber")
    )
    for hearing in hearings:
        rs = settings_by_chamber.get(hearing.chamber_id)
        offsets = rs.hearing_offsets_days if rs else default_offsets()
        hour = rs.send_hour if rs else 8
        case = hearing.case
        due = [o for o in offsets if _fire_time(hearing.hearing_date, o, hour) <= now]
        if not due:
            continue
        # Only the closest reminder that is due: a hearing entered 1 day ahead gets the
        # "tomorrow" reminder, not also a late "in 7 days" one.
        offset = min(due)
        for user in _recipients(case):
            lang = "mr" if user.preferred_language == "mr" else "en"
            titles = TITLES[lang]
            days_left = (hearing.hearing_date - today).days
            title_tpl = titles.get(days_left, titles["n"])
            court = case.court
            court_name = (court.name_mr if lang == "mr" else court.name_en) if court else case.court_other
            purpose = f" · {hearing.purpose}" if hearing.purpose else ""
            created = notify(
                user=user,
                chamber=case.chamber,
                kind="hearing_reminder",
                title=title_tpl.format(title=case.title, n=days_left),
                body=BODIES[lang].format(
                    case_ref=case.court_case_number or case.internal_ref,
                    court=court_name or "-",
                    date=format_date(hearing.hearing_date),
                    purpose=purpose,
                ),
                link=f"/app/cases/{case.public_id}",
                dedupe_key=f"hearing:{hearing.pk}:{hearing.hearing_date.isoformat()}:{offset}:{user.pk}",
                email=True,
                data={"hearing": str(hearing.public_id), "offset": offset},
            )
            sent += 1 if created else 0
    return sent
