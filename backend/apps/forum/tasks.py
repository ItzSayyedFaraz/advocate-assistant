"""Background jobs: refresh headline feeds (headline + link + date only)."""

from celery import shared_task

from . import services
from .models import HeadlineFeed


@shared_task
def refresh_headline_feeds() -> int:
    return sum(services.refresh_feed(f) for f in HeadlineFeed.objects.filter(enabled=True))
