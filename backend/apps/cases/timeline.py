import datetime as dt

from django.utils import timezone

from .models import Case, TimelineEvent


def add_event(
    case: Case, kind: str, *, actor=None, occurred_on: dt.date | None = None, **data
) -> TimelineEvent:
    return TimelineEvent.objects.create(
        chamber_id=case.chamber_id,
        case=case,
        kind=kind,
        actor=actor,
        occurred_on=occurred_on or timezone.localdate(),
        data=data,
    )
