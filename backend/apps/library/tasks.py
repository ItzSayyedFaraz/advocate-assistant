"""Background jobs: ingestion runs and the weekly/monthly topic digests."""

from __future__ import annotations

import datetime as dt
from urllib.parse import urlencode

from celery import shared_task
from django.utils import timezone

from apps.notifications.service import notify

from . import search, services
from .models import Judgment, TopicFollow

PERIOD = {"weekly": dt.timedelta(days=7), "monthly": dt.timedelta(days=30)}
DIGEST_ITEMS = 10


@shared_task(name="apps.library.tasks.run_ingest_task")
def run_ingest_task(run_id: int) -> None:
    services.run_ingest(run_id)


def _new_items(follow: TopicFollow, since) -> tuple[list[Judgment], int]:
    params = {"q": follow.query, "added_after": since.isoformat(), "mode": "keyword"}
    if follow.court_level:
        params["court_level"] = follow.court_level
    hits, total = search.search_judgments(params, page=1)
    return [h.obj for h in hits][:DIGEST_ITEMS], total


def digest_text(follow: TopicFollow, items: list[Judgment], total: int) -> str:
    lines = [f'New in the library for "{follow.query}" ({total}):']
    for j in items:
        when = j.decision_date.strftime("%d-%m-%Y") if j.decision_date else "date not given"
        cite = f" [{j.neutral_citation}]" if j.neutral_citation else ""
        lines.append(
            f"- {j.case_name}{cite} - {j.court_name}, judgment dated {when}; added {j.added_at:%d-%m-%Y}"
        )
    if total > len(items):
        lines.append(f"...and {total - len(items)} more in the app.")
    return "\n".join(lines)


@shared_task(name="apps.library.tasks.send_digests")
def send_digests(frequency: str, now=None) -> int:
    """One digest per followed topic with new judgments since the last one (none when empty).
    Dedupe key = follow + period end date, so a re-run on the same day sends nothing twice."""
    now = now or timezone.now()
    sent = 0
    for follow in TopicFollow.objects.filter(frequency=frequency).select_related("owner"):
        since = follow.last_sent_at or (now - PERIOD[frequency])
        items, total = _new_items(follow, since)
        if total:
            note = notify(
                user=follow.owner,
                chamber=None,
                kind="library_digest",
                title=f"Library {frequency} digest: {follow.query}",
                body=digest_text(follow, items, total),
                link="/app/research?"
                + urlencode({"q": follow.query, "added_after": since.date().isoformat()}),
                dedupe_key=f"library-digest:{follow.pk}:{now.date().isoformat()}",
                email=follow.email,
            )
            sent += bool(note)
        follow.last_sent_at = now
        follow.save(update_fields=["last_sent_at"])
    return sent


@shared_task(name="apps.library.tasks.weekly_digest")
def weekly_digest() -> int:
    return send_digests("weekly")


@shared_task(name="apps.library.tasks.monthly_digest")
def monthly_digest() -> int:
    return send_digests("monthly")


@shared_task(name="apps.library.tasks.sync_due_sources")
def sync_due_sources() -> int:
    """Hourly: start syncs for sources whose daily/weekly time has passed (if auto-sync is on)."""
    return services.sync_due()
