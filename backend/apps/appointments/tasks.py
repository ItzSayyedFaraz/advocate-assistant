"""Celery beat: free expired holds and send appointment reminders."""

from celery import shared_task

from . import services


@shared_task
def appointment_housekeeping() -> dict:
    return {"expired": services.expire_holds(), "reminders": services.send_reminders()}
