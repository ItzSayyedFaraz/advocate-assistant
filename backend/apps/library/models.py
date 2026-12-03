"""Research library: judgments and bare acts from free public sources, old/new code mapping,
per-user folders, bookmarks (with highlight + note), followed topics and digests.

Every stored document records where it came from (source, URL, licence, date retrieved,
date published, version). Paragraphs/sections are stored separately so that the AI assistant
(Phase 8) can link every statement to one exact stored paragraph or section.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class Source(models.Model):
    """A public data source and its licence/attribution rule."""

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=200)
    url = models.URLField(max_length=500)
    licence = models.CharField(max_length=100)
    attribution = models.CharField(
        max_length=300, help_text="Text shown next to every item from this source."
    )

    def __str__(self) -> str:
        return self.name


class IngestRun(models.Model):
    """One background import (judgments sample, an act, a mapping file)."""

    class Kind(models.TextChoices):
        JUDGMENTS = "judgments", "Judgments"
        ACT = "act", "Bare act"
        MAPPING = "mapping", "Old/new code mapping"
        EMBEDDINGS = "embeddings", "Embeddings"
        UPLOAD = "upload", "Uploaded document"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="runs")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    params = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    added = models.PositiveIntegerField(default=0)
    updated = models.PositiveIntegerField(default=0)
    skipped = models.PositiveIntegerField(default=0)
    failed = models.PositiveIntegerField(default=0)
    message = models.CharField(max_length=500, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    feed = models.ForeignKey("Feed", null=True, blank=True, on_delete=models.SET_NULL, related_name="runs")
    trigger = models.CharField(max_length=10, default="manual", help_text="manual | schedule | command")
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.kind} {self.created_at:%Y-%m-%d %H:%M} ({self.status})"


class Provenance(models.Model):
    """Common provenance fields (A: source, URL, licence, date retrieved, date published, version)."""

    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="+")
    source_key = models.CharField(
        max_length=200, help_text="Identifier inside the source (file name, act id)."
    )
    source_url = models.URLField(max_length=600)
    licence = models.CharField(max_length=100)
    retrieved_at = models.DateTimeField()
    version = models.PositiveIntegerField(default=1)
    content_hash = models.CharField(max_length=64)
    ingest_run = models.ForeignKey(
        IngestRun, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    origin_note = models.CharField(max_length=300, blank=True, help_text="Where an uploaded item came from.")
    # Scope: India first (Maharashtra sample); designed for all states and later other countries.
    country = models.CharField(max_length=2, default="IN", help_text="ISO 3166-1 alpha-2")
    state = models.CharField(max_length=80, blank=True, help_text="State / province, when it applies.")
    added_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Judgment(Provenance):
    class CourtLevel(models.TextChoices):
        SUPREME = "supreme", "Supreme Court"
        HIGH = "high", "High Court"

    class TextStatus(models.TextChoices):
        OK = "ok", "Text available"
        NEEDS_OCR = "needs_ocr", "Scanned - text not available yet"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    court_level = models.CharField(max_length=10, choices=CourtLevel.choices)
    court_name = models.CharField(max_length=120)
    court_code = models.CharField(max_length=20, blank=True, help_text="Code used by the source, e.g. 27~1.")
    court = models.ForeignKey(
        "core.Court", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    bench = models.CharField(max_length=80, blank=True)
    case_name = models.CharField(max_length=500)
    case_number = models.CharField(max_length=200, blank=True)
    cnr = models.CharField(max_length=40, blank=True)
    neutral_citation = models.CharField(max_length=60, blank=True)
    reported_citation = models.CharField(
        max_length=120, blank=True, help_text="As printed by the source (e.g. SCR)."
    )
    judges = models.JSONField(default=list, blank=True)
    decision_date = models.DateField(
        null=True, blank=True, help_text="Original judgment date (date published)."
    )
    disposal = models.CharField(max_length=200, blank=True)
    language = models.CharField(max_length=10, default="en")
    text_status = models.CharField(max_length=12, choices=TextStatus.choices, default=TextStatus.OK)
    page_count = models.PositiveIntegerField(default=0)
    search_text = models.TextField(blank=True, help_text="Lower-cased metadata used by the simple search.")

    class Meta:
        ordering = ["-decision_date", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["source", "source_key"], name="judgment_unique_in_source")
        ]
        indexes = [
            models.Index(fields=["court_level", "decision_date"]),
            models.Index(fields=["court_name", "decision_date"]),
            models.Index(fields=["neutral_citation"]),
            models.Index(fields=["added_at"]),
        ]

    def __str__(self) -> str:
        return self.case_name


class JudgmentParagraph(models.Model):
    """One paragraph. `number` is our stable sequential number (1..n) used for links and
    citations; `label` is the paragraph number printed in the judgment, when there is one."""

    judgment = models.ForeignKey(Judgment, on_delete=models.CASCADE, related_name="paragraphs")
    number = models.PositiveIntegerField()
    label = models.CharField(max_length=20, blank=True)
    page = models.PositiveIntegerField(default=1)
    text = models.TextField()
    embedding = models.BinaryField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["judgment", "number"]
        constraints = [models.UniqueConstraint(fields=["judgment", "number"], name="paragraph_unique_number")]

    def __str__(self) -> str:
        return f"para {self.number}"


class Act(Provenance):
    class Status(models.TextChoices):
        IN_FORCE = "in_force", "In force"
        REPEALED = "repealed", "Repealed"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    code = models.SlugField(max_length=40, unique=True, help_text="Short code, e.g. bns, ipc.")
    short_title = models.CharField(max_length=200)
    act_number = models.CharField(max_length=40, blank=True)
    year = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.IN_FORCE)
    status_note = models.CharField(max_length=300, blank=True)
    level = models.CharField(
        max_length=10,
        default="central",
        choices=[("central", "Central"), ("state", "State"), ("other", "Other")],
    )
    language = models.CharField(max_length=10, default="en")
    text_as_on = models.CharField(max_length=80, blank=True, help_text="Version date printed by the source.")
    published_date = models.DateField(null=True, blank=True, help_text="Date of enactment, if printed.")

    class Meta:
        ordering = ["short_title"]

    def __str__(self) -> str:
        return self.short_title


class Section(models.Model):
    act = models.ForeignKey(Act, on_delete=models.CASCADE, related_name="sections")
    number = models.CharField(max_length=20, help_text="As printed: 1, 53A, 498A, 21 (article).")
    order = models.PositiveIntegerField()
    heading = models.CharField(max_length=500, blank=True)
    chapter = models.CharField(max_length=300, blank=True)
    text = models.TextField()
    embedding = models.BinaryField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["act", "order"]
        constraints = [models.UniqueConstraint(fields=["act", "number"], name="section_unique_number")]

    def __str__(self) -> str:
        return f"{self.act.code} s.{self.number}"


class SectionMapping(models.Model):
    """Many-to-many correspondence between an old-code and a new-code section, with its source.
    A row with only one side filled means "new provision" or "dropped"."""

    class Relation(models.TextChoices):
        SAME = "same", "Same / substantially same"
        MODIFIED = "modified", "Modified"
        PART = "part", "Covers part"
        NEW = "new", "New provision (no old equivalent)"
        DROPPED = "dropped", "Dropped (no new equivalent)"

    old_section = models.ForeignKey(
        Section, null=True, blank=True, on_delete=models.CASCADE, related_name="maps_to"
    )
    new_section = models.ForeignKey(
        Section, null=True, blank=True, on_delete=models.CASCADE, related_name="maps_from"
    )
    relation = models.CharField(max_length=10, choices=Relation.choices, default=Relation.SAME)
    note = models.CharField(max_length=500, blank=True)
    source_name = models.CharField(max_length=300)
    source_url = models.URLField(max_length=600, blank=True)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(old_section__isnull=False) | Q(new_section__isnull=False),
                name="mapping_has_a_side",
            ),
            models.UniqueConstraint(fields=["old_section", "new_section"], name="mapping_unique_pair"),
        ]

    def __str__(self) -> str:
        return f"{self.old_section} -> {self.new_section}"


class Folder(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="research_folders"
    )
    name = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["owner", "name"], name="folder_unique_name")]

    def __str__(self) -> str:
        return self.name


class Bookmark(models.Model):
    """A saved judgment (optionally one paragraph = highlight) or section, with a private note."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="research_bookmarks"
    )
    folder = models.ForeignKey(
        Folder, null=True, blank=True, on_delete=models.SET_NULL, related_name="bookmarks"
    )
    judgment = models.ForeignKey(Judgment, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    paragraph = models.ForeignKey(
        JudgmentParagraph, null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    section = models.ForeignKey(Section, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    document = models.ForeignKey(
        "Document", null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    note = models.TextField(blank=True, max_length=5000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(judgment__isnull=False, section__isnull=True, document__isnull=True))
                | (
                    Q(
                        judgment__isnull=True,
                        section__isnull=False,
                        paragraph__isnull=True,
                        document__isnull=True,
                    )
                )
                | (
                    Q(
                        judgment__isnull=True,
                        section__isnull=True,
                        paragraph__isnull=True,
                        document__isnull=False,
                    )
                ),
                name="bookmark_one_target",
            ),
        ]

    def __str__(self) -> str:
        return f"bookmark {self.public_id}"


class TopicFollow(models.Model):
    class Frequency(models.TextChoices):
        WEEKLY = "weekly", "Weekly"
        MONTHLY = "monthly", "Monthly"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="research_follows"
    )
    query = models.CharField(max_length=200)
    court_level = models.CharField(max_length=10, blank=True)
    frequency = models.CharField(max_length=10, choices=Frequency.choices, default=Frequency.WEEKLY)
    email = models.BooleanField(default=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["query"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "query", "court_level"], name="follow_unique_topic")
        ]

    def __str__(self) -> str:
        return self.query


class Document(Provenance):
    """Other authentic material added by an administrator (rules, notifications, circulars,
    official reports, court practice directions ...). Stored with numbered paragraphs."""

    class Type(models.TextChoices):
        RULES = "rules", "Rules / regulations"
        NOTIFICATION = "notification", "Notification / gazette"
        CIRCULAR = "circular", "Circular / practice direction"
        REPORT = "report", "Official report (e.g. Law Commission)"
        FORM = "form", "Official form"
        OTHER = "other", "Other official document"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    title = models.CharField(max_length=500)
    doc_type = models.CharField(max_length=20, choices=Type.choices, default=Type.OTHER)
    authority = models.CharField(
        max_length=200, blank=True, help_text="Issuing body, e.g. High Court of Bombay."
    )
    reference = models.CharField(max_length=200, blank=True, help_text="Number printed on the document.")
    issued_date = models.DateField(null=True, blank=True)
    language = models.CharField(max_length=10, default="en")
    text_status = models.CharField(max_length=12, default="ok")
    page_count = models.PositiveIntegerField(default=0)
    file_key = models.CharField(max_length=300, blank=True)
    file_name = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-issued_date", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["source", "source_key"], name="document_unique_in_source")
        ]

    def __str__(self) -> str:
        return self.title


class DocumentParagraph(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="paragraphs")
    number = models.PositiveIntegerField()
    label = models.CharField(max_length=20, blank=True)
    page = models.PositiveIntegerField(default=1)
    text = models.TextField()
    embedding = models.BinaryField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["document", "number"]
        constraints = [models.UniqueConstraint(fields=["document", "number"], name="docpara_unique_number")]

    def __str__(self) -> str:
        return f"para {self.number}"


class Feed(models.Model):
    """A configured thing to keep in sync: a court's judgments for a year, or an act's text."""

    class Kind(models.TextChoices):
        SC_JUDGMENTS = "sc_judgments", "Supreme Court judgments (open dataset)"
        HC_JUDGMENTS = "hc_judgments", "High Court judgments (open dataset)"
        ACT = "act", "Bare act (India Code PDF)"

    class Schedule(models.TextChoices):
        MANUAL = "manual", "Manual only"
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"

    class Mode(models.TextChoices):
        NEW_ONLY = "new_only", "Add new items only (fast)"
        FULL_CHECK = "full_check", "Also re-check stored items for changes"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    config = models.JSONField(default=dict, blank=True)
    schedule = models.CharField(max_length=10, choices=Schedule.choices, default=Schedule.MANUAL)
    mode = models.CharField(max_length=12, choices=Mode.choices, default=Mode.NEW_ONLY)
    per_run_limit = models.PositiveIntegerField(default=200)
    enabled = models.BooleanField(default=True)
    state = models.JSONField(default=dict, blank=True, help_text="Sync progress, e.g. archive parts done.")
    last_synced_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["name"], name="feed_unique_name")]

    def __str__(self) -> str:
        return self.name


class LibrarySettings(models.Model):
    """One row: whether scheduled syncing runs, and when (India time)."""

    auto_sync = models.BooleanField(default=False)
    daily_hour = models.PositiveSmallIntegerField(default=2)
    weekly_weekday = models.PositiveSmallIntegerField(default=6, help_text="0 = Monday ... 6 = Sunday")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        verbose_name_plural = "Library settings"
        constraints = [
            models.CheckConstraint(condition=Q(daily_hour__lte=23), name="library_settings_hour"),
            models.CheckConstraint(condition=Q(weekly_weekday__lte=6), name="library_settings_weekday"),
        ]

    def __str__(self) -> str:
        return f"auto_sync={self.auto_sync}"

    @classmethod
    def current(cls) -> LibrarySettings:
        return cls.objects.get_or_create(pk=1)[0]
