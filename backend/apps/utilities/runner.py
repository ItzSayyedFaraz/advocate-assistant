"""Runs one tool job: read inputs, run the tool, store the output, report progress.

Never logs file contents or extracted text - only the job id and an error class.
"""

from __future__ import annotations

import logging
import secrets
import threading

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.storage import get_storage

from .models import ToolJob
from .pdfops import OPS, InputFile, ToolError

logger = logging.getLogger(__name__)

EXT = {"application/pdf": ".pdf", "application/zip": ".zip", "text/plain": ".txt"}


def _ext(mime: str) -> str:
    from apps.core.files import SIGNATURES

    return EXT.get(mime) or SIGNATURES[mime][1]


def _read(key: str) -> bytes:
    with get_storage().open(key) as fh:
        return fh.read()


def run(job_id: int) -> None:
    updated = ToolJob.objects.filter(pk=job_id, status=ToolJob.Status.QUEUED).update(
        status=ToolJob.Status.RUNNING, started_at=timezone.now(), progress=1
    )
    if not updated:
        return  # already taken or deleted
    job = ToolJob.objects.get(pk=job_id)
    last = {"value": 1}

    def progress(value: int) -> None:
        value = max(1, min(int(value), 99))
        if value >= last["value"] + 5:  # fewer writes
            last["value"] = value
            ToolJob.objects.filter(pk=job_id).update(progress=value)

    try:
        inputs = [
            InputFile(i.name, i.mime, _read(i.key)) for i in job.inputs.select_related("source_version")
        ]
        result = OPS[job.tool](inputs, job.params or {}, progress)
        key = f"tools/{job.owner_id}/out/{secrets.token_hex(16)}{_ext(result.mime)}"
        get_storage().save(key, [result.data], result.mime)
        ToolJob.objects.filter(pk=job_id).update(
            status=ToolJob.Status.DONE,
            progress=100,
            result_key=key,
            result_mime=result.mime,
            result_name=result.name[:200],
            result_size=len(result.data),
            result_pages=result.pages,
            warnings=result.warnings,
            ocr_pages=result.ocr_pages,
            engine=result.engine[:40],
            finished_at=timezone.now(),
        )
        if result.ocr_pages:
            from apps.subscriptions import limits

            limits.record(job.chamber, "ocr_pages_month", result.ocr_pages)
    except ToolError as exc:
        _fail(job_id, exc.code, exc.message)
    except Exception as exc:  # noqa: BLE001 - recorded as a failed job, details only in the server log
        logger.error("tool job %s failed: %s", job_id, type(exc).__name__)
        _fail(job_id, "internal", "Something went wrong while processing the file. Please try again.")


def _fail(job_id: int, code: str, message: str) -> None:
    ToolJob.objects.filter(pk=job_id).update(
        status=ToolJob.Status.FAILED, error_code=code, error_message=message[:300], finished_at=timezone.now()
    )


def dispatch(job: ToolJob) -> None:
    """Start the job after the current transaction commits (Celery by default; a thread in the
    no-broker demo so the progress bar can be watched; inline when configured)."""
    mode = settings.TOOL_JOB_RUNNER

    def start() -> None:
        if mode == "thread":
            threading.Thread(target=run, args=(job.pk,), daemon=True).start()
        elif mode == "inline":
            run(job.pk)
        else:
            from .tasks import run_tool_job

            run_tool_job.delay(job.pk)

    transaction.on_commit(start)
