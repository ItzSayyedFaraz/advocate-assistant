"""Celery beat job: task deadline reminders to the assignee (day before and on the day).

Runs with the hearing reminders (every 15 minutes) and uses the chamber's reminder hour.
The dedupe key makes repeated runs harmless.
"""

import datetime as dt
from zoneinfo import ZoneInfo

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from apps.core.formatting import format_date
from apps.reminders.models import ReminderSettings

from .models import OPEN_STATUSES, Task
from .services import notify_task


@shared_task
def dispatch_task_reminders(now: dt.datetime | None = None) -> int:
    now = now or timezone.now()
    today = timezone.localdate(now)
    tz = ZoneInfo(settings.TIME_ZONE)
    hours = {s.chamber_id: s.send_hour for s in ReminderSettings.objects.all()}
    tasks = Task.objects.filter(
        status__in=OPEN_STATUSES,
        deadline__gte=today,
        deadline__lte=today + dt.timedelta(days=1),
        assignee__isnull=False,
        assignee__status="active",
    ).select_related("assignee__user", "chamber")
    sent = 0
    for task in tasks:
        days_left = (task.deadline - today).days
        fire = dt.datetime.combine(today, dt.time(hour=hours.get(task.chamber_id, 8)), tzinfo=tz)
        if fire > now:
            continue
        kind = "due_today" if days_left == 0 else "due_tomorrow"
        user = task.assignee.user
        if notify_task(
            task,
            user,
            kind,
            f"task:{task.pk}:{kind}:{task.deadline.isoformat()}:{user.pk}",
            body=format_date(task.deadline),
            email=True,
        ):
            sent += 1
    return sent
