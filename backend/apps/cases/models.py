"""Case register, configurable stages, tags, notes, timeline and saved filters."""

import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import PublicIdModel, TimeStampedModel


class Category(models.TextChoices):
    CIVIL = "civil", "Civil"
    CRIMINAL = "criminal", "Criminal"
    FAMILY = "family", "Family"
    PROPERTY = "property", "Property"
    CONSUMER = "consumer", "Consumer"
    LABOUR = "labour", "Labour"
    WRIT = "writ", "Writ / constitutional"
    OTHER = "other", "Other"


class CaseType(models.Model):
    """A kind of case with its ordered stage list. chamber=None → system default (read-only)."""

    chamber = models.ForeignKey(
        "chambers.Chamber", null=True, blank=True, on_delete=models.CASCADE, related_name="case_types"
    )
    code = models.SlugField(max_length=60)
    name_en = models.CharField(max_length=100)
    name_mr = models.CharField(max_length=100)
    category = models.CharField(max_length=20, choices=Category.choices)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name_en"]
        constraints = [models.UniqueConstraint(fields=["chamber", "code"], name="unique_case_type_code")]

    def __str__(self) -> str:
        return self.name_en


class Stage(models.Model):
    case_type = models.ForeignKey(CaseType, on_delete=models.CASCADE, related_name="stages")
    order = models.PositiveSmallIntegerField()
    name_en = models.CharField(max_length=100)
    name_mr = models.CharField(max_length=100)

    class Meta:
        ordering = ["case_type", "order"]

    def __str__(self) -> str:
        return self.name_en


class Tag(models.Model):
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="tags")
    name = models.CharField(max_length=50)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["chamber", "name"], name="unique_tag_per_chamber")]

    def __str__(self) -> str:
        return self.name


CNR_RE = re.compile(r"^[A-Z]{4}[0-9]{12}$")


def validate_cnr(value: str) -> None:
    if value and not CNR_RE.match(value):
        raise ValidationError("CNR is 16 characters: 4 letters then 12 digits (e.g. MHPU010012342024).")


class Case(PublicIdModel, TimeStampedModel):
    class Source(models.TextChoices):
        PLATFORM = "platform", "From platform"
        OWN = "own_client", "Own client"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        PENDING = "pending", "Pending (stayed / sine die / not progressing)"
        DISPOSED = "disposed", "Disposed"

    class Outcome(models.TextChoices):
        ALLOWED = "allowed", "Allowed"
        DISMISSED = "dismissed", "Dismissed"
        SETTLED = "settled", "Settled"
        WITHDRAWN = "withdrawn", "Withdrawn"
        OTHER = "other", "Other"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="cases")
    internal_ref = models.CharField(max_length=20)
    court_case_number = models.CharField(max_length=80, blank=True)
    cnr = models.CharField("CNR", max_length=16, blank=True, validators=[validate_cnr])
    title = models.CharField(max_length=300)
    court = models.ForeignKey("core.Court", null=True, blank=True, on_delete=models.PROTECT)
    court_other = models.CharField(max_length=200, blank=True)
    case_type = models.ForeignKey(CaseType, on_delete=models.PROTECT)
    tags = models.ManyToManyField(Tag, blank=True)
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.OWN)
    clients = models.ManyToManyField("clients.Client", through="CaseClient", related_name="cases")
    billing_client = models.ForeignKey(
        "clients.Client", null=True, blank=True, on_delete=models.PROTECT, related_name="billed_cases"
    )
    opposite_party = models.CharField(max_length=300, blank=True)
    opposite_advocate = models.CharField(max_length=200, blank=True)
    filing_date = models.DateField(null=True, blank=True)
    date_of_offence = models.DateField(null=True, blank=True, help_text="Criminal cases: decides IPC vs BNS")
    stage = models.ForeignKey(Stage, null=True, blank=True, on_delete=models.PROTECT)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    outcome = models.CharField(max_length=20, choices=Outcome.choices, blank=True)
    disposal_date = models.DateField(null=True, blank=True)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    next_hearing_date = models.DateField(null=True, blank=True)  # maintained from hearings
    fee_agreed = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    remarks = models.TextField(blank=True)
    assigned_members = models.ManyToManyField(
        "chambers.Membership", blank=True, related_name="assigned_cases"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["next_hearing_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["chamber", "internal_ref"], name="unique_internal_ref_per_chamber"
            ),
        ]
        indexes = [
            models.Index(fields=["chamber", "status"]),
            models.Index(fields=["chamber", "next_hearing_date"]),
        ]

    def __str__(self) -> str:
        return f"{self.internal_ref} {self.title}"


class CaseClient(models.Model):
    case = models.ForeignKey(Case, on_delete=models.CASCADE)
    client = models.ForeignKey("clients.Client", on_delete=models.PROTECT)
    role = models.CharField(max_length=60, blank=True, help_text="e.g. Petitioner, Respondent, Accused")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["case", "client"], name="unique_case_client")]

    def __str__(self) -> str:
        return f"{self.client} in {self.case}"


class CaseNote(PublicIdModel, TimeStampedModel):
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="notes")
    hearing = models.ForeignKey(
        "hearings.Hearing", null=True, blank=True, on_delete=models.SET_NULL, related_name="notes"
    )
    body = models.TextField()
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Note on {self.case_id}"


class TimelineEvent(models.Model):
    """Read model for the date-wise case diary. Append-only."""

    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="timeline")
    kind = models.CharField(max_length=40)
    occurred_on = models.DateField()  # legal date (hearing date / payment date) or creation date
    created_at = models.DateTimeField(auto_now_add=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-occurred_on", "-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.kind} {self.occurred_on}"


class SavedFilter(PublicIdModel, TimeStampedModel):
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_case_filters"
    )
    name = models.CharField(max_length=80)
    params = models.JSONField(default=dict)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name
