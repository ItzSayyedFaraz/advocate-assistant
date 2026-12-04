"""Forum models.

Advocate forum: a headline feed (own summary + link, never the article), discussions on
headlines or library judgments, threaded comments, agree/disagree with a written reason, polls,
pins, follows, bookmarks, reports, moderation actions and appeals. Edits keep their history.
Removed content is kept (with the reason) so moderators and appeals can see what was removed.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import PublicIdModel, TimeStampedModel

User = settings.AUTH_USER_MODEL


class ForumSettings(models.Model):
    """One row. Who may read, and the pin limits (B7.1, B7.5)."""

    class ReadAccess(models.TextChoices):
        ADVOCATES = "advocates", "Advocates and juniors (verified or not); only verified may post"
        VERIFIED = "verified", "Only verified advocates"

    read_access = models.CharField(max_length=20, choices=ReadAccess.choices, default=ReadAccess.ADVOCATES)
    own_pin_hours = models.PositiveSmallIntegerField(default=48)
    own_pin_limit = models.PositiveSmallIntegerField(default=1)
    site_pin_max_days = models.PositiveSmallIntegerField(default=30)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return "Forum settings"

    @classmethod
    def current(cls) -> ForumSettings:
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Topic(models.Model):
    slug = models.SlugField(max_length=60, unique=True)
    name_en = models.CharField(max_length=100)
    name_mr = models.CharField(max_length=100)
    order = models.PositiveSmallIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "name_en"]

    def __str__(self) -> str:
        return self.name_en


class HeadlineFeed(PublicIdModel, TimeStampedModel):
    """An RSS/Atom feed. Only each item's headline, link and date are stored - never its text."""

    name = models.CharField(max_length=120)
    url = models.URLField(max_length=500, unique=True)
    enabled = models.BooleanField(default=True)
    last_fetched_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    def __str__(self) -> str:
        return self.name


class Headline(PublicIdModel, TimeStampedModel):
    title = models.CharField(max_length=300)
    summary = models.TextField(blank=True, help_text="Our own short summary (never copied text).")
    source_url = models.URLField(max_length=600, unique=True)
    source_name = models.CharField(max_length=120)
    published_at = models.DateTimeField(null=True, blank=True)
    feed = models.ForeignKey(HeadlineFeed, null=True, blank=True, on_delete=models.SET_NULL)
    added_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    hidden = models.BooleanField(default=False)

    class Meta:
        ordering = ["-published_at", "-created_at"]

    def __str__(self) -> str:
        return self.title


class Status(models.TextChoices):
    VISIBLE = "visible", "Visible"
    REMOVED = "removed", "Removed by a moderator"
    DELETED = "deleted", "Deleted by the author"


class Discussion(PublicIdModel, TimeStampedModel):
    class PinScope(models.TextChoices):
        NONE = "", "Not pinned"
        OWN = "own", "Pinned by the author (top of its topic)"
        SITE = "site", "Pinned by a moderator (top of the forum)"

    author = models.ForeignKey(User, on_delete=models.PROTECT, related_name="forum_discussions")
    topic = models.ForeignKey(Topic, on_delete=models.PROTECT, related_name="discussions")
    title = models.CharField(max_length=200)
    body = models.TextField()
    court = models.ForeignKey("core.Court", null=True, blank=True, on_delete=models.SET_NULL)
    tags = models.JSONField(default=list, blank=True)
    headline = models.ForeignKey(Headline, null=True, blank=True, on_delete=models.SET_NULL)
    judgment = models.ForeignKey("library.Judgment", null=True, blank=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.VISIBLE)
    removed_reason = models.TextField(blank=True)
    pin_scope = models.CharField(max_length=4, choices=PinScope.choices, default="", blank=True)
    pinned_until = models.DateTimeField(null=True, blank=True)
    pinned_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    edited_at = models.DateTimeField(null=True, blank=True)
    last_activity_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-last_activity_at"]

    def __str__(self) -> str:
        return self.title


class DiscussionEdit(models.Model):
    discussion = models.ForeignKey(Discussion, on_delete=models.CASCADE, related_name="edits")
    editor = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    previous_title = models.CharField(max_length=200)
    previous_body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Edit of discussion {self.discussion_id}"


class Attachment(PublicIdModel, TimeStampedModel):
    discussion = models.ForeignKey(Discussion, on_delete=models.CASCADE, related_name="attachments")
    uploaded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    storage_key = models.CharField(max_length=200)
    name = models.CharField(max_length=200)
    mime = models.CharField(max_length=100)
    size = models.PositiveIntegerField()

    def __str__(self) -> str:
        return self.name


class Comment(PublicIdModel, TimeStampedModel):
    discussion = models.ForeignKey(Discussion, on_delete=models.CASCADE, related_name="comments")
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE, related_name="replies"
    )
    depth = models.PositiveSmallIntegerField(default=0)
    author = models.ForeignKey(User, on_delete=models.PROTECT, related_name="forum_comments")
    body = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.VISIBLE)
    removed_reason = models.TextField(blank=True)
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"Comment {self.public_id}"


class CommentEdit(models.Model):
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name="edits")
    previous_body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Edit of comment {self.comment_id}"


class Stance(PublicIdModel, TimeStampedModel):
    """Agree / disagree with a written reason (an opinion, not a finding of legal correctness)."""

    class Position(models.TextChoices):
        AGREE = "agree", "Agree"
        DISAGREE = "disagree", "Disagree"

    discussion = models.ForeignKey(Discussion, on_delete=models.CASCADE, related_name="stances")
    author = models.ForeignKey(User, on_delete=models.PROTECT, related_name="forum_stances")
    position = models.CharField(max_length=10, choices=Position.choices)
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.VISIBLE)
    removed_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["discussion", "author"], name="forum_one_stance_each")]

    def __str__(self) -> str:
        return f"{self.position} on {self.discussion_id}"


class Poll(models.Model):
    discussion = models.OneToOneField(Discussion, on_delete=models.CASCADE, related_name="poll")
    question = models.CharField(max_length=200)
    closes_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return self.question


class PollOption(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="options")
    text = models.CharField(max_length=120)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return self.text


class PollVote(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="votes")
    option = models.ForeignKey(PollOption, on_delete=models.CASCADE, related_name="votes")
    voter = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["poll", "voter"], name="forum_one_poll_vote_each")]

    def __str__(self) -> str:
        return f"Vote in poll {self.poll_id}"


class Follow(models.Model):
    class Kind(models.TextChoices):
        TOPIC = "topic", "Topic"
        ADVOCATE = "advocate", "Advocate"
        DISCUSSION = "discussion", "Discussion"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="forum_follows")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    topic = models.ForeignKey(Topic, null=True, blank=True, on_delete=models.CASCADE)
    advocate = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    discussion = models.ForeignKey(Discussion, null=True, blank=True, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "topic"], condition=Q(kind="topic"), name="forum_follow_topic"
            ),
            models.UniqueConstraint(
                fields=["user", "advocate"], condition=Q(kind="advocate"), name="forum_follow_advocate"
            ),
            models.UniqueConstraint(
                fields=["user", "discussion"], condition=Q(kind="discussion"), name="forum_follow_discussion"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.kind} follow"


class Bookmark(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="forum_bookmarks")
    discussion = models.ForeignKey(Discussion, on_delete=models.CASCADE, related_name="bookmarks")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "discussion"], name="forum_one_bookmark_each")]

    def __str__(self) -> str:
        return f"Bookmark {self.discussion_id}"


class Target(models.TextChoices):
    DISCUSSION = "discussion", "Discussion"
    COMMENT = "comment", "Comment"
    STANCE = "stance", "Agree/disagree reason"


class Report(PublicIdModel, TimeStampedModel):
    class Category(models.TextChoices):
        CONFIDENTIAL = "confidential", "Client-confidential information"
        ABUSIVE = "abusive", "Abusive or personal attack"
        SPAM = "spam", "Spam or advertising"
        MISLEADING = "misleading", "Misleading"
        OTHER = "other", "Other"

    class State(models.TextChoices):
        OPEN = "open", "Open"
        ACTIONED = "actioned", "Content removed"
        DISMISSED = "dismissed", "Dismissed"

    reporter = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    target_type = models.CharField(max_length=12, choices=Target.choices)
    discussion = models.ForeignKey(Discussion, on_delete=models.CASCADE, related_name="reports")
    comment = models.ForeignKey(Comment, null=True, blank=True, on_delete=models.CASCADE)
    stance = models.ForeignKey(Stance, null=True, blank=True, on_delete=models.CASCADE)
    category = models.CharField(max_length=15, choices=Category.choices)
    details = models.TextField(blank=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.OPEN)
    handled_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    handled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"Report {self.public_id}"


class ModerationAction(PublicIdModel, TimeStampedModel):
    class Action(models.TextChoices):
        REMOVE = "remove", "Removed"
        RESTORE = "restore", "Restored"
        WARN = "warn", "Warning"
        DISMISS = "dismiss", "Reports dismissed"
        PIN = "pin", "Pinned site-wide"
        UNPIN = "unpin", "Unpinned"

    moderator = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    action = models.CharField(max_length=10, choices=Action.choices)
    target_type = models.CharField(max_length=12, choices=Target.choices)
    discussion = models.ForeignKey(Discussion, on_delete=models.CASCADE, related_name="moderation")
    comment = models.ForeignKey(Comment, null=True, blank=True, on_delete=models.CASCADE)
    stance = models.ForeignKey(Stance, null=True, blank=True, on_delete=models.CASCADE)
    target_user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    reason = models.TextField()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.action} {self.target_type}"


class Appeal(PublicIdModel, TimeStampedModel):
    class State(models.TextChoices):
        PENDING = "pending", "Waiting for a moderator"
        UPHELD = "upheld", "Removal upheld"
        REVERSED = "reversed", "Removal reversed (restored)"

    action = models.OneToOneField(ModerationAction, on_delete=models.CASCADE, related_name="appeal")
    appellant = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    text = models.TextField()
    state = models.CharField(max_length=10, choices=State.choices, default=State.PENDING)
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decision_reason = models.TextField(blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"Appeal {self.public_id}"
