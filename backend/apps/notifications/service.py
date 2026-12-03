"""Create notifications once (dedupe key) and email them when the user wants email."""

import logging

from django.db import IntegrityError, transaction

from apps.core.adapters import email as email_adapter

from .models import DeliveryLog, Notification, NotificationPreference

log = logging.getLogger(__name__)


def notify(
    *,
    user,
    chamber,
    kind: str,
    title: str,
    body: str,
    link: str,
    dedupe_key: str,
    email: bool = False,
    data: dict | None = None,
) -> Notification | None:
    """Returns the new notification, or None if this dedupe_key was already notified."""
    try:
        with transaction.atomic():
            notification = Notification.objects.create(
                user=user,
                chamber=chamber,
                kind=kind,
                title=title,
                body=body,
                link=link,
                dedupe_key=dedupe_key,
                data=data or {},
            )
    except IntegrityError:
        return None
    if email:
        pref, _ = NotificationPreference.objects.get_or_create(user=user)
        if not pref.email_hearing_reminders:
            DeliveryLog.objects.create(
                notification=notification, channel="email", status=DeliveryLog.Status.SKIPPED
            )
        else:
            try:
                email_adapter.send_plain(user.email, title, body)
                DeliveryLog.objects.create(
                    notification=notification, channel="email", status=DeliveryLog.Status.SENT
                )
            except Exception as exc:  # delivery problems must not lose the in-app notification
                log.warning("email delivery failed for notification %s", notification.pk)
                DeliveryLog.objects.create(
                    notification=notification,
                    channel="email",
                    status=DeliveryLog.Status.FAILED,
                    error=type(exc).__name__,
                )
    return notification
