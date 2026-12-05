"""Background jobs for exports and the daily erasure / retention run."""

import logging

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from .models import DataExport

log = logging.getLogger(__name__)


@shared_task
def build_export(export_pk: int) -> str:
    from . import export as builder
    from .erase import EXPORT_KEEP

    with transaction.atomic():
        e = (
            DataExport.objects.select_for_update()
            .filter(pk=export_pk, status=DataExport.Status.PENDING)
            .first()
        )
        if e is None:
            return "skipped"
        e.status = DataExport.Status.RUNNING
        e.save(update_fields=["status"])
    try:
        builder.build(e)
        e.status, e.finished_at = DataExport.Status.DONE, timezone.now()
        e.expires_at = e.finished_at + EXPORT_KEEP
        e.save(update_fields=["status", "storage_key", "size", "file_count", "finished_at", "expires_at"])
    except Exception as exc:
        log.exception("data export %s failed", e.public_id)
        e.status, e.error, e.finished_at = DataExport.Status.FAILED, type(exc).__name__[:60], timezone.now()
        e.save(update_fields=["status", "error", "finished_at"])
    return e.status


@shared_task
def privacy_housekeeping() -> dict:
    from .erase import housekeeping

    with transaction.atomic():
        counts = housekeeping()
    if any(counts.values()):
        log.info("privacy housekeeping: %s", counts)
    return counts
