"""Date-wise hearing diary.

Edits never overwrite silently: every change stores the previous content as a
HearingVersion together with who changed it and why. Hearings are not deleted.
"""

from django.conf import settings
from django.db import models

from apps.core.models import PublicIdModel, TimeStampedModel


class Hearing(PublicIdModel, TimeStampedModel):
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE)
    case = models.ForeignKey("cases.Case", on_delete=models.CASCADE, related_name="hearings")
    hearing_date = models.DateField()
    purpose = models.CharField(max_length=200, blank=True)
    stage = models.ForeignKey("cases.Stage", null=True, blank=True, on_delete=models.PROTECT)
    what_happened = models.TextField(blank=True)
    order_outcome = models.TextField(blank=True)
    next_date = models.DateField(null=True, blank=True)
    next_purpose = models.CharField(max_length=200, blank=True)
    order_copy_key = models.CharField(max_length=200, blank=True)
    order_copy_mime = models.CharField(max_length=50, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-hearing_date"]
        constraints = [
            models.UniqueConstraint(fields=["case", "hearing_date"], name="one_hearing_per_case_per_date")
        ]
        indexes = [models.Index(fields=["chamber", "hearing_date"])]

    def __str__(self) -> str:
        return f"{self.case_id} on {self.hearing_date}"

    @property
    def is_recorded(self) -> bool:
        """True once the outcome of the hearing has been written down."""
        return bool(self.what_happened or self.order_outcome or self.next_date)

    SNAPSHOT_FIELDS = (
        "hearing_date",
        "purpose",
        "stage_id",
        "what_happened",
        "order_outcome",
        "next_date",
        "next_purpose",
        "order_copy_key",
    )

    def snapshot(self) -> dict:
        data = {}
        for field in self.SNAPSHOT_FIELDS:
            value = getattr(self, field)
            data[field] = value.isoformat() if hasattr(value, "isoformat") else value
        return data


class HearingVersion(models.Model):
    hearing = models.ForeignKey(Hearing, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    snapshot = models.JSONField()
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    change_reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version"]
        constraints = [models.UniqueConstraint(fields=["hearing", "version"], name="unique_hearing_version")]

    def __str__(self) -> str:
        return f"v{self.version} of {self.hearing_id}"
