"""Forum rules that are more than a database write: pins, notifications, headline feeds."""

from __future__ import annotations

import datetime as dt
import email.utils
import ipaddress
import logging
import socket
import urllib.parse
import urllib.request

from django.db.models import Q
from django.utils import timezone
from lxml import etree
from rest_framework.exceptions import ValidationError

from apps.notifications.service import notify

from .models import Discussion, Follow, ForumSettings, Headline, HeadlineFeed, Status

log = logging.getLogger(__name__)

# ------------------------------------------------------------------------------------- visibility


def readable_discussions(user):
    """Discussions this reader may open: visible ones; a removed one only for its author and moderators."""
    from .access import is_moderator

    qs = Discussion.objects.select_related("author", "topic", "court", "headline", "judgment")
    if is_moderator(user):
        return qs.exclude(status=Status.DELETED)
    return qs.filter(Q(status=Status.VISIBLE) | Q(status=Status.REMOVED, author=user))


def is_pinned(d: Discussion, now=None) -> bool:
    return bool(d.pin_scope and d.pinned_until and d.pinned_until > (now or timezone.now()))


# -------------------------------------------------------------------------------------------- pins


def pin_own(d: Discussion, user) -> Discussion:
    """The author pins their own discussion to the top of its topic: limited number, limited time."""
    cfg = ForumSettings.current()
    now = timezone.now()
    if d.author_id != user.pk:
        raise ValidationError({"pin": ["You can pin only your own discussion."]}, code="not_author")
    if d.status != Status.VISIBLE:
        raise ValidationError({"pin": ["This discussion cannot be pinned."]}, code="not_visible")
    if d.pin_scope == Discussion.PinScope.SITE and is_pinned(d, now):
        raise ValidationError(
            {"pin": ["A moderator has already pinned this discussion."]}, code="site_pinned"
        )
    active = (
        Discussion.objects.filter(author=user, pin_scope=Discussion.PinScope.OWN, pinned_until__gt=now)
        .exclude(pk=d.pk)
        .count()
    )
    if active >= cfg.own_pin_limit:
        raise ValidationError(
            {
                "pin": [
                    f"You can have {cfg.own_pin_limit} pinned discussion(s) at a time. Unpin the other one first."
                ]
            },
            code="pin_limit",
        )
    d.pin_scope = Discussion.PinScope.OWN
    d.pinned_until = now + dt.timedelta(hours=cfg.own_pin_hours)
    d.pinned_by = user
    d.save(update_fields=["pin_scope", "pinned_until", "pinned_by", "updated_at"])
    return d


def unpin(d: Discussion) -> Discussion:
    d.pin_scope, d.pinned_until, d.pinned_by = "", None, None
    d.save(update_fields=["pin_scope", "pinned_until", "pinned_by", "updated_at"])
    return d


# ---------------------------------------------------------------------------------- notifications


def link(d: Discussion, anchor: str = "") -> str:
    return f"/app/forum/discussions/{d.public_id}" + (f"#{anchor}" if anchor else "")


def _send(user, kind: str, title: str, body: str, url: str, key: str) -> None:
    notify(
        user=user, chamber=None, kind=kind, title=title[:200], body=body[:300], link=url, dedupe_key=key[:200]
    )


def _readers(users):
    from .access import can_read

    return [u for u in users if can_read(u)]


def on_new_discussion(d: Discussion) -> None:
    """Followers of the topic or of the author hear about a new discussion (in-app)."""
    follows = Follow.objects.filter(
        Q(kind=Follow.Kind.TOPIC, topic=d.topic) | Q(kind=Follow.Kind.ADVOCATE, advocate=d.author)
    ).select_related("user")
    users = {f.user for f in follows if f.user_id != d.author_id}
    for u in _readers(users):
        _send(u, "forum.new_discussion", f"New discussion: {d.title}", f"{d.author.full_name} in {d.topic.name_en}",
              link(d), f"forum:new:{d.pk}:{u.pk}")  # fmt: skip
    Follow.objects.get_or_create(user=d.author, kind=Follow.Kind.DISCUSSION, discussion=d)


def on_new_comment(comment, mentioned) -> None:
    d = comment.discussion
    told: set[int] = {comment.author_id}
    anchor = f"c-{comment.public_id}"
    if comment.parent_id and comment.parent.author_id not in told:
        u = comment.parent.author
        told.add(u.pk)
        if _readers([u]):
            _send(u, "forum.reply", f"{comment.author.full_name} replied to your comment", d.title, link(d, anchor),
                  f"forum:reply:{comment.pk}:{u.pk}")  # fmt: skip
    for u in _readers([m for m in mentioned if m.pk not in told]):
        told.add(u.pk)
        _send(u, "forum.mention", f"{comment.author.full_name} mentioned you", d.title, link(d, anchor),
              f"forum:mention:{comment.pk}:{u.pk}")  # fmt: skip
    followers = Follow.objects.filter(kind=Follow.Kind.DISCUSSION, discussion=d).select_related("user")
    for u in _readers([f.user for f in followers if f.user_id not in told]):
        _send(u, "forum.comment", f"New comment on: {d.title}", comment.author.full_name, link(d, anchor),
              f"forum:comment:{comment.pk}:{u.pk}")  # fmt: skip
    Follow.objects.get_or_create(user=comment.author, kind=Follow.Kind.DISCUSSION, discussion=d)


def on_mentions_in_discussion(d: Discussion, mentioned) -> None:
    for u in _readers([m for m in mentioned if m.pk != d.author_id]):
        _send(u, "forum.mention", f"{d.author.full_name} mentioned you", d.title, link(d),
              f"forum:mention-d:{d.pk}:{u.pk}")  # fmt: skip


def on_moderation(action) -> None:
    """Tell the author what a moderator did and why (removal, warning, restore)."""
    titles = {
        "remove": "A moderator removed your post",
        "warn": "A moderator sent you a warning",
        "restore": "Your post was restored",
    }
    if action.action in titles:
        _send(action.target_user, f"forum.moderation.{action.action}", titles[action.action], action.reason,
              link(action.discussion), f"forum:mod:{action.pk}")  # fmt: skip


def on_appeal_decided(appeal) -> None:
    title = "Your appeal was accepted" if appeal.state == "reversed" else "Your appeal was not accepted"
    _send(appeal.appellant, "forum.appeal", title, appeal.decision_reason, link(appeal.action.discussion),
          f"forum:appeal:{appeal.pk}")  # fmt: skip


# ------------------------------------------------------------------------------- headline feeds

MAX_FEED_BYTES = 1_000_000
MAX_ITEMS = 50


class FeedError(Exception):
    pass


def _public_host(url: str) -> None:
    """Only https, and only to hosts on the public internet (no internal addresses)."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise FeedError("Feed addresses must start with https://")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
    except OSError as exc:
        raise FeedError("The feed's address could not be found.") from exc
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise FeedError("Feeds on internal or private addresses are not allowed.")


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _public_host(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str) -> bytes:
    _public_host(url)
    opener = urllib.request.build_opener(_CheckedRedirects)
    req = urllib.request.Request(url, headers={"User-Agent": "AdvocateAssistant-Headlines/1.0"})  # noqa: S310
    with opener.open(req, timeout=10) as resp:  # noqa: S310 - https and public hosts checked above
        data = resp.read(MAX_FEED_BYTES + 1)
    if len(data) > MAX_FEED_BYTES:
        raise FeedError("The feed is too large.")
    return data


def _text(el, name: str) -> str:
    found = el.xpath(f"./*[local-name()='{name}']")
    return " ".join("".join(found[0].itertext()).split()) if found else ""


def _date(value: str) -> dt.datetime | None:
    value = value.strip()
    if not value:
        return None
    try:
        d = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            d = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=dt.UTC)


def parse_feed(data: bytes) -> list[dict]:
    """[{title, url, published_at}] from RSS 2.0 or Atom. Item text/descriptions are ignored."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)
    try:
        root = etree.fromstring(data, parser=parser)
    except etree.XMLSyntaxError as exc:
        raise FeedError("The feed could not be read.") from exc
    out = []
    for item in root.xpath("//*[local-name()='item' or local-name()='entry']")[:MAX_ITEMS]:
        url = _text(item, "link")
        if not url:  # Atom: <link href="..."/>
            hrefs = item.xpath("./*[local-name()='link'][not(@rel) or @rel='alternate']/@href")
            url = str(hrefs[0]) if hrefs else ""
        title = _text(item, "title")[:300]
        if not title or urllib.parse.urlsplit(url).scheme not in ("http", "https"):
            continue
        published = _date(_text(item, "pubDate") or _text(item, "published") or _text(item, "updated"))
        out.append({"title": title, "url": url[:600], "published_at": published})
    return out


def refresh_feed(feed: HeadlineFeed) -> int:
    """Add new headlines (title + link + date only). Returns how many were added."""
    added = 0
    try:
        items = parse_feed(fetch(feed.url))
        for it in items:
            _, created = Headline.objects.get_or_create(
                source_url=it["url"],
                defaults={
                    "title": it["title"],
                    "source_name": feed.name,
                    "published_at": it["published_at"],
                    "feed": feed,
                },
            )
            added += int(created)
        feed.last_error = ""
    except (FeedError, OSError, ValueError) as exc:
        feed.last_error = (
            str(exc)[:300]
            if isinstance(exc, FeedError)
            else f"Could not fetch the feed ({type(exc).__name__})."
        )
        log.warning("headline feed %s failed: %s", feed.pk, type(exc).__name__)
    feed.last_fetched_at = timezone.now()
    feed.save(update_fields=["last_error", "last_fetched_at", "updated_at"])
    return added
