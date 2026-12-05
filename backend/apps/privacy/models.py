"""Data exports and account deletion requests (Phase 11, D-135 to D-137)."""

from django.conf import settings
from django.db import models

from apps.core.models import PublicIdModel


class DataExport(PublicIdModel):
    class Scope(models.TextChoices):
        PERSONAL = "personal", "My own data"
        CHAMBER = "chamber", "Whole chamber"

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting"
        RUNNING = "running", "Being prepared"
        DONE = "done", "Ready"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="data_exports")
    chamber = models.ForeignKey(
        "chambers.Chamber", null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    scope = models.CharField(max_length=10, choices=Scope.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    storage_key = models.CharField(max_length=200, blank=True)  # private storage, random name
    size = models.PositiveBigIntegerField(default=0)
    file_count = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=60, blank=True)  # error class name only, never content
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    downloaded_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.scope} export {self.public_id}"


class DeletionRequest(PublicIdModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting (can be cancelled)"
        CANCELLED = "cancelled", "Cancelled"
        DONE = "done", "Erased"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="deletion_requests"
    )
    chamber = models.ForeignKey(
        "chambers.Chamber", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    requested_at = models.DateTimeField(auto_now_add=True)
    due_at = models.DateTimeField()
    cancelled_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    was_listed = models.BooleanField(default=False)  # in the client directory before; restored on cancel

    class Meta:
        ordering = ["-requested_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user"], condition=models.Q(status="pending"), name="one_pending_deletion_per_user"
            )
        ]

    def __str__(self) -> str:
        return f"deletion {self.public_id} ({self.status})"
