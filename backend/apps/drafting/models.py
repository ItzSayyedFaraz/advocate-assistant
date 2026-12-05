"""Drafting: rich-text drafts, court-format presets, templates, letterheads.

Draft text lives in the Phase 3 version engine (reviews.VersionedRecord of kind "draft"),
so drafts get working copies, commits, review and merge for free. Presets and templates
written by us are labelled "Unverified" until a practising advocate approves them.
"""

from django.conf import settings
from django.db import models

from apps.core.models import PublicIdModel, TimeStampedModel


class ApprovalStatus(models.TextChoices):
    UNVERIFIED = "unverified", "Unverified"
    APPROVED = "approved_by_advocate", "Approved by advocate"


PAPERS = [("A4", "A4"), ("Legal", "Legal")]
FONTS = [("Noto Sans Devanagari", "Noto Sans Devanagari"), ("Mukta", "Mukta")]


class CourtPreset(PublicIdModel, TimeStampedModel):
    chamber = models.ForeignKey(
        "chambers.Chamber", null=True, blank=True, on_delete=models.CASCADE, related_name="court_presets"
    )  # null = built-in starting point
    code = models.SlugField(max_length=60)
    name_en = models.CharField(max_length=150)
    name_mr = models.CharField(max_length=150)
    paper = models.CharField(max_length=10, choices=PAPERS, default="A4")
    margin_top_mm = models.PositiveSmallIntegerField(default=25)
    margin_right_mm = models.PositiveSmallIntegerField(default=25)
    margin_bottom_mm = models.PositiveSmallIntegerField(default=25)
    margin_left_mm = models.PositiveSmallIntegerField(default=35)
    font_family = models.CharField(max_length=40, choices=FONTS, default="Noto Sans Devanagari")
    font_size_pt = models.DecimalField(max_digits=4, decimal_places=1, default=12)
    line_spacing = models.DecimalField(max_digits=3, decimal_places=2, default=1.5)
    # Text blocks with {{placeholders}}, per language:
    # {"cause_title": {"en": "...", "mr": "..."}, "verification": {...}, "signature": {...}}
    blocks = models.JSONField(default=dict, blank=True)
    approval_status = models.CharField(
        max_length=30, choices=ApprovalStatus.choices, default=ApprovalStatus.UNVERIFIED
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    based_on = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name_en"]
        constraints = [
            models.UniqueConstraint(fields=["chamber", "code"], name="unique_preset_code_per_chamber")
        ]

    def __str__(self) -> str:
        return self.name_en


class Template(PublicIdModel, TimeStampedModel):
    class Category(models.TextChoices):
        VAKALATNAMA = "vakalatnama", "Vakalatnama"
        APPLICATION = "application", "Application"
        AFFIDAVIT = "affidavit", "Affidavit"
        NOTICE = "notice", "Legal notice"
        WRITTEN_STATEMENT = "written_statement", "Written statement"
        REPLY = "reply", "Reply"
        PETITION = "petition", "Petition"
        AGREEMENT = "agreement", "Agreement"
        LETTER = "letter", "Letter"
        OTHER = "other", "Other"

    chamber = models.ForeignKey(
        "chambers.Chamber", null=True, blank=True, on_delete=models.CASCADE, related_name="templates"
    )  # null = built-in library
    code = models.SlugField(max_length=80, blank=True)
    category = models.CharField(max_length=30, choices=Category.choices)
    language = models.CharField(max_length=5, choices=[("en", "English"), ("mr", "Marathi"), ("hi", "Hindi")])
    title = models.CharField(max_length=200)
    description = models.CharField(max_length=300, blank=True)
    body = models.JSONField()  # rich-text document (ProseMirror JSON) with {{placeholders}}
    approval_status = models.CharField(
        max_length=30, choices=ApprovalStatus.choices, default=ApprovalStatus.UNVERIFIED
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    is_active = models.BooleanField(default=True)
    # Platform review of built-in templates (admin console, B9). Not a legal-correctness guarantee.
    platform_review = models.CharField(
        max_length=15,
        blank=True,
        choices=[("reviewed", "Checked by the platform"), ("needs_changes", "Needs changes")],
    )
    platform_review_note = models.CharField(max_length=500, blank=True)
    platform_reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    platform_reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["category", "language", "title"]

    def __str__(self) -> str:
        return self.title


class Draft(PublicIdModel, TimeStampedModel):
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="drafts")
    case = models.ForeignKey("cases.Case", on_delete=models.CASCADE, related_name="drafts")
    record = models.OneToOneField("reviews.VersionedRecord", on_delete=models.CASCADE, related_name="draft")
    title = models.CharField(max_length=200)
    language = models.CharField(max_length=5, default="mr")
    preset = models.ForeignKey(
        CourtPreset, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    template = models.ForeignKey(Template, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # {"paper","margins":{top,right,bottom,left},"font_family","font_size","line_spacing",
    #  "header","footer","page_numbers","letterhead"}
    page_setup = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return self.title


class Letterhead(TimeStampedModel):
    """An advocate's own letterhead, printed at the top of the first page when chosen."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="letterhead")
    heading = models.CharField(max_length=150, blank=True)  # e.g. "Adv. Meera Joshi"
    subheading = models.CharField(
        max_length=200, blank=True
    )  # e.g. "B.A. LL.B., Enrolment No. MAH/1234/2010"
    address = models.CharField(max_length=300, blank=True)
    contact = models.CharField(max_length=200, blank=True)  # phone · email

    def __str__(self) -> str:
        return self.heading or f"Letterhead {self.user_id}"
