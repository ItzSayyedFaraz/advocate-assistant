"""Forum API. Every view checks on the server who may read, post or moderate (see access.py)."""

from __future__ import annotations

import datetime as dt

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import AccountType, User
from apps.audit import service as audit
from apps.core import files, signed_links
from apps.core.models import Court
from apps.documents.views import DOC_TYPES, clean_name, clean_tags

from . import access, services
from .access import CanReadForum, IsModerator, can_post, can_read, is_moderator, is_verified
from .models import (
    Appeal,
    Attachment,
    Bookmark,
    Comment,
    CommentEdit,
    Discussion,
    DiscussionEdit,
    Follow,
    ForumSettings,
    Headline,
    HeadlineFeed,
    ModerationAction,
    Poll,
    PollOption,
    PollVote,
    Report,
    Stance,
    Status,
    Target,
    Topic,
)

JSON_BODY = {"application/json": {"type": "object"}}  # documented by the views' validation
MAX_ATTACHMENTS = 3
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_DEPTH = 4
MIN_REASON = 20
APPEAL_DAYS = 30


class WriteThrottle(ScopedRateThrottle):
    """Limits writing (posts, comments, reasons, reports) per user; reading is not limited."""

    def allow_request(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return True
        view.throttle_scope = "forum_write"
        return super().allow_request(request, view)


class ForumView(APIView):
    permission_classes = [IsAuthenticated, CanReadForum]
    throttle_classes = [WriteThrottle]


# ------------------------------------------------------------------------------------- helpers


def _text(data, field: str, lo: int, hi: int, label: str, required: bool = True) -> str:
    value = str(data.get(field) or "").strip()
    if not value and not required:
        return ""
    if len(value) < lo:
        raise ValidationError({field: [f"{label} must be at least {lo} characters."]})
    if len(value) > hi:
        raise ValidationError({field: [f"{label} must be at most {hi} characters."]})
    return value


def person(u) -> dict:
    return {"public_id": str(u.public_id), "full_name": u.full_name, "verified": is_verified(u)}


def topic_json(t: Topic, followed: set[int] | None = None) -> dict:
    return {"slug": t.slug, "name_en": t.name_en, "name_mr": t.name_mr,
            "followed": t.pk in followed if followed is not None else False}  # fmt: skip


def headline_json(h: Headline) -> dict:
    return {
        "public_id": str(h.public_id), "title": h.title, "summary": h.summary, "source_url": h.source_url,
        "source_name": h.source_name, "published_at": h.published_at.isoformat() if h.published_at else None,
        "from_feed": h.feed_id is not None, "hidden": h.hidden, "created_at": h.created_at.isoformat(),
    }  # fmt: skip


def judgment_json(j) -> dict | None:
    if j is None:
        return None
    return {"public_id": str(j.public_id), "case_name": j.case_name, "court_name": j.court_name,
            "citation": j.neutral_citation or j.reported_citation or j.case_number,
            "decision_date": j.decision_date.isoformat() if j.decision_date else None}  # fmt: skip


def _can_see_removed(user, obj) -> bool:
    return is_moderator(user) or obj.author_id == user.pk


def discussion_summary(d: Discussion, user, now=None) -> dict:
    pinned = services.is_pinned(d, now)
    return {
        "public_id": str(d.public_id), "title": d.title, "topic": topic_json(d.topic), "author": person(d.author),
        "court": {"code": d.court.code, "name_en": d.court.name_en} if d.court else None, "tags": d.tags,
        "headline": headline_json(d.headline) if d.headline else None, "judgment": judgment_json(d.judgment),
        "status": d.status, "pin": d.pin_scope if pinned else "", "pinned_until": d.pinned_until.isoformat() if pinned else None,
        "comment_count": getattr(d, "n_comments", None), "agree_count": getattr(d, "n_agree", None),
        "disagree_count": getattr(d, "n_disagree", None), "created_at": d.created_at.isoformat(),
        "last_activity_at": d.last_activity_at.isoformat(), "edited": d.edited_at is not None,
    }  # fmt: skip


def comment_json(c: Comment, user) -> dict:
    show = c.status == Status.VISIBLE or (c.status == Status.REMOVED and _can_see_removed(user, c))
    return {
        "public_id": str(c.public_id), "parent": str(c.parent.public_id) if c.parent_id else None, "depth": c.depth,
        "author": person(c.author) if c.status != Status.DELETED else None, "body": c.body if show else "",
        "status": c.status, "removed_reason": c.removed_reason if show and c.status == Status.REMOVED else "",
        "mine": c.author_id == user.pk, "created_at": c.created_at.isoformat(),
        "edited": c.edited_at is not None,
    }  # fmt: skip


def stance_json(s: Stance, user) -> dict:
    return {"public_id": str(s.public_id), "author": person(s.author), "position": s.position, "reason": s.reason,
            "status": s.status, "removed_reason": s.removed_reason if s.status == Status.REMOVED else "",
            "mine": s.author_id == user.pk, "updated_at": s.updated_at.isoformat()}  # fmt: skip


def poll_json(p: Poll, user) -> dict:
    counts = dict(p.votes.values_list("option_id").annotate(n=Count("id")))
    mine = p.votes.filter(voter=user).values_list("option_id", flat=True).first()
    closed = bool(p.closes_at and p.closes_at <= timezone.now())
    return {
        "question": p.question, "closes_at": p.closes_at.isoformat() if p.closes_at else None, "closed": closed,
        "options": [{"id": o.pk, "text": o.text, "votes": counts.get(o.pk, 0)} for o in p.options.all()],
        "total": sum(counts.values()), "my_vote": mine,
    }  # fmt: skip


def discussion_detail(d: Discussion, user) -> dict:
    out = discussion_summary(d, user)
    show_body = d.status == Status.VISIBLE or _can_see_removed(user, d)
    comments = d.comments.select_related("author", "parent").all()
    stances = d.stances.select_related("author")
    if not is_moderator(user):
        stances = stances.filter(Q(status=Status.VISIBLE) | Q(author=user))
    stance_list = [stance_json(s, user) for s in stances]
    visible = [s for s in stance_list if s["status"] == Status.VISIBLE]
    poll = getattr(d, "poll", None) if Poll.objects.filter(discussion=d).exists() else None
    out.update({
        "body": d.body if show_body else "", "removed_reason": d.removed_reason if show_body else "",
        "comments": [comment_json(c, user) for c in comments],
        "comment_count": sum(1 for c in comments if c.status == Status.VISIBLE),
        "stances": stance_list,
        "agree_count": sum(1 for s in visible if s["position"] == "agree"),
        "disagree_count": sum(1 for s in visible if s["position"] == "disagree"),
        "poll": poll_json(poll, user) if poll else None,
        "attachments": [{"public_id": str(a.public_id), "name": a.name, "mime": a.mime, "size": a.size}
                        for a in d.attachments.all()],
        "mine": d.author_id == user.pk,
        "bookmarked": Bookmark.objects.filter(user=user, discussion=d).exists(),
        "following": Follow.objects.filter(user=user, kind=Follow.Kind.DISCUSSION, discussion=d).exists(),
        "following_author": Follow.objects.filter(user=user, kind=Follow.Kind.ADVOCATE, advocate=d.author).exists(),
        "edit_count": d.edits.count(),
        "appeal": _appeal_state(d, user),
    })  # fmt: skip
    return out


def _appeal_state(d: Discussion, user) -> dict | None:
    """For the author of a removed discussion: the removal and any appeal."""
    if d.status != Status.REMOVED or d.author_id != user.pk:
        return None
    act = d.moderation.filter(action="remove", target_type=Target.DISCUSSION).first()
    if act is None:
        return None
    appeal = getattr(act, "appeal", None) if Appeal.objects.filter(action=act).exists() else None
    return {"action": str(act.public_id), "state": appeal.state if appeal else None,
            "can_appeal": appeal is None and act.created_at > timezone.now() - dt.timedelta(days=APPEAL_DAYS)}  # fmt: skip


def get_discussion(request, public_id) -> Discussion:
    return get_object_or_404(services.readable_discussions(request.user), public_id=public_id)


def _mentioned(raw) -> list:
    ids = [str(x) for x in (raw or [])][:10]
    if not ids:
        return []
    users = User.objects.filter(public_id__in=ids, is_active=True)
    return [u for u in users if can_read(u)]


# -------------------------------------------------------------------------------- forum basics


class ForumMeView(APIView):
    """What this user may do in the forum (shown to anyone signed in, so the page can explain)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: None})
    def get(self, request):
        u = request.user
        cfg = ForumSettings.current()
        followed = set(
            Follow.objects.filter(user=u, kind=Follow.Kind.TOPIC).values_list("topic_id", flat=True)
        )
        readable = can_read(u)
        return Response({
            "can_read": readable, "can_post": can_post(u), "is_moderator": is_moderator(u), "verified": is_verified(u),
            "own_pin_hours": cfg.own_pin_hours, "own_pin_limit": cfg.own_pin_limit, "read_access": cfg.read_access,
            "topics": [topic_json(t, followed) for t in Topic.objects.filter(active=True)] if readable else [],
        })  # fmt: skip


class ForumSettingsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=JSON_BODY, responses={200: None})
    def patch(self, request):
        if request.user.account_type != AccountType.ADMIN:
            raise PermissionDenied("Only platform admins can change forum settings.")
        cfg = ForumSettings.current()
        data = request.data
        if "read_access" in data:
            if data["read_access"] not in ForumSettings.ReadAccess.values:
                raise ValidationError({"read_access": ["Choose a valid option."]})
            cfg.read_access = data["read_access"]
        for field, lo, hi in (
            ("own_pin_hours", 1, 168),
            ("own_pin_limit", 0, 5),
            ("site_pin_max_days", 1, 90),
        ):
            if field in data:
                try:
                    value = int(data[field])
                except (TypeError, ValueError):
                    raise ValidationError({field: ["Enter a whole number."]}) from None
                if not lo <= value <= hi:
                    raise ValidationError({field: [f"Must be between {lo} and {hi}."]})
                setattr(cfg, field, value)
        cfg.save()
        audit.record("forum.settings", request=request, metadata={"read_access": cfg.read_access})
        return Response({"read_access": cfg.read_access, "own_pin_hours": cfg.own_pin_hours,
                         "own_pin_limit": cfg.own_pin_limit, "site_pin_max_days": cfg.site_pin_max_days})  # fmt: skip


class MembersView(ForumView):
    """People to @mention: forum readers matching a name (name and id only)."""

    @extend_schema(parameters=[OpenApiParameter("q", str)], responses={200: None})
    def get(self, request):
        q = request.query_params.get("q", "").strip()
        if len(q) < 2:
            return Response([])
        users = User.objects.filter(
            full_name__icontains=q, is_active=True, account_type__in=[*access.LAWYERS, *access.MODERATORS]
        ).select_related("advocate_profile")[:20]
        return Response([person(u) for u in users if can_read(u)][:10])


# ------------------------------------------------------------------------------------ headlines


class HeadlinesView(ForumView):
    @extend_schema(parameters=[OpenApiParameter("q", str)], responses={200: None})
    def get(self, request):
        qs = Headline.objects.all()
        if not is_moderator(request.user) or request.query_params.get("all") != "1":
            qs = qs.filter(hidden=False)
        q = request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(summary__icontains=q) | Q(source_name__icontains=q))
        return Response([headline_json(h) for h in qs[:100]])

    @extend_schema(request=JSON_BODY, responses={201: None})
    def post(self, request):
        access.require_moderator(request.user)
        data = request.data
        url = _text(data, "source_url", 10, 600, "Link")
        if not url.startswith("https://") and not url.startswith("http://"):
            raise ValidationError({"source_url": ["Enter a web address starting with https://"]})
        if Headline.objects.filter(source_url=url).exists():
            raise ValidationError(
                {"source_url": ["This link is already in the headline feed."]}, code="duplicate"
            )
        published = parse_datetime(str(data.get("published_at") or "")) if data.get("published_at") else None
        h = Headline.objects.create(
            title=_text(data, "title", 5, 300, "Headline"),
            summary=_text(data, "summary", 0, 600, "Summary", required=False),
            source_url=url, source_name=_text(data, "source_name", 2, 120, "Source name"),
            published_at=published, added_by=request.user,
        )  # fmt: skip
        audit.record("forum.headline.add", request=request, obj=h)
        return Response(headline_json(h), status=status.HTTP_201_CREATED)


class HeadlineDetailView(ForumView):
    permission_classes = [IsAuthenticated, IsModerator]

    @extend_schema(request=JSON_BODY, responses={200: None})
    def patch(self, request, public_id):
        h = get_object_or_404(Headline, public_id=public_id)
        data = request.data
        if "title" in data:
            h.title = _text(data, "title", 5, 300, "Headline")
        if "summary" in data:
            h.summary = _text(data, "summary", 0, 600, "Summary", required=False)
        if "hidden" in data:
            h.hidden = bool(data["hidden"])
        h.save()
        audit.record("forum.headline.edit", request=request, obj=h, metadata={"hidden": h.hidden})
        return Response(headline_json(h))


def feed_json(f: HeadlineFeed) -> dict:
    return {"public_id": str(f.public_id), "name": f.name, "url": f.url, "enabled": f.enabled,
            "last_fetched_at": f.last_fetched_at.isoformat() if f.last_fetched_at else None,
            "last_error": f.last_error, "headlines": f.headline_set.count()}  # fmt: skip


class FeedsView(ForumView):
    permission_classes = [IsAuthenticated, IsModerator]

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response([feed_json(f) for f in HeadlineFeed.objects.order_by("name")])

    @extend_schema(request=JSON_BODY, responses={201: None})
    def post(self, request):
        url = _text(request.data, "url", 12, 500, "Feed address")
        if not url.startswith("https://"):
            raise ValidationError({"url": ["Feed addresses must start with https://"]})
        if HeadlineFeed.objects.filter(url=url).exists():
            raise ValidationError({"url": ["This feed is already added."]}, code="duplicate")
        f = HeadlineFeed.objects.create(
            name=_text(request.data, "name", 2, 120, "Name"), url=url, created_by=request.user
        )
        audit.record("forum.feed.add", request=request, obj=f)
        return Response(feed_json(f), status=status.HTTP_201_CREATED)


class FeedDetailView(ForumView):
    permission_classes = [IsAuthenticated, IsModerator]

    @extend_schema(request=JSON_BODY, responses={200: None})
    def patch(self, request, public_id):
        f = get_object_or_404(HeadlineFeed, public_id=public_id)
        if "enabled" in request.data:
            f.enabled = bool(request.data["enabled"])
            f.save(update_fields=["enabled", "updated_at"])
        audit.record("forum.feed.edit", request=request, obj=f, metadata={"enabled": f.enabled})
        return Response(feed_json(f))

    @extend_schema(request=JSON_BODY, responses={204: None})
    def delete(self, request, public_id):
        f = get_object_or_404(HeadlineFeed, public_id=public_id)
        audit.record("forum.feed.delete", request=request, obj=f)
        f.delete()  # its headlines stay (feed link set to empty)
        return Response(status=status.HTTP_204_NO_CONTENT)


class FeedRefreshView(ForumView):
    permission_classes = [IsAuthenticated, IsModerator]

    @extend_schema(request=JSON_BODY, responses={200: None})
    def post(self, request, public_id):
        f = get_object_or_404(HeadlineFeed, public_id=public_id)
        added = services.refresh_feed(f)
        f.refresh_from_db()
        return Response({**feed_json(f), "added": added})


# ---------------------------------------------------------------------------------- discussions


class Pages(PageNumberPagination):
    page_size = 20


def _poll_from(data) -> dict | None:
    raw = data.get("poll")
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise ValidationError({"poll": ["Invalid poll."]})
    question = _text(raw, "question", 5, 200, "Poll question")
    options = []
    for o in raw.get("options") or []:
        o = str(o).strip()[:120]
        if o and o.lower() not in [x.lower() for x in options]:
            options.append(o)
    if not 2 <= len(options) <= 6:
        raise ValidationError({"poll": ["A poll needs 2 to 6 different options."]})
    closes = parse_datetime(str(raw.get("closes_at") or "")) if raw.get("closes_at") else None
    if closes is not None and closes <= timezone.now():
        raise ValidationError({"poll": ["The closing time must be in the future."]})
    return {"question": question, "options": options, "closes_at": closes}


class DiscussionsView(ForumView):
    @extend_schema(
        operation_id="forum_discussions_list",
        parameters=[OpenApiParameter(p, str) for p in
                    ("q", "topic", "court", "tag", "headline", "judgment", "author", "following", "bookmarked", "sort", "mine")],
        responses={200: None},
    )  # fmt: skip
    def get(self, request):
        u, p, now = request.user, request.query_params, timezone.now()
        qs = services.readable_discussions(u).filter(status=Status.VISIBLE)
        if p.get("mine") == "1":
            qs = services.readable_discussions(u).filter(author=u).exclude(status=Status.DELETED)
        q = p.get("q", "").strip()
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(body__icontains=q) | Q(tags__icontains=q))
        if p.get("topic"):
            qs = qs.filter(topic__slug=p["topic"])
        if p.get("court"):
            qs = qs.filter(court__code=p["court"])
        if p.get("tag"):
            qs = qs.filter(tags__icontains=p["tag"])
        if p.get("headline"):
            qs = qs.filter(headline__public_id=p["headline"])
        if p.get("judgment"):
            qs = qs.filter(judgment__public_id=p["judgment"])
        if p.get("author"):
            qs = qs.filter(author__public_id=p["author"])
        if p.get("bookmarked") == "1":
            qs = qs.filter(bookmarks__user=u)
        if p.get("following") == "1":
            f = Follow.objects.filter(user=u)
            qs = qs.filter(
                Q(topic_id__in=f.filter(kind="topic").values("topic_id"))
                | Q(author_id__in=f.filter(kind="advocate").values("advocate_id"))
                | Q(pk__in=f.filter(kind="discussion").values("discussion_id"))
            )
        visible = Q(status=Status.VISIBLE)
        qs = qs.annotate(
            n_comments=Count("comments", filter=Q(comments__status=Status.VISIBLE), distinct=True),
            n_agree=Count("stances", filter=Q(stances__position="agree", stances__status=Status.VISIBLE), distinct=True),
            n_disagree=Count("stances", filter=Q(stances__position="disagree", stances__status=Status.VISIBLE),
                             distinct=True),
            pin_rank=Case(
                When(visible & Q(pin_scope="site", pinned_until__gt=now), then=Value(2)),
                # an author's own pin lifts the discussion to the top of its topic only
                *([When(visible & Q(pin_scope="own", pinned_until__gt=now), then=Value(1))] if p.get("topic") else []),
                default=Value(0), output_field=IntegerField(),
            ),
        )  # fmt: skip
        sort = p.get("sort", "active")
        order = {"new": "-created_at", "top": "-n_agree"}.get(sort, "-last_activity_at")
        if sort == "top":
            qs = qs.order_by("-pin_rank", "-n_agree", "-n_disagree", "-n_comments", "-last_activity_at")
        else:
            qs = qs.order_by("-pin_rank", order)
        pager = Pages()
        page = pager.paginate_queryset(qs.distinct(), request, view=self)
        return pager.get_paginated_response([discussion_summary(d, u, now) for d in page])

    @extend_schema(request=JSON_BODY, responses={201: None})
    def post(self, request):
        u, data = request.user, request.data
        access.require_post(u)
        if data.get("confirm_no_confidential") is not True:
            raise ValidationError(
                {
                    "confirm_no_confidential": [
                        "Confirm that the post contains no client-confidential information."
                    ]
                },
                code="confirm_required",
            )
        topic = Topic.objects.filter(slug=str(data.get("topic") or ""), active=True).first()
        if topic is None:
            raise ValidationError({"topic": ["Choose a topic."]})
        court = Court.objects.filter(code=data["court"]).first() if data.get("court") else None
        headline = (
            Headline.objects.filter(public_id=data["headline"], hidden=False).first()
            if data.get("headline")
            else None
        )
        judgment = None
        if data.get("judgment"):
            from apps.library.models import Judgment

            judgment = Judgment.objects.filter(public_id=data["judgment"]).first()
            if judgment is None:
                raise ValidationError({"judgment": ["That judgment is not in the library."]})
        if data.get("headline") and headline is None:
            raise ValidationError({"headline": ["That headline is not available."]})
        poll = _poll_from(data)
        title = _text(data, "title", 5, 200, "Title")
        body = _text(data, "body", 20, 20000, "Text")
        with transaction.atomic():
            d = Discussion.objects.create(
                author=u, topic=topic, title=title, body=body, court=court, tags=clean_tags(data.get("tags"))[:10],
                headline=headline, judgment=judgment, last_activity_at=timezone.now(),
            )  # fmt: skip
            if poll:
                p = Poll.objects.create(discussion=d, question=poll["question"], closes_at=poll["closes_at"])
                PollOption.objects.bulk_create(
                    [PollOption(poll=p, text=t, order=i) for i, t in enumerate(poll["options"])]
                )
        services.on_new_discussion(d)
        services.on_mentions_in_discussion(d, _mentioned(data.get("mentions")))
        audit.record("forum.discussion.create", request=request, obj=d, metadata={"topic": topic.slug})
        return Response(discussion_detail(d, u), status=status.HTTP_201_CREATED)


class DiscussionDetailView(ForumView):
    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        return Response(discussion_detail(get_discussion(request, public_id), request.user))

    @extend_schema(request=JSON_BODY, responses={200: None})
    def patch(self, request, public_id):
        d = get_discussion(request, public_id)
        u, data = request.user, request.data
        if d.author_id != u.pk or d.status != Status.VISIBLE:
            raise PermissionDenied("Only the author can edit this discussion.")
        access.require_post(u)
        title = _text(data, "title", 5, 200, "Title") if "title" in data else d.title
        body = _text(data, "body", 20, 20000, "Text") if "body" in data else d.body
        with transaction.atomic():
            if title != d.title or body != d.body:
                DiscussionEdit.objects.create(
                    discussion=d, editor=u, previous_title=d.title, previous_body=d.body
                )
                d.title, d.body, d.edited_at = title, body, timezone.now()
            if "tags" in data:
                d.tags = clean_tags(data.get("tags"))[:10]
            if "topic" in data:
                d.topic = get_object_or_404(Topic, slug=str(data["topic"]), active=True)
            if "court" in data:
                d.court = Court.objects.filter(code=data["court"]).first() if data["court"] else None
            d.save()
        audit.record("forum.discussion.edit", request=request, obj=d)
        return Response(discussion_detail(d, u))

    @extend_schema(request=JSON_BODY, responses={204: None})
    def delete(self, request, public_id):
        d = get_discussion(request, public_id)
        if d.author_id != request.user.pk:
            raise PermissionDenied("Only the author can delete this discussion.")
        d.status = Status.DELETED
        d.pin_scope, d.pinned_until = "", None
        d.save(update_fields=["status", "pin_scope", "pinned_until", "updated_at"])
        audit.record("forum.discussion.delete", request=request, obj=d)
        return Response(status=status.HTTP_204_NO_CONTENT)


class DiscussionHistoryView(ForumView):
    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        d = get_discussion(request, public_id)
        if d.status != Status.VISIBLE and not _can_see_removed(request.user, d):
            raise NotFound()
        return Response([{"title": e.previous_title, "body": e.previous_body, "replaced_at": e.created_at.isoformat()}
                         for e in d.edits.all()])  # fmt: skip


class AttachmentsView(ForumView):
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {"file": {"type": "string", "format": "binary"}},
            }
        },
        responses={201: None},
    )
    def post(self, request, public_id):
        d = get_discussion(request, public_id)
        if d.author_id != request.user.pk or d.status != Status.VISIBLE:
            raise PermissionDenied("Only the author can attach files.")
        access.require_post(request.user)
        if d.attachments.count() >= MAX_ATTACHMENTS:
            raise ValidationError(
                {"file": [f"At most {MAX_ATTACHMENTS} files per discussion."]}, code="too_many"
            )
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": ["Choose a file."]})
        mime = files.validate_upload(upload, DOC_TYPES, MAX_ATTACHMENT_BYTES)
        a = Attachment.objects.create(
            discussion=d, uploaded_by=request.user, storage_key=files.store_private(upload, mime, f"forum/{d.pk}"),
            name=clean_name(upload.name) or "file", mime=mime, size=upload.size,
        )  # fmt: skip
        audit.record("forum.attachment.add", request=request, obj=d, metadata={"mime": mime})
        return Response({"public_id": str(a.public_id), "name": a.name, "mime": a.mime, "size": a.size},
                        status=status.HTTP_201_CREATED)  # fmt: skip


def attachment_for(user, public_id) -> Attachment:
    """An attachment of a discussion this user may read (used by the signed download link too)."""
    if not can_read(user):
        raise NotFound()
    a = get_object_or_404(Attachment.objects.select_related("discussion"), public_id=public_id)
    if not services.readable_discussions(user).filter(pk=a.discussion_id).exists():
        raise NotFound()
    return a


class AttachmentLinkView(ForumView):
    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        a = attachment_for(request.user, public_id)
        disposition = (
            "inline"
            if request.query_params.get("inline") == "true" and a.mime != files.DOCX
            else "attachment"
        )
        return Response({"url": signed_links.make("forum", a.public_id, request.user, disposition),
                         "expires_in": settings.SIGNED_LINK_MAX_AGE})  # fmt: skip


# ------------------------------------------------------------------------------------- comments


class CommentsView(ForumView):
    @extend_schema(request=JSON_BODY, responses={201: None})
    def post(self, request, public_id):
        d = get_discussion(request, public_id)
        u, data = request.user, request.data
        access.require_post(u)
        if d.status != Status.VISIBLE:
            raise ValidationError({"body": ["This discussion is closed."]}, code="closed")
        body = _text(data, "body", 2, 5000, "Comment")
        parent = None
        if data.get("parent"):
            parent = get_object_or_404(Comment, public_id=data["parent"], discussion=d)
            while parent.depth >= MAX_DEPTH:  # very deep replies join the deepest allowed level
                parent = parent.parent
        c = Comment.objects.create(discussion=d, parent=parent, depth=(parent.depth + 1) if parent else 0,
                                   author=u, body=body)  # fmt: skip
        Discussion.objects.filter(pk=d.pk).update(last_activity_at=timezone.now())
        services.on_new_comment(c, _mentioned(data.get("mentions")))
        audit.record("forum.comment.create", request=request, obj=d)
        return Response(comment_json(c, u), status=status.HTTP_201_CREATED)


def get_comment(request, public_id) -> Comment:
    c = get_object_or_404(
        Comment.objects.select_related("discussion", "author", "parent"), public_id=public_id
    )
    if not services.readable_discussions(request.user).filter(pk=c.discussion_id).exists():
        raise NotFound()
    return c


class CommentDetailView(ForumView):
    @extend_schema(request=JSON_BODY, responses={200: None})
    def patch(self, request, public_id):
        c = get_comment(request, public_id)
        if c.author_id != request.user.pk or c.status != Status.VISIBLE:
            raise PermissionDenied("Only the author can edit this comment.")
        access.require_post(request.user)
        body = _text(request.data, "body", 2, 5000, "Comment")
        if body != c.body:
            with transaction.atomic():
                CommentEdit.objects.create(comment=c, previous_body=c.body)
                c.body, c.edited_at = body, timezone.now()
                c.save(update_fields=["body", "edited_at", "updated_at"])
        audit.record("forum.comment.edit", request=request, obj=c.discussion)
        return Response(comment_json(c, request.user))

    @extend_schema(request=JSON_BODY, responses={204: None})
    def delete(self, request, public_id):
        c = get_comment(request, public_id)
        if c.author_id != request.user.pk:
            raise PermissionDenied("Only the author can delete this comment.")
        c.status = Status.DELETED
        c.save(update_fields=["status", "updated_at"])  # replies stay; the text is no longer shown
        audit.record("forum.comment.delete", request=request, obj=c.discussion)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CommentHistoryView(ForumView):
    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        c = get_comment(request, public_id)
        if c.status != Status.VISIBLE and not _can_see_removed(request.user, c):
            raise NotFound()
        return Response(
            [{"body": e.previous_body, "replaced_at": e.created_at.isoformat()} for e in c.edits.all()]
        )


# ------------------------------------------------------------------------- stances, polls, pins


class StanceView(ForumView):
    @extend_schema(request=JSON_BODY, responses={200: None})
    def put(self, request, public_id):
        d = get_discussion(request, public_id)
        u, data = request.user, request.data
        access.require_post(u)
        if d.status != Status.VISIBLE:
            raise ValidationError({"position": ["This discussion is closed."]}, code="closed")
        if d.author_id == u.pk:
            raise ValidationError({"position": ["You cannot agree or disagree with your own discussion."]},
                                  code="own_discussion")  # fmt: skip
        position = str(data.get("position") or "")
        if position not in Stance.Position.values:
            raise ValidationError({"position": ["Choose agree or disagree."]})
        reason = str(data.get("reason") or "").strip()
        if len(reason) < MIN_REASON:
            raise ValidationError(
                {"reason": [f"Explain your view in at least {MIN_REASON} characters."]},
                code="reason_required",
            )
        if len(reason) > 1000:
            raise ValidationError({"reason": ["Keep the reason under 1000 characters."]})
        s = Stance.objects.filter(discussion=d, author=u).first()
        if s and s.status == Status.REMOVED:
            raise ValidationError({"reason": ["A moderator removed your earlier reason; you can appeal it."]},
                                  code="removed")  # fmt: skip
        if s:
            s.position, s.reason = position, reason
            s.save(update_fields=["position", "reason", "updated_at"])
        else:
            s = Stance.objects.create(discussion=d, author=u, position=position, reason=reason)
        Discussion.objects.filter(pk=d.pk).update(last_activity_at=timezone.now())
        audit.record("forum.stance", request=request, obj=d, metadata={"position": position})
        return Response(stance_json(s, u))

    @extend_schema(request=JSON_BODY, responses={204: None})
    def delete(self, request, public_id):
        d = get_discussion(request, public_id)
        Stance.objects.filter(discussion=d, author=request.user, status=Status.VISIBLE).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PollVoteView(ForumView):
    @extend_schema(request=JSON_BODY, responses={200: None})
    def post(self, request, public_id):
        d = get_discussion(request, public_id)
        access.require_post(request.user)
        poll = get_object_or_404(Poll, discussion=d)
        if d.status != Status.VISIBLE or (poll.closes_at and poll.closes_at <= timezone.now()):
            raise ValidationError({"option": ["This poll is closed."]}, code="poll_closed")
        option = get_object_or_404(PollOption, poll=poll, pk=request.data.get("option") or 0)
        try:
            with transaction.atomic():
                PollVote.objects.create(poll=poll, option=option, voter=request.user)
        except IntegrityError:
            raise ValidationError(
                {"option": ["You have already voted in this poll."]}, code="already_voted"
            ) from None
        return Response(poll_json(poll, request.user))


class PinView(ForumView):
    @extend_schema(request=JSON_BODY, responses={200: None})
    def post(self, request, public_id):
        d = get_discussion(request, public_id)
        access.require_post(request.user)
        services.pin_own(d, request.user)
        audit.record("forum.pin.own", request=request, obj=d)
        return Response(discussion_detail(d, request.user))

    @extend_schema(request=JSON_BODY, responses={200: None})
    def delete(self, request, public_id):
        d = get_discussion(request, public_id)
        if d.author_id != request.user.pk or d.pin_scope != Discussion.PinScope.OWN:
            raise PermissionDenied("You can unpin only your own pin.")
        services.unpin(d)
        return Response(discussion_detail(d, request.user))


# -------------------------------------------------------------------- follows and bookmarks


class BookmarkView(ForumView):
    @extend_schema(request=JSON_BODY, responses={204: None})
    def post(self, request, public_id):
        Bookmark.objects.get_or_create(user=request.user, discussion=get_discussion(request, public_id))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=JSON_BODY, responses={204: None})
    def delete(self, request, public_id):
        Bookmark.objects.filter(user=request.user, discussion=get_discussion(request, public_id)).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class FollowsView(ForumView):
    """Follow a topic, an advocate or a discussion: {kind, target} (topic slug or public id)."""

    @extend_schema(responses={200: None})
    def get(self, request):
        f = Follow.objects.filter(user=request.user).select_related("topic", "advocate", "discussion")
        return Response({
            "topics": [x.topic.slug for x in f if x.kind == "topic"],
            "advocates": [person(x.advocate) for x in f if x.kind == "advocate"],
            "discussions": [{"public_id": str(x.discussion.public_id), "title": x.discussion.title}
                            for x in f if x.kind == "discussion" and x.discussion.status == Status.VISIBLE],
        })  # fmt: skip

    def _target(self, request) -> dict:
        kind, target = str(request.data.get("kind") or ""), str(request.data.get("target") or "")
        if kind == "topic":
            return {"kind": kind, "topic": get_object_or_404(Topic, slug=target)}
        if kind == "advocate":
            other = get_object_or_404(User, public_id=target, is_active=True)
            if other.pk == request.user.pk or not can_read(other):
                raise ValidationError({"target": ["You cannot follow this person."]})
            return {"kind": kind, "advocate": other}
        if kind == "discussion":
            return {"kind": kind, "discussion": get_discussion(request, target)}
        raise ValidationError({"kind": ["Choose topic, advocate or discussion."]})

    @extend_schema(request=JSON_BODY, responses={204: None})
    def post(self, request):
        Follow.objects.get_or_create(user=request.user, **self._target(request))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=JSON_BODY, responses={204: None})
    def delete(self, request):
        Follow.objects.filter(user=request.user, **self._target(request)).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------------- reports


def _resolve_target(
    request, target_type: str, public_id
) -> tuple[Discussion, Comment | None, Stance | None, User]:
    if target_type == Target.DISCUSSION:
        d = get_discussion(request, public_id)
        return d, None, None, d.author
    if target_type == Target.COMMENT:
        c = get_comment(request, public_id)
        return c.discussion, c, None, c.author
    if target_type == Target.STANCE:
        s = get_object_or_404(Stance.objects.select_related("discussion", "author"), public_id=public_id)
        if not services.readable_discussions(request.user).filter(pk=s.discussion_id).exists():
            raise NotFound()
        return s.discussion, None, s, s.author
    raise ValidationError({"target_type": ["Choose discussion, comment or stance."]})


class ReportsView(ForumView):
    @extend_schema(request=JSON_BODY, responses={201: None})
    def post(self, request):
        data = request.data
        target_type = str(data.get("target_type") or "")
        d, c, s, author = _resolve_target(request, target_type, data.get("target"))
        if author.pk == request.user.pk:
            raise ValidationError({"target": ["You cannot report your own post."]})
        category = str(data.get("category") or "")
        if category not in Report.Category.values:
            raise ValidationError({"category": ["Choose a reason."]})
        details = _text(data, "details", 0, 1000, "Details", required=False)
        if category == Report.Category.OTHER and len(details) < 5:
            raise ValidationError({"details": ["Say briefly what is wrong."]})
        if Report.objects.filter(reporter=request.user, target_type=target_type, discussion=d, comment=c, stance=s,
                                 state=Report.State.OPEN).exists():  # fmt: skip
            raise ValidationError({"target": ["You have already reported this."]}, code="already_reported")
        r = Report.objects.create(reporter=request.user, target_type=target_type, discussion=d, comment=c, stance=s,
                                  category=category, details=details)  # fmt: skip
        audit.record(
            "forum.report", request=request, obj=d, metadata={"category": category, "target": target_type}
        )
        return Response({"public_id": str(r.public_id)}, status=status.HTTP_201_CREATED)


# ------------------------------------------------------------------------------- moderation


def _target_snapshot(target_type, d, c, s) -> dict:
    obj = {"discussion": d, "comment": c, "stance": s}[target_type]
    text = {"discussion": d.body, "comment": c.body if c else "", "stance": s.reason if s else ""}[
        target_type
    ]
    return {"target_type": target_type, "target": str(obj.public_id), "discussion": {"public_id": str(d.public_id),
            "title": d.title}, "author": person(obj.author), "text": text[:2000], "status": obj.status}  # fmt: skip


class ModerationQueueView(ForumView):
    permission_classes = [IsAuthenticated, IsModerator]

    @extend_schema(responses={200: None})
    def get(self, request):
        groups: dict[tuple, dict] = {}
        reports = Report.objects.filter(state=Report.State.OPEN).select_related(
            "discussion__author", "comment__author", "stance__author", "reporter"
        )
        for r in reports:
            key = (r.target_type, r.discussion_id, r.comment_id, r.stance_id)
            g = groups.get(key)
            if g is None:
                g = groups[key] = {**_target_snapshot(r.target_type, r.discussion, r.comment, r.stance), "reports": [],
                                   "author_warnings": ModerationAction.objects.filter(
                                       target_user=(r.comment or r.stance or r.discussion).author, action="warn").count()}  # fmt: skip
            g["reports"].append({"category": r.category, "details": r.details, "reporter": r.reporter.full_name,
                                 "created_at": r.created_at.isoformat()})  # fmt: skip
        appeals = Appeal.objects.filter(state=Appeal.State.PENDING).select_related(
            "action__moderator", "action__discussion", "action__comment", "action__stance", "appellant"
        )
        return Response({
            "reports": sorted(groups.values(), key=lambda g: -len(g["reports"])),
            "appeals": [{
                "public_id": str(a.public_id), "text": a.text, "appellant": a.appellant.full_name,
                "created_at": a.created_at.isoformat(), "removal_reason": a.action.reason,
                "removed_by": a.action.moderator.full_name, "can_decide": a.action.moderator_id != request.user.pk,
                **_target_snapshot(a.action.target_type, a.action.discussion, a.action.comment, a.action.stance),
            } for a in appeals],
        })  # fmt: skip


def _set_status(target_type, d, c, s, new_status: str, reason: str) -> None:
    obj = {"discussion": d, "comment": c, "stance": s}[target_type]
    obj.status = new_status
    obj.removed_reason = reason if new_status == Status.REMOVED else ""
    fields = ["status", "removed_reason", "updated_at"]
    if target_type == "discussion" and new_status == Status.REMOVED:
        obj.pin_scope, obj.pinned_until = "", None
        fields += ["pin_scope", "pinned_until"]
    obj.save(update_fields=fields)


class ModerationActionsView(ForumView):
    """remove / restore / warn / dismiss / pin / unpin - each needs a reason and is recorded."""

    permission_classes = [IsAuthenticated, IsModerator]

    @extend_schema(parameters=[OpenApiParameter("user", str)], responses={200: None})
    def get(self, request):
        qs = ModerationAction.objects.select_related("moderator", "target_user", "discussion")
        if request.query_params.get("user"):
            qs = qs.filter(target_user__public_id=request.query_params["user"])
        return Response([{
            "public_id": str(a.public_id), "action": a.action, "target_type": a.target_type, "reason": a.reason,
            "moderator": a.moderator.full_name, "target_user": person(a.target_user),
            "discussion": {"public_id": str(a.discussion.public_id), "title": a.discussion.title},
            "created_at": a.created_at.isoformat(),
        } for a in qs[:200]])  # fmt: skip

    @extend_schema(request=JSON_BODY, responses={201: None})
    def post(self, request):
        data, mod = request.data, request.user
        action = str(data.get("action") or "")
        if action not in ModerationAction.Action.values:
            raise ValidationError({"action": ["Choose an action."]})
        target_type = str(data.get("target_type") or "")
        d, c, s, author = _resolve_target(request, target_type, data.get("target"))
        reason = _text(data, "reason", 5, 1000, "Reason")
        obj = {"discussion": d, "comment": c, "stance": s}.get(target_type)
        with transaction.atomic():
            if action == "remove":
                if obj.status != Status.VISIBLE:
                    raise ValidationError({"action": ["Only visible posts can be removed."]})
                _set_status(target_type, d, c, s, Status.REMOVED, reason)
            elif action == "restore":
                if obj.status != Status.REMOVED:
                    raise ValidationError({"action": ["Only removed posts can be restored."]})
                _set_status(target_type, d, c, s, Status.VISIBLE, "")
            elif action in ("pin", "unpin"):
                if target_type != "discussion" or d.status != Status.VISIBLE:
                    raise ValidationError({"action": ["Only visible discussions can be pinned."]})
                if action == "pin":
                    cfg = ForumSettings.current()
                    try:
                        days = int(data.get("days") or 7)
                    except (TypeError, ValueError):
                        days = 0
                    if not 1 <= days <= cfg.site_pin_max_days:
                        raise ValidationError({"days": [f"Pin for 1 to {cfg.site_pin_max_days} days."]})
                    d.pin_scope, d.pinned_until, d.pinned_by = (
                        "site",
                        timezone.now() + dt.timedelta(days=days),
                        mod,
                    )
                    d.save(update_fields=["pin_scope", "pinned_until", "pinned_by", "updated_at"])
                else:
                    services.unpin(d)
            act = ModerationAction.objects.create(
                moderator=mod, action=action, target_type=target_type, discussion=d, comment=c, stance=s,
                target_user=author, reason=reason,
            )  # fmt: skip
            if action in ("remove", "dismiss"):
                Report.objects.filter(target_type=target_type, discussion=d, comment=c, stance=s,
                                      state=Report.State.OPEN).update(
                    state=Report.State.ACTIONED if action == "remove" else Report.State.DISMISSED,
                    handled_by=mod, handled_at=timezone.now())  # fmt: skip
        services.on_moderation(act)
        audit.record(f"forum.moderation.{action}", request=request, obj=d, metadata={"target": target_type})
        return Response({"public_id": str(act.public_id), "action": action}, status=status.HTTP_201_CREATED)


class AppealsView(ForumView):
    """The author of removed content asks for a second look (once per removal, within 30 days)."""

    @extend_schema(responses={200: None})
    def get(self, request):
        qs = Appeal.objects.filter(appellant=request.user).select_related("action__discussion")
        return Response([{"public_id": str(a.public_id), "state": a.state, "text": a.text,
                          "decision_reason": a.decision_reason, "discussion": a.action.discussion.title,
                          "created_at": a.created_at.isoformat()} for a in qs])  # fmt: skip

    @extend_schema(request=JSON_BODY, responses={201: None})
    def post(self, request):
        act = get_object_or_404(ModerationAction, public_id=request.data.get("action"), action="remove")
        if act.target_user_id != request.user.pk:
            raise NotFound()
        if Appeal.objects.filter(action=act).exists():
            raise ValidationError(
                {"action": ["You have already appealed this removal."]}, code="already_appealed"
            )
        if act.created_at < timezone.now() - dt.timedelta(days=APPEAL_DAYS):
            raise ValidationError(
                {"action": [f"Appeals must be made within {APPEAL_DAYS} days."]}, code="too_late"
            )
        target = {"discussion": act.discussion, "comment": act.comment, "stance": act.stance}[act.target_type]
        if target.status != Status.REMOVED:
            raise ValidationError({"action": ["This post is no longer removed."]})
        a = Appeal.objects.create(
            action=act, appellant=request.user, text=_text(request.data, "text", 10, 2000, "Appeal")
        )
        audit.record("forum.appeal", request=request, obj=act.discussion)
        return Response({"public_id": str(a.public_id), "state": a.state}, status=status.HTTP_201_CREATED)


class AppealDecideView(ForumView):
    permission_classes = [IsAuthenticated, IsModerator]

    @extend_schema(request=JSON_BODY, responses={200: None})
    def post(self, request, public_id):
        a = get_object_or_404(
            Appeal.objects.select_related("action"), public_id=public_id, state=Appeal.State.PENDING
        )
        if a.action.moderator_id == request.user.pk:
            raise PermissionDenied("Another moderator must decide an appeal against your own removal.")
        decision = str(request.data.get("decision") or "")
        if decision not in (Appeal.State.UPHELD, Appeal.State.REVERSED):
            raise ValidationError({"decision": ["Choose uphold or reverse."]})
        reason = _text(request.data, "reason", 5, 1000, "Reason")
        act = a.action
        with transaction.atomic():
            if decision == Appeal.State.REVERSED:
                _set_status(act.target_type, act.discussion, act.comment, act.stance, Status.VISIBLE, "")
                ModerationAction.objects.create(
                    moderator=request.user, action="restore", target_type=act.target_type, discussion=act.discussion,
                    comment=act.comment, stance=act.stance, target_user=act.target_user, reason=f"Appeal accepted: {reason}",
                )  # fmt: skip
            a.state, a.decided_by, a.decision_reason, a.decided_at = (
                decision,
                request.user,
                reason,
                timezone.now(),
            )
            a.save()
        services.on_appeal_decided(a)
        audit.record(
            "forum.appeal.decide", request=request, obj=act.discussion, metadata={"decision": decision}
        )
        return Response({"public_id": str(a.public_id), "state": a.state})
