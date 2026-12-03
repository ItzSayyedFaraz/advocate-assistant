"""Conversation threads between a client and an advocate (B2.4).

One thread per appointment, created with the request. Only its participants can read or write.
Messages are never edited or deleted (full history kept). Read status = each participant's
last_read_at. Attachments are private files (same checks as case documents), downloaded through
short-lived signed links.
"""

from django.conf import settings
from django.db import models

from apps.core.models import PublicIdModel


class Thread(PublicIdModel):
    appointment = models.OneToOneField(
        "appointments.Appointment", on_delete=models.CASCADE, related_name="thread"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_message_at", "-created_at"]

    def __str__(self) -> str:
        return f"Thread {self.public_id}"


class Participant(models.Model):
    thread = models.ForeignKey(Thread, on_delete=models.CASCADE, related_name="participants")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chat_participations"
    )
    last_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["thread", "user"], name="unique_thread_participant")]

    def __str__(self) -> str:
        return f"{self.user_id} in {self.thread_id}"


class Message(PublicIdModel):
    thread = models.ForeignKey(Thread, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    body = models.TextField(blank=True)
    attachment_key = models.CharField(max_length=200, blank=True)
    attachment_name = models.CharField(max_length=200, blank=True)
    attachment_mime = models.CharField(max_length=100, blank=True)
    attachment_size = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["thread", "created_at"])]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(body="") | ~models.Q(attachment_key=""), name="message_not_empty"
            )
        ]

    def __str__(self) -> str:
        return f"Message {self.public_id}"
