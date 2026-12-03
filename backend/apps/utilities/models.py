"""PDF & document tool jobs (B5.6).

A ToolJob is one run of one tool (merge, OCR, Word -> PDF, ...) for one user. Inputs are either
the user's own uploads (copied into private storage for the job) or versions of case documents
(read in place, never changed). The output is a new private file; originals are always kept.
Jobs run in the background and report progress (0-100).
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import PublicIdModel, TimeStampedModel


class ToolJob(PublicIdModel, TimeStampedModel):
    class Tool(models.TextChoices):
        IMAGES_TO_PDF = "images_to_pdf", "Images to PDF"
        MERGE = "merge", "Merge PDFs"
        SPLIT = "split", "Split PDF"
        EXTRACT = "extract", "Extract pages"
        REORDER = "reorder", "Reorder pages"
        ROTATE = "rotate", "Rotate pages"
        COMPRESS = "compress", "Compress PDF"
        OCR = "ocr", "Searchable PDF (OCR)"
        EXTRACT_TEXT = "extract_text", "Extract text"
        PDF_TO_WORD = "pdf_to_word", "PDF to Word"
        WORD_TO_PDF = "word_to_pdf", "Word to PDF"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tool_jobs")
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="+")
    case = models.ForeignKey(  # set when the inputs came from one case's files
        "cases.Case", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    tool = models.CharField(max_length=20, choices=Tool.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    progress = models.PositiveSmallIntegerField(default=0)
    params = models.JSONField(default=dict, blank=True)
    warnings = models.JSONField(default=list, blank=True)  # [{"code": ..., "params": {...}}]
    error_code = models.CharField(max_length=40, blank=True)
    error_message = models.CharField(max_length=300, blank=True)
    result_key = models.CharField(max_length=200, blank=True)
    result_mime = models.CharField(max_length=100, blank=True)
    result_name = models.CharField(max_length=200, blank=True)
    result_size = models.PositiveBigIntegerField(default=0)
    result_pages = models.PositiveIntegerField(default=0)
    ocr_pages = models.PositiveIntegerField(default=0)  # for plan limits later (Phase 8)
    engine = models.CharField(max_length=40, blank=True)  # e.g. "tesseract 5.5", "builtin"
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["owner", "status"])]
        constraints = [
            models.CheckConstraint(condition=Q(progress__lte=100), name="tool_job_progress_max_100"),
            models.CheckConstraint(
                condition=~Q(status="done") | ~Q(result_key=""), name="tool_job_done_has_result"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.tool} ({self.status})"


class ToolJobInput(models.Model):
    job = models.ForeignKey(ToolJob, on_delete=models.CASCADE, related_name="inputs")
    position = models.PositiveSmallIntegerField()
    # Either a private copy of an upload made for this job ...
    storage_key = models.CharField(max_length=200, blank=True)
    # ... or a case document version, read in place and never changed.
    source_version = models.ForeignKey(
        "documents.DocumentVersion", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    name = models.CharField(max_length=200)
    mime = models.CharField(max_length=100)
    size = models.PositiveBigIntegerField()

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["job", "position"], name="unique_tool_input_position"),
            models.CheckConstraint(
                condition=(Q(source_version__isnull=True) & ~Q(storage_key=""))
                | (Q(source_version__isnull=False) & Q(storage_key="")),
                name="tool_input_upload_xor_version",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.job_id}:{self.position} {self.name}"

    @property
    def key(self) -> str:
        return self.source_version.storage_key if self.source_version_id else self.storage_key
