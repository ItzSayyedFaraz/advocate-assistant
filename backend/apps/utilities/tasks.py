"""Celery tasks for PDF & document tools."""

import datetime as dt

from celery import shared_task
from django.utils import timezone

from . import runner
from .models import ToolJob


@shared_task(soft_time_limit=900, time_limit=960)
def run_tool_job(job_id: int) -> None:
    runner.run(job_id)


@shared_task
def fail_stale_tool_jobs(minutes: int = 30) -> int:
    """A job stuck "running" (worker restarted) or "queued" for too long is marked failed."""
    cutoff = timezone.now() - dt.timedelta(minutes=minutes)
    return ToolJob.objects.filter(
        status__in=[ToolJob.Status.QUEUED, ToolJob.Status.RUNNING], created_at__lt=cutoff
    ).update(
        status=ToolJob.Status.FAILED,
        error_code="timed_out",
        error_message="This job took too long and was stopped. Please try again.",
        finished_at=timezone.now(),
    )
