"""Admin console: support tickets and time-limited support access to a chamber.

Platform admins have **no** access to chamber case files. A chamber owner may grant support
access for a limited time; every use is written to the chamber's own audit log, and the owner
can revoke it at any moment (B9, D-133).
"""

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import PublicIdModel, TimeStampedModel


class SupportTicket(PublicIdModel, TimeStampedModel):
    class Category(models.TextChoices):
        ACCOUNT = "account", "Account and login"
        BILLING = "billing", "Plan and payments"
        VERIFICATION = "verification", "Advocate verification"
        TECHNICAL = "technical", "Something does not work"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        WAITING = "waiting", "Waiting for your reply"
        CLOSED = "closed", "Closed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="support_tickets"
    )
    chamber = models.ForeignKey(
        "chambers.Chamber", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    subject = models.CharField(max_length=200)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    last_activity_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-last_activity_at"]

    def __str__(self) -> str:
        return self.subject


class TicketMessage(models.Model):
    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    from_support = models.BooleanField(default=False)
    body = models.TextField(max_length=5000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"message {self.pk} on ticket {self.ticket_id}"


class SupportAccessGrant(PublicIdModel, TimeStampedModel):
    class Scope(models.TextChoices):
        CASES = "cases", "Case list and case details (read only, no files or notes)"

    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="support_grants")
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    ticket = models.ForeignKey(
        SupportTicket, null=True, blank=True, on_delete=models.SET_NULL, related_name="grants"
    )
    scope = models.CharField(max_length=10, choices=Scope.choices, default=Scope.CASES)
    reason = models.CharField(max_length=300, blank=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    first_used_at = models.DateTimeField(null=True, blank=True)
    uses = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"support access to {self.chamber_id} until {self.expires_at:%d-%m-%Y %H:%M}"

    def is_active(self, now=None) -> bool:
        now = now or timezone.now()
        return self.revoked_at is None and self.expires_at > now
