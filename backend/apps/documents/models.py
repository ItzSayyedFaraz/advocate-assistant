"""Case document workspace and personal downloads area.

- CaseFolder: simple folders inside a case.
- CaseDocument: one document (e.g. "Plaint") with tags and a current version.
- DocumentVersion: every uploaded file is kept; a new upload becomes a new version.
- DownloadItem: a user's own files (letterhead, filled vakalatnamas, standard formats, exports).
"""

from django.conf import settings
from django.db import models

from apps.core.models import PublicIdModel, TimeStampedModel


class CaseFolder(PublicIdModel, TimeStampedModel):
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE)
    case = models.ForeignKey("cases.Case", on_delete=models.CASCADE, related_name="folders")
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["case", "name"], name="unique_folder_name_per_case")]

    def __str__(self) -> str:
        return self.name


class CaseDocument(PublicIdModel, TimeStampedModel):
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE)
    case = models.ForeignKey("cases.Case", on_delete=models.CASCADE, related_name="documents")
    folder = models.ForeignKey(
        CaseFolder, null=True, blank=True, on_delete=models.SET_NULL, related_name="documents"
    )
    title = models.CharField(max_length=200)
    tags = models.JSONField(default=list, blank=True)  # short labels, e.g. ["plaint", "annexure"]
    tags_text = models.CharField(max_length=500, blank=True, editable=False)  # for search
    current_version = models.ForeignKey(
        "DocumentVersion", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    archived_at = models.DateTimeField(null=True, blank=True)  # originals are never deleted

    class Meta:
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["case", "archived_at"])]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs):
        self.tags_text = " ".join(self.tags or [])[:500]
        if kwargs.get("update_fields") is not None and "tags" in kwargs["update_fields"]:
            kwargs["update_fields"] = [*kwargs["update_fields"], "tags_text"]
        super().save(*args, **kwargs)


class DocumentVersion(PublicIdModel):
    document = models.ForeignKey(CaseDocument, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    storage_key = models.CharField(max_length=200)
    mime = models.CharField(max_length=100)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    original_name = models.CharField(max_length=200, blank=True)
    note = models.CharField(max_length=300, blank=True)
    text_content = models.TextField(blank=True)  # extracted text for search (PDF/Word; OCR in Phase 5)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["document", "number"], name="unique_version_number_per_document")
        ]

    def __str__(self) -> str:
        return f"{self.document_id} v{self.number}"


class DownloadItem(PublicIdModel, TimeStampedModel):
    class Kind(models.TextChoices):
        LETTERHEAD = "letterhead", "Letterhead"
        VAKALATNAMA = "vakalatnama", "Filled vakalatnama"
        FORMAT = "format", "Standard format"
        EXPORT = "export", "Exported draft"
        OTHER = "other", "Other"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="downloads")
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.OTHER)
    storage_key = models.CharField(max_length=200)
    mime = models.CharField(max_length=100)
    size = models.PositiveBigIntegerField()
    original_name = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title
