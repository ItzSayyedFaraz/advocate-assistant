"""Start the syncs that are due now (same as the hourly Celery beat job).

For machines without Celery beat (e.g. the laptop demo), schedule this command hourly with
Windows Task Scheduler or cron. With --wait it runs the syncs here and waits for them.
"""

from django.core.management.base import BaseCommand

from apps.library import services
from apps.library.models import IngestRun


class Command(BaseCommand):
    help = "Start library source syncs whose daily/weekly time has passed (if automatic sync is on)."

    def add_arguments(self, parser):
        parser.add_argument("--wait", action="store_true", help="Run the syncs in this process.")

    def handle(self, *args, **o):
        feeds = services.due_feeds()
        if not feeds:
            self.stdout.write("Nothing is due (or automatic sync is off).")
            return
        for feed in feeds:
            try:
                run = services.sync_feed(feed, trigger="schedule")
            except services.IngestError as exc:
                self.stdout.write(f"{feed.name}: {exc}")
                continue
            if o["wait"] and run.status == IngestRun.Status.QUEUED:
                services.run_ingest(run.pk)
            run.refresh_from_db()
            self.stdout.write(
                f"{feed.name}: {run.status} (+{run.added}, skipped {run.skipped}, failed {run.failed})"
            )
