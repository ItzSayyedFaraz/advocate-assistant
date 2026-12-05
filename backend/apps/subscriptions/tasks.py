"""Periodic subscription housekeeping (Celery beat, hourly)."""

import logging

from celery import shared_task

from . import billing

log = logging.getLogger(__name__)


@shared_task
def subscription_housekeeping() -> dict:
    counts = billing.housekeeping()
    if any(counts.values()):
        log.info("subscription housekeeping: %s", counts)
    return counts
