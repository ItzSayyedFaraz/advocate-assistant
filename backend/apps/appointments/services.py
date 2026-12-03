"""Free slots, holding, requesting and answering appointments. All times are India time (IST)."""

from __future__ import annotations

import datetime as dt
import secrets
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.formatting import format_date
from apps.notifications.service import notify

from .models import Appointment, AvailabilityException, AvailabilityRule

IST = ZoneInfo(settings.TIME_ZONE)
ACTIVE = [s.value for s in Appointment.ACTIVE]


def expire_holds(now: dt.datetime | None = None) -> int:
    """Free slots whose short hold ran out, and requests whose time has passed unanswered."""
    now = now or timezone.now()
    held = Appointment.objects.filter(status=Appointment.Status.HELD, hold_expires_at__lt=now).update(
        status=Appointment.Status.EXPIRED
    )
    stale = Appointment.objects.filter(
        status__in=[Appointment.Status.REQUESTED, Appointment.Status.PROPOSED], start__lt=now
    ).update(status=Appointment.Status.EXPIRED)
    return held + stale


def slots(advocate, start_day: dt.date, days: int, now: dt.datetime | None = None) -> list[dict]:
    """Free slots from the advocate's weekly rules, minus days off, booked times and the past."""
    now = now or timezone.now()
    earliest = now + dt.timedelta(minutes=settings.APPOINTMENT_MIN_LEAD_MINUTES)
    days = max(1, min(days, 60))
    end_day = start_day + dt.timedelta(days=days)
    rules = list(AvailabilityRule.objects.filter(advocate=advocate))
    off = set(
        AvailabilityException.objects.filter(
            advocate=advocate, date__gte=start_day, date__lt=end_day
        ).values_list("date", flat=True)
    )
    busy = list(
        Appointment.objects.filter(
            advocate=advocate,
            status__in=ACTIVE,
            start__lt=dt.datetime.combine(end_day, dt.time.min, IST),
            end__gt=dt.datetime.combine(start_day, dt.time.min, IST),
        )
        .exclude(status=Appointment.Status.HELD, hold_expires_at__lt=now)
        .values_list("start", "end")
    )
    out = []
    for offset in range(days):
        day = start_day + dt.timedelta(days=offset)
        if day in off:
            continue
        for rule in (r for r in rules if r.weekday == day.weekday()):
            t = dt.datetime.combine(day, rule.start_time, IST)
            stop = dt.datetime.combine(day, rule.end_time, IST)
            step = dt.timedelta(minutes=rule.slot_minutes)
            while t + step <= stop:
                if t >= earliest and not any(b0 < t + step and b1 > t for b0, b1 in busy):
                    out.append({"start": t, "end": t + step, "modes": list(rule.modes)})
                t += step
    out.sort(key=lambda s: s["start"])
    return out


def find_slot(advocate, start: dt.datetime, mode: str) -> dict:
    local = start.astimezone(IST)
    for s in slots(advocate, local.date(), 1):
        if s["start"] == start and mode in s["modes"]:
            return s
    raise ValidationError(
        {"start": ["This time is no longer free. Please choose another slot."]}, code="slot_taken"
    )


def _lock(advocate) -> None:
    """Serialise bookings for one advocate (row lock on Postgres; SQLite locks the database)."""
    type(advocate).objects.select_for_update().filter(pk=advocate.pk).first()


def hold(advocate, client, start: dt.datetime, mode: str) -> Appointment:
    if advocate.pk == client.pk:
        raise ValidationError({"advocate": ["You cannot book yourself."]})
    with transaction.atomic():
        _lock(advocate)
        expire_holds()
        mine = Appointment.objects.filter(client=client, status=Appointment.Status.HELD)
        mine.update(status=Appointment.Status.EXPIRED)  # one hold at a time per client
        slot = find_slot(advocate, start, mode)
        profile = getattr(advocate, "advocate_profile", None)
        try:
            with transaction.atomic():
                return Appointment.objects.create(
                    advocate=advocate,
                    client=client,
                    start=slot["start"],
                    end=slot["end"],
                    mode=mode,
                    status=Appointment.Status.HELD,
                    hold_expires_at=timezone.now() + dt.timedelta(minutes=settings.APPOINTMENT_HOLD_MINUTES),
                    fee_display=profile.consultation_fee if profile else None,
                )
        except IntegrityError as exc:  # someone else took it a moment ago
            raise ValidationError(
                {"start": ["This time is no longer free. Please choose another slot."]}, code="slot_taken"
            ) from exc


def when_text(a: Appointment) -> str:
    local = a.start.astimezone(IST)
    return f"{format_date(local.date())} {local:%H:%M}"


def _tell(user, appointment: Appointment, kind: str, title: str, body: str, key: str) -> None:
    notify(
        user=user,
        chamber=None,
        kind=kind,
        title=title,
        body=body,
        link=f"/app/appointments/{appointment.public_id}",
        dedupe_key=f"appt:{appointment.pk}:{key}",
        email=True,
    )


def request(appointment: Appointment, note: str, problem=None) -> Appointment:
    if appointment.status != Appointment.Status.HELD or appointment.hold_expires_at < timezone.now():
        raise ValidationError(
            {
                "non_field_errors": [
                    "The time you chose was held for a few minutes only. Please choose it again."
                ]
            },
            code="hold_expired",
        )
    appointment.status = Appointment.Status.REQUESTED
    appointment.note = note[:2000]
    appointment.problem = problem
    appointment.hold_expires_at = None
    appointment.save()
    from apps.chat.services import thread_for

    thread_for(appointment)
    _tell(
        appointment.advocate,
        appointment,
        "appointment_requested",
        "New appointment request",
        f"{appointment.client.full_name} asked for {when_text(appointment)} "
        f"({appointment.get_mode_display()}).",
        "requested",
    )
    return appointment


def meeting_url() -> str:
    return f"{settings.JITSI_BASE_URL.rstrip('/')}/AdvocateAssistant-{secrets.token_urlsafe(12)}"


def accept(appointment: Appointment) -> Appointment:
    if appointment.status != Appointment.Status.REQUESTED:
        raise ValidationError({"status": ["Only a waiting request can be accepted."]}, code="bad_status")
    appointment.status = Appointment.Status.ACCEPTED
    if appointment.mode == Appointment.Mode.ONLINE and not appointment.meeting_url:
        appointment.meeting_url = meeting_url()
    appointment.save()
    _tell(
        appointment.client,
        appointment,
        "appointment_accepted",
        "Appointment confirmed",
        f"{appointment.advocate.full_name} confirmed {when_text(appointment)}.",
        f"accepted:{appointment.start.isoformat()}",
    )
    return appointment


def decline(appointment: Appointment, reason: str) -> Appointment:
    if appointment.status not in (Appointment.Status.REQUESTED, Appointment.Status.PROPOSED):
        raise ValidationError({"status": ["This request cannot be declined now."]}, code="bad_status")
    appointment.status = Appointment.Status.DECLINED
    appointment.decline_reason = reason[:300]
    appointment.save()
    _tell(
        appointment.client,
        appointment,
        "appointment_declined",
        "Appointment not possible",
        f"{appointment.advocate.full_name} cannot meet at {when_text(appointment)}.",
        "declined",
    )
    return appointment


def propose(appointment: Appointment, start: dt.datetime, note: str) -> Appointment:
    if appointment.status != Appointment.Status.REQUESTED:
        raise ValidationError({"status": ["Only a waiting request can get a new time."]}, code="bad_status")
    with transaction.atomic():
        _lock(appointment.advocate)
        slot = find_slot(appointment.advocate, start, appointment.mode)
        appointment.original_start = appointment.original_start or appointment.start
        appointment.start, appointment.end = slot["start"], slot["end"]
        appointment.status = Appointment.Status.PROPOSED
        appointment.proposed_by_advocate_note = note[:300]
        try:
            with transaction.atomic():
                appointment.save()
        except IntegrityError as exc:
            raise ValidationError({"start": ["This time is no longer free."]}, code="slot_taken") from exc
    _tell(
        appointment.client,
        appointment,
        "appointment_proposed",
        "New time proposed",
        f"{appointment.advocate.full_name} proposed {when_text(appointment)} instead.",
        f"proposed:{appointment.start.isoformat()}",
    )
    return appointment


def answer_proposal(appointment: Appointment, agree: bool) -> Appointment:
    if appointment.status != Appointment.Status.PROPOSED:
        raise ValidationError({"status": ["There is no proposed time to answer."]}, code="bad_status")
    if not agree:
        return cancel(appointment, appointment.client)
    appointment.status = Appointment.Status.REQUESTED
    appointment.save()
    return accept(appointment)


def cancel(appointment: Appointment, by) -> Appointment:
    if appointment.status not in ACTIVE:
        raise ValidationError({"status": ["This appointment is already closed."]}, code="bad_status")
    appointment.status = Appointment.Status.CANCELLED
    appointment.cancelled_by = by
    appointment.save()
    other = appointment.advocate if by.pk == appointment.client_id else appointment.client
    _tell(
        other,
        appointment,
        "appointment_cancelled",
        "Appointment cancelled",
        f"{by.full_name} cancelled the appointment on {when_text(appointment)}.",
        "cancelled",
    )
    return appointment


def send_reminders(now: dt.datetime | None = None) -> int:
    """Day-before and one-hour-before reminders for confirmed appointments (deduplicated)."""
    now = now or timezone.now()
    sent = 0
    upcoming = Appointment.objects.filter(
        status=Appointment.Status.ACCEPTED, start__gt=now, start__lte=now + dt.timedelta(hours=24)
    ).select_related("advocate", "client")
    for a in upcoming:
        key = "remind-1h" if a.start - now <= dt.timedelta(hours=1) else "remind-24h"
        for user in (a.client, a.advocate):
            n = notify(
                user=user,
                chamber=None,
                kind="appointment_reminder",
                title="Appointment reminder",
                body=f"Appointment on {when_text(a)}"
                + (f". Video link: {a.meeting_url}" if a.meeting_url else "."),
                link=f"/app/appointments/{a.public_id}",
                dedupe_key=f"appt:{a.pk}:{a.start.isoformat()}:{key}:{user.pk}",
                email=True,
            )
            sent += n is not None
    return sent
