"""Advocate availability and client appointments (B2.3).

- AvailabilityRule: weekly free time (e.g. Mon 17:00-19:00, 30-minute slots, online + in person).
- AvailabilityException: a whole day off (court day, holiday).
- Appointment: one booking. A slot is first *held* for a few minutes while the client writes a
  note, then *requested*. The advocate accepts, declines or proposes another time.
  No double booking: a database constraint allows one active appointment per advocate and start
  time, and the service also refuses overlapping times (D-086).
No money is handled here; the consultation fee is shown for information only (A6.2).
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.core.models import PublicIdModel, TimeStampedModel

MODES = ("online", "in_person")


class AvailabilityRule(models.Model):
    advocate = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="availability_rules"
    )
    weekday = models.PositiveSmallIntegerField()  # 0 = Monday ... 6 = Sunday
    start_time = models.TimeField()
    end_time = models.TimeField()
    slot_minutes = models.PositiveSmallIntegerField(default=30)
    modes = models.JSONField(default=list)  # subset of MODES

    class Meta:
        ordering = ["weekday", "start_time"]
        constraints = [
            models.CheckConstraint(condition=Q(weekday__lte=6), name="availability_weekday_0_6"),
            models.CheckConstraint(
                condition=Q(end_time__gt=F("start_time")), name="availability_end_after_start"
            ),
            models.CheckConstraint(
                condition=Q(slot_minutes__gte=15) & Q(slot_minutes__lte=180), name="availability_slot_15_180"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.advocate_id} {self.weekday} {self.start_time}-{self.end_time}"


class AvailabilityException(models.Model):
    advocate = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="availability_exceptions"
    )
    date = models.DateField()
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["advocate", "date"], name="unique_day_off")]

    def __str__(self) -> str:
        return f"{self.advocate_id} off {self.date}"


class Appointment(PublicIdModel, TimeStampedModel):
    class Status(models.TextChoices):
        HELD = "held", "Held"  # slot kept for a few minutes while the client completes the request
        REQUESTED = "requested", "Requested"
        PROPOSED = "proposed", "New time proposed"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"

    class Mode(models.TextChoices):
        ONLINE = "online", "Online"
        IN_PERSON = "in_person", "In person"

    advocate = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="appointments_as_advocate"
    )
    client = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="appointments_as_client"
    )
    start = models.DateTimeField()
    end = models.DateTimeField()
    mode = models.CharField(max_length=10, choices=Mode.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.HELD)
    hold_expires_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)  # the client's short note (private to the two of them)
    problem = models.ForeignKey(  # shared only with this advocate, by the client's choice
        "directory.ProblemDescription",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="appointments",
    )
    original_start = models.DateTimeField(null=True, blank=True)  # before a new time was proposed
    proposed_by_advocate_note = models.CharField(max_length=300, blank=True)
    decline_reason = models.CharField(max_length=300, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    meeting_url = models.CharField(max_length=200, blank=True)  # Jitsi room for online consultations
    fee_display = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)  # info only

    ACTIVE = (Status.HELD, Status.REQUESTED, Status.PROPOSED, Status.ACCEPTED)

    class Meta:
        ordering = ["start"]
        indexes = [models.Index(fields=["advocate", "start"]), models.Index(fields=["client", "start"])]
        constraints = [
            # No double booking (D-086). Slots start on the advocate's grid, so equal start = same slot;
            # the booking service also refuses any overlap.
            models.UniqueConstraint(
                fields=["advocate", "start"],
                condition=Q(status__in=["held", "requested", "proposed", "accepted"]),
                name="no_double_booking",
            ),
            models.CheckConstraint(condition=Q(end__gt=F("start")), name="appointment_end_after_start"),
            models.CheckConstraint(condition=~Q(advocate=F("client")), name="appointment_not_with_self"),
        ]

    def __str__(self) -> str:
        return f"{self.advocate_id} ← {self.client_id} {self.start:%Y-%m-%d %H:%M} ({self.status})"
