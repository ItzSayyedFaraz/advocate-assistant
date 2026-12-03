"""Threads, messages and read status."""

from django.db.models import Count, F, OuterRef, Q, Subquery
from django.utils import timezone

from apps.notifications.service import notify

from .models import Message, Participant, Thread


def thread_for(appointment) -> Thread:
    thread, _ = Thread.objects.get_or_create(appointment=appointment)
    for user in (appointment.client, appointment.advocate):
        Participant.objects.get_or_create(thread=thread, user=user)
    return thread


def threads_of(user):
    """Threads the user takes part in, with their unread count."""
    mine = Participant.objects.filter(thread=OuterRef("pk"), user=user)
    return (
        Thread.objects.filter(participants__user=user)
        .select_related("appointment", "appointment__advocate", "appointment__client")
        .annotate(my_last_read=Subquery(mine.values("last_read_at")[:1]))
        .annotate(
            unread=Count(
                "messages",
                filter=~Q(messages__sender=user)
                & (Q(my_last_read__isnull=True) | Q(messages__created_at__gt=F("my_last_read"))),
            )
        )
    )


def can_write(thread: Thread) -> bool:
    return thread.appointment.status not in ("declined", "cancelled", "expired", "held")


def post(thread: Thread, sender, body: str = "", attachment: dict | None = None) -> Message:
    message = Message.objects.create(thread=thread, sender=sender, body=body, **(attachment or {}))
    thread.last_message_at = message.created_at
    thread.save(update_fields=["last_message_at"])
    Participant.objects.filter(thread=thread, user=sender).update(last_read_at=message.created_at)
    for p in thread.participants.exclude(user=sender).select_related("user"):
        # One notification per thread per hour is enough; the chat itself shows every message.
        notify(
            user=p.user,
            chamber=None,
            kind="chat_message",
            title=f"New message from {sender.full_name}",
            body="Open the conversation to read it.",  # never the message text (may be confidential)
            link=f"/app/messages/{thread.public_id}",
            dedupe_key=f"chat:{thread.pk}:{p.user_id}:{timezone.now():%Y%m%d%H}",
        )
    return message


def mark_read(thread: Thread, user) -> None:
    Participant.objects.filter(thread=thread, user=user).update(last_read_at=timezone.now())
