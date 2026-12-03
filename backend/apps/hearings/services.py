"""Recording hearings: versioning, auto-scheduling the next date, keeping the case in sync."""

from django.db import transaction
from django.utils import timezone

from apps.cases.models import Case
from apps.cases.timeline import add_event

from .models import Hearing, HearingVersion

EDITABLE = ("hearing_date", "purpose", "stage", "what_happened", "order_outcome", "next_date", "next_purpose")


def sync_case(case: Case) -> None:
    """Next hearing = earliest hearing still to happen (a hearing today counts until its outcome
    is recorded). Stage follows the latest hearing that has a stage."""
    today = timezone.localdate()
    upcoming = next(
        (
            h
            for h in case.hearings.filter(hearing_date__gte=today).order_by("hearing_date")
            if h.hearing_date > today or not h.is_recorded
        ),
        None,
    )
    latest_with_stage = case.hearings.filter(stage__isnull=False).order_by("-hearing_date").first()
    case.next_hearing_date = upcoming.hearing_date if upcoming else None
    fields = ["next_hearing_date", "updated_at"]
    if latest_with_stage and case.stage_id != latest_with_stage.stage_id:
        case.stage_id = latest_with_stage.stage_id
        fields.append("stage")
    case.save(update_fields=fields)


def _schedule_next(hearing: Hearing, actor) -> Hearing | None:
    if not hearing.next_date:
        return None
    nxt, created = Hearing.objects.get_or_create(
        case=hearing.case,
        hearing_date=hearing.next_date,
        defaults={
            "chamber_id": hearing.chamber_id,
            "purpose": hearing.next_purpose,
            "created_by": actor,
            "updated_by": actor,
        },
    )
    if created:
        HearingVersion.objects.create(
            hearing=nxt,
            version=1,
            snapshot=nxt.snapshot(),
            changed_by=actor,
            change_reason="Scheduled from previous hearing",
        )
    return nxt


@transaction.atomic
def create_hearing(case: Case, data: dict, actor) -> Hearing:
    hearing = Hearing.objects.create(
        chamber_id=case.chamber_id,
        case=case,
        created_by=actor,
        updated_by=actor,
        **{k: v for k, v in data.items() if k in EDITABLE},
    )
    HearingVersion.objects.create(hearing=hearing, version=1, snapshot=hearing.snapshot(), changed_by=actor)
    _after_save(hearing, actor, created=True)
    return hearing


@transaction.atomic
def update_hearing(hearing: Hearing, data: dict, actor, reason: str) -> Hearing:
    hearing = Hearing.objects.select_for_update().get(pk=hearing.pk)
    was_recorded = hearing.is_recorded
    changed = [k for k in EDITABLE if k in data and getattr(hearing, k) != data[k]]
    if not changed:
        return hearing
    for key in changed:
        setattr(hearing, key, data[key])
    hearing.version += 1
    hearing.updated_by = actor
    hearing.save()
    HearingVersion.objects.create(
        hearing=hearing,
        version=hearing.version,
        snapshot=hearing.snapshot(),
        changed_by=actor,
        change_reason=reason,
    )
    _after_save(hearing, actor, created=False, was_recorded=was_recorded, changed=changed, reason=reason)
    return hearing


def _after_save(hearing: Hearing, actor, *, created: bool, was_recorded: bool = False, changed=(), reason=""):
    case = hearing.case
    if hearing.is_recorded and not was_recorded:
        kind = "hearing_recorded"
    elif created:
        kind = "hearing_scheduled"
    else:
        kind = "hearing_edited"
    add_event(
        case,
        kind,
        actor=actor,
        occurred_on=hearing.hearing_date,
        hearing=str(hearing.public_id),
        version=hearing.version,
        what_happened=hearing.what_happened[:300],
        next_date=hearing.next_date.isoformat() if hearing.next_date else None,
        changed=list(changed),
        reason=reason,
    )
    _schedule_next(hearing, actor)
    sync_case(case)
