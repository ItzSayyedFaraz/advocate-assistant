"""GitHub-style review for legal work.

- VersionedRecord: one document/record with an official ("main") version.
- Commit: an immutable saved version (main commits are the locked, official history).
- WorkingCopy: a member's own copy ("branch") of a record.
- ReviewRequest: something waiting for a senior's decision:
    * merge  – a working copy to be merged into main ("pull request")
    * action – a gated action (hearing outcome, payment, client message, note) to be applied
    * task   – a plain task submitted for review
- ApprovalRule: which actions by which members need approval.

The person who submitted can never decide their own request (server rule + DB check).
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from apps.core.models import PublicIdModel, TimeStampedModel


class VersionedRecord(PublicIdModel, TimeStampedModel):
    class Kind(models.TextChoices):
        WORK_DOCUMENT = "work_document", "Working document"
        DRAFT = "draft", "Draft (rich-text editor)"

    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="records")
    case = models.ForeignKey("cases.Case", on_delete=models.CASCADE, related_name="records")
    kind = models.CharField(max_length=30, choices=Kind.choices, default=Kind.WORK_DOCUMENT)
    title = models.CharField(max_length=200)
    main_commit = models.ForeignKey(
        "Commit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    def __str__(self) -> str:
        return self.title


class Commit(PublicIdModel):
    """A saved version. Never changed or deleted after it is written."""

    record = models.ForeignKey(VersionedRecord, on_delete=models.CASCADE, related_name="commits")
    working_copy = models.ForeignKey(
        "WorkingCopy", null=True, blank=True, on_delete=models.CASCADE, related_name="commits"
    )  # null = on the official (main) line
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    message = models.CharField(max_length=200)
    content = models.JSONField()  # {"blocks": [{"id": "...", "text": "..."}]}
    content_hash = models.CharField(max_length=64)
    is_locked = models.BooleanField(default=False)  # true for official (main) versions
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("Saved versions cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Saved versions cannot be deleted.")


class WorkingCopy(PublicIdModel, TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        SUBMITTED = "submitted", "Submitted for review"
        MERGED = "merged", "Merged"
        CLOSED = "closed", "Closed"

    record = models.ForeignKey(VersionedRecord, on_delete=models.CASCADE, related_name="working_copies")
    owner = models.ForeignKey("chambers.Membership", on_delete=models.CASCADE, related_name="working_copies")
    task = models.ForeignKey(
        "tasks.Task", null=True, blank=True, on_delete=models.SET_NULL, related_name="working_copies"
    )
    base_commit = models.ForeignKey(Commit, on_delete=models.PROTECT, related_name="+")
    head_commit = models.ForeignKey(Commit, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    # Unsaved editor state (not a version); cleared when the member saves a version.
    autosave = models.JSONField(null=True, blank=True)
    autosaved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["record", "owner"],
                condition=Q(status__in=["open", "submitted"]),
                name="one_live_working_copy_per_member",
            )
        ]


class ReviewRequest(PublicIdModel, TimeStampedModel):
    class Kind(models.TextChoices):
        MERGE = "merge", "Merge working copy"
        ACTION = "action", "Action needing approval"
        TASK = "task", "Task submitted for review"

    class Status(models.TextChoices):
        OPEN = "open", "Waiting for review"
        CHANGES_REQUESTED = "changes_requested", "Changes requested"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="reviews")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    author_membership = models.ForeignKey(
        "chambers.Membership", on_delete=models.PROTECT, related_name="review_requests"
    )
    note = models.TextField(blank=True, max_length=2000)
    case = models.ForeignKey(
        "cases.Case", null=True, blank=True, on_delete=models.CASCADE, related_name="review_requests"
    )
    task = models.ForeignKey(
        "tasks.Task", null=True, blank=True, on_delete=models.CASCADE, related_name="review_requests"
    )
    working_copy = models.ForeignKey(
        WorkingCopy, null=True, blank=True, on_delete=models.CASCADE, related_name="reviews"
    )
    # action requests: what to do, on what, with which (re-validated) input
    action = models.CharField(max_length=40, blank=True)
    target = models.CharField(max_length=64, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    summary = models.JSONField(default=dict, blank=True)  # display-only description
    result = models.JSONField(default=dict, blank=True)  # e.g. created object ids, message link
    merged_commit = models.ForeignKey(
        Commit, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["chamber", "status"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(decided_by__isnull=True) | ~Q(decided_by=F("author")),
                name="review_not_decided_by_author",
            )
        ]


class ReviewDecision(models.Model):
    class Decision(models.TextChoices):
        APPROVE = "approve", "Approve"
        REQUEST_CHANGES = "request_changes", "Request changes"
        REJECT = "reject", "Reject"

    review = models.ForeignKey(ReviewRequest, on_delete=models.CASCADE, related_name="decisions")
    review_author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decision = models.CharField(max_length=20, choices=Decision.choices)
    reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.CheckConstraint(condition=~Q(decided_by=F("review_author")), name="decision_not_by_author")
        ]

    def __str__(self) -> str:
        return f"{self.decision} on review {self.review_id}"


class ReviewComment(PublicIdModel, TimeStampedModel):
    review = models.ForeignKey(ReviewRequest, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    block_id = models.CharField(max_length=64, blank=True)  # paragraph anchor; blank = general
    commit = models.ForeignKey(Commit, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    body = models.TextField(max_length=2000)
    resolved = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at", "id"]


class ApprovalAction(models.TextChoices):
    NOTE_CREATE = "note.create", "Internal note on a case"
    DRAFT_FINALISE = "draft.finalise", "Change the official version of a document"
    HEARING_OUTCOME = "hearing.record_outcome", "Record hearing outcome / next date"
    CLIENT_MESSAGE = "client.message", "Message to a client"
    FEE_RECORD = "fee.record", "Record a payment or expense"


# WORKFLOW.md §5 defaults
DEFAULT_RULES: dict[str, bool] = {
    ApprovalAction.NOTE_CREATE: False,
    ApprovalAction.DRAFT_FINALISE: True,
    ApprovalAction.HEARING_OUTCOME: True,
    ApprovalAction.CLIENT_MESSAGE: True,
    ApprovalAction.FEE_RECORD: True,
}


class ApprovalRule(models.Model):
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="approval_rules")
    action = models.CharField(max_length=40, choices=ApprovalAction.choices)
    requires_approval = models.BooleanField()
    # Members who may act directly even though the rule is on.
    exempt_memberships = models.ManyToManyField("chambers.Membership", blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["chamber", "action"], name="one_rule_per_action")]

    def __str__(self) -> str:
        return f"{self.action}: {'approval' if self.requires_approval else 'direct'}"
