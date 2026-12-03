"""Reminder settings, client message templates and the log of messages sent to clients."""

from django.conf import settings
from django.db import models

from apps.core.models import PublicIdModel


def default_offsets() -> list[int]:
    return [7, 1, 0]  # days before the hearing; 0 = morning of the day


class ReminderSettings(models.Model):
    chamber = models.OneToOneField(
        "chambers.Chamber", on_delete=models.CASCADE, related_name="reminder_settings"
    )
    hearing_offsets_days = models.JSONField(default=default_offsets)
    send_hour = models.PositiveSmallIntegerField(default=8)  # local time (Asia/Kolkata)

    def __str__(self) -> str:
        return f"Reminder settings for {self.chamber_id}"


class TemplateKind(models.TextChoices):
    HEARING_DATE = "hearing_date", "Next hearing date"
    PAYMENT_DUE = "payment_due", "Fee payment reminder"


class MessageTemplate(models.Model):
    """Chamber's own wording; when absent the built-in default (reminders.templates) is used."""

    chamber = models.ForeignKey(
        "chambers.Chamber", on_delete=models.CASCADE, related_name="message_templates"
    )
    kind = models.CharField(max_length=30, choices=TemplateKind.choices)
    language = models.CharField(max_length=5, choices=[("en", "English"), ("mr", "मराठी")])
    body = models.TextField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["chamber", "kind", "language"], name="unique_template")
        ]

    def __str__(self) -> str:
        return f"{self.kind}/{self.language}"


class ClientMessageLog(PublicIdModel):
    class Channel(models.TextChoices):
        WHATSAPP_LINK = "whatsapp_link", "WhatsApp (click to send)"
        SMS_LINK = "sms_link", "SMS (click to send)"
        COPY = "copy", "Copied text"

    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE)
    client = models.ForeignKey("clients.Client", on_delete=models.PROTECT)
    case = models.ForeignKey("cases.Case", null=True, blank=True, on_delete=models.SET_NULL)
    hearing = models.ForeignKey("hearings.Hearing", null=True, blank=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=30, choices=TemplateKind.choices)
    channel = models.CharField(max_length=20, choices=Channel.choices)
    language = models.CharField(max_length=5)
    text = models.TextField()
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.kind} to {self.client_id}"
