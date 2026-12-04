"""Phase 9 - advocate forum: who may read/post (checked on the server), discussions with edit
history, threaded comments, agree/disagree with a written reason, polls, pins with limits, follows,
bookmarks, notifications, reports, moderation with reasons, appeals, headline feeds (headline +
link only) and attachments. Synthetic data only."""

from __future__ import annotations

import datetime as dt
import socket

import pytest
from django.utils import timezone

from apps.accounts.models import AccountType, VerificationStatus
from apps.audit.models import AuditEvent
from apps.forum import services
from apps.forum.models import Discussion, ForumSettings, Headline, HeadlineFeed, Report
from apps.notifications.models import Notification

from .conftest import client_for, make_user
from .test_documents import PDF

pytestmark = pytest.mark.django_db
BODY = "The Supreme Court has clarified the test for anticipatory bail in this synthetic matter."
REASON = "Because the judgment follows the settled line of authority on personal liberty."


def advocate(email, verified=True, account_type=AccountType.ADVOCATE, **extra):
    u = make_user(email, account_type=account_type, **extra)
    if verified:
        p = u.advocate_profile
        p.verification_status = VerificationStatus.VERIFIED
        p.save()
    return u


@pytest.fixture
def people(db):
    return {
        "asha": advocate("asha@forum.test", full_name="Asha Kulkarni"),
        "bhim": advocate("bhim@forum.test", full_name="Bhim Rao"),
        "chetan": advocate("chetan@forum.test", full_name="Chetan Pawar"),
        "unverified": advocate("new@forum.test", verified=False, full_name="New Advocate"),
        "junior": advocate("junior@forum.test", account_type=AccountType.JUNIOR, full_name="Junior Verified"),
        "client": make_user("client@forum.test", account_type=AccountType.CLIENT),
        "staff": make_user("staff@forum.test", account_type=AccountType.STAFF),
        "mod": make_user("mod@forum.test", account_type=AccountType.MODERATOR, full_name="Mona Moderator"),
        "mod2": make_user(
            "mod2@forum.test", account_type=AccountType.MODERATOR, full_name="Second Moderator"
        ),
    }


def start(user, **body):
    body = {"topic": "criminal", "title": "Anticipatory bail after arrest?", "body": BODY,
            "confirm_no_confidential": True, **body}  # fmt: skip
    return client_for(user).post("/api/v1/forum/discussions/", body, format="json")


def kinds(user) -> list[str]:
    return list(Notification.objects.filter(user=user).values_list("kind", flat=True))


def test_only_lawyers_read_and_only_verified_advocates_post(people):
    for who in ("client", "staff"):
        assert client_for(people[who]).get("/api/v1/forum/discussions/").status_code == 403
        assert client_for(people[who]).get("/api/v1/forum/me/").json()["can_read"] is False
    me = client_for(people["unverified"]).get("/api/v1/forum/me/").json()
    assert me["can_read"] is True and me["can_post"] is False and len(me["topics"]) >= 10
    r = start(people["unverified"])
    assert r.status_code == 403 and r.json()["code"] == "forum_not_verified"
    assert start(people["junior"]).status_code == 201  # a verified junior may post
    d = start(people["asha"]).json()
    assert (
        client_for(people["unverified"]).get(f"/api/v1/forum/discussions/{d['public_id']}/").status_code
        == 200
    )
    r = client_for(people["unverified"]).post(f"/api/v1/forum/discussions/{d['public_id']}/comments/",
                                              {"body": "Me too"}, format="json")  # fmt: skip
    assert r.status_code == 403
    assert client_for(people["mod"]).get(f"/api/v1/forum/discussions/{d['public_id']}/").status_code == 200
    # the platform can close reading to verified advocates only
    cfg = ForumSettings.current()
    cfg.read_access = ForumSettings.ReadAccess.VERIFIED
    cfg.save()
    assert client_for(people["unverified"]).get("/api/v1/forum/discussions/").status_code == 403
    assert client_for(people["bhim"]).get("/api/v1/forum/discussions/").status_code == 200


def test_settings_are_for_platform_admins(people):
    admin = make_user("admin@forum.test", account_type=AccountType.ADMIN)
    assert (
        client_for(people["mod"])
        .patch("/api/v1/forum/settings/", {"own_pin_hours": 24}, format="json")
        .status_code
        == 403
    )
    r = client_for(admin).patch(
        "/api/v1/forum/settings/", {"own_pin_hours": 24, "read_access": "verified"}, format="json"
    )
    assert r.status_code == 200 and ForumSettings.current().own_pin_hours == 24
    assert (
        client_for(admin).patch("/api/v1/forum/settings/", {"own_pin_limit": 9}, format="json").status_code
        == 400
    )


def test_new_discussion_needs_the_confidentiality_confirmation_and_keeps_edit_history(people):
    r = start(people["asha"], confirm_no_confidential=False)
    assert r.status_code == 400 and r.json()["code"] == "confirm_required"
    assert start(people["asha"], topic="no-such-topic").status_code == 400
    d = start(people["asha"], tags=["bail", "BNSS", "bail"], court="").json()
    assert d["tags"] == ["bail", "BNSS"] and d["mine"] is True and d["edit_count"] == 0
    url = f"/api/v1/forum/discussions/{d['public_id']}/"
    assert (
        client_for(people["bhim"]).patch(url, {"body": BODY + " Edited."}, format="json").status_code == 403
    )
    r = client_for(people["asha"]).patch(url, {"title": "Anticipatory bail - updated", "body": BODY + " Edited."},
                                         format="json")  # fmt: skip
    assert r.status_code == 200 and r.json()["edited"] is True and r.json()["edit_count"] == 1
    history = client_for(people["bhim"]).get(url + "history/").json()
    assert history[0]["title"] == "Anticipatory bail after arrest?" and history[0]["body"] == BODY
    # the author deletes it: gone for everyone
    assert client_for(people["asha"]).delete(url).status_code == 204
    assert client_for(people["bhim"]).get(url).status_code == 404
    # nothing of the text is written to the audit log
    events = AuditEvent.objects.filter(action__startswith="forum.discussion")
    assert events.count() == 3 and all(BODY not in str(e.metadata) for e in events)


def test_threaded_comments_mentions_and_follower_notifications(people):
    asha, bhim, chetan = people["asha"], people["bhim"], people["chetan"]
    d = start(asha).json()
    url = f"/api/v1/forum/discussions/{d['public_id']}/comments/"
    c1 = client_for(bhim).post(url, {"body": "Section 482 BNSS applies here."}, format="json").json()
    assert "forum.comment" in kinds(asha)  # the author follows their discussion
    reply = client_for(chetan).post(url, {"body": "Agreed, see the conditions.", "parent": c1["public_id"],
                                          "mentions": [str(asha.public_id), str(people["client"].public_id)]},
                                    format="json").json()  # fmt: skip
    assert reply["parent"] == c1["public_id"] and reply["depth"] == 1
    assert "forum.reply" in kinds(bhim) and "forum.mention" in kinds(asha)
    assert kinds(people["client"]) == []  # someone who cannot read the forum is never notified
    # very deep replies stop at the deepest allowed level
    parent = reply["public_id"]
    for _ in range(5):
        parent = (
            client_for(bhim)
            .post(url, {"body": "Deeper reply", "parent": parent}, format="json")
            .json()["public_id"]
        )
    detail = client_for(asha).get(f"/api/v1/forum/discussions/{d['public_id']}/").json()
    assert max(c["depth"] for c in detail["comments"]) == 4 and detail["comment_count"] == 7
    # editing a comment keeps the earlier text
    curl = f"/api/v1/forum/comments/{c1['public_id']}/"
    assert client_for(asha).patch(curl, {"body": "Not mine"}, format="json").status_code == 403
    assert (
        client_for(bhim)
        .patch(curl, {"body": "Section 482 BNSS (anticipatory bail)."}, format="json")
        .status_code
        == 200
    )
    assert client_for(asha).get(curl + "history/").json()[0]["body"] == "Section 482 BNSS applies here."
    assert client_for(bhim).delete(curl).status_code == 204
    gone = next(c for c in client_for(asha).get(f"/api/v1/forum/discussions/{d['public_id']}/").json()["comments"]
                if c["public_id"] == c1["public_id"])  # fmt: skip
    assert gone["status"] == "deleted" and gone["body"] == "" and gone["author"] is None


def test_agree_or_disagree_needs_a_written_reason(people):
    d = start(people["asha"]).json()
    url = f"/api/v1/forum/discussions/{d['public_id']}/stance/"
    r = client_for(people["bhim"]).put(url, {"position": "agree", "reason": "Yes"}, format="json")
    assert r.status_code == 400 and r.json()["code"] == "reason_required"
    r = client_for(people["asha"]).put(url, {"position": "agree", "reason": REASON}, format="json")
    assert r.status_code == 400 and r.json()["code"] == "own_discussion"
    assert (
        client_for(people["bhim"])
        .put(url, {"position": "agree", "reason": REASON}, format="json")
        .status_code
        == 200
    )
    assert (
        client_for(people["chetan"])
        .put(url, {"position": "disagree", "reason": REASON}, format="json")
        .status_code
        == 200
    )
    # changing one's mind replaces the earlier stance
    client_for(people["chetan"]).put(
        url, {"position": "agree", "reason": REASON + " On reflection."}, format="json"
    )
    detail = client_for(people["asha"]).get(f"/api/v1/forum/discussions/{d['public_id']}/").json()
    assert (detail["agree_count"], detail["disagree_count"]) == (2, 0) and len(detail["stances"]) == 2
    listed = client_for(people["asha"]).get("/api/v1/forum/discussions/").json()["results"][0]
    assert listed["agree_count"] == 2


def test_polls_one_vote_each_and_closing_time(people):
    poll = {"question": "Should bail hearings be recorded?", "options": ["Yes", "No", "yes", "Only video"]}
    d = start(people["asha"], poll=poll).json()
    assert [o["text"] for o in d["poll"]["options"]] == ["Yes", "No", "Only video"]
    url = f"/api/v1/forum/discussions/{d['public_id']}/poll/vote/"
    opt = d["poll"]["options"][0]["id"]
    r = client_for(people["bhim"]).post(url, {"option": opt}, format="json")
    assert r.status_code == 200 and r.json()["total"] == 1 and r.json()["my_vote"] == opt
    r = client_for(people["bhim"]).post(url, {"option": opt}, format="json")
    assert r.status_code == 400 and r.json()["code"] == "already_voted"
    assert start(people["asha"], poll={"question": "Only one option?", "options": ["Yes"]}).status_code == 400
    Discussion.objects.get(public_id=d["public_id"]).poll.__class__.objects.update(
        closes_at=timezone.now() - dt.timedelta(minutes=1)
    )
    r = client_for(people["chetan"]).post(url, {"option": opt}, format="json")
    assert r.status_code == 400 and r.json()["code"] == "poll_closed"


def test_own_pin_limit_and_time_and_moderator_site_pins(people):
    asha = people["asha"]
    first = start(asha, title="First pinned discussion").json()
    second = start(asha, title="Second discussion to pin").json()
    other = start(people["bhim"], title="Someone else's discussion", topic="civil").json()
    pin = lambda d, u=asha: client_for(u).post(f"/api/v1/forum/discussions/{d['public_id']}/pin/")  # noqa: E731
    r = pin(first)
    until = timezone.datetime.fromisoformat(r.json()["pinned_until"])
    assert r.status_code == 200 and r.json()["pin"] == "own"
    assert dt.timedelta(hours=47) < until - timezone.now() <= dt.timedelta(hours=48)
    r = pin(second)
    assert r.status_code == 400 and r.json()["code"] == "pin_limit"  # one active pin at a time
    assert pin(other).status_code == 400  # only your own
    # the own pin lifts the discussion to the top of its topic, not of the whole forum
    start(people["chetan"], title="Newest criminal discussion")
    in_topic = client_for(people["bhim"]).get("/api/v1/forum/discussions/?topic=criminal").json()["results"]
    everywhere = client_for(people["bhim"]).get("/api/v1/forum/discussions/").json()["results"]
    assert in_topic[0]["public_id"] == first["public_id"] and everywhere[0]["public_id"] != first["public_id"]
    # after 48 hours the pin lapses and another can be pinned
    Discussion.objects.filter(public_id=first["public_id"]).update(
        pinned_until=timezone.now() - dt.timedelta(minutes=1)
    )
    assert pin(second).status_code == 200
    # a moderator pins site-wide: top of every list
    r = client_for(people["mod"]).post("/api/v1/forum/moderation/actions/", {
        "action": "pin", "target_type": "discussion", "target": other["public_id"], "reason": "Important update", "days": 3,
    }, format="json")  # fmt: skip
    assert r.status_code == 201
    assert (
        client_for(asha).get("/api/v1/forum/discussions/").json()["results"][0]["public_id"]
        == other["public_id"]
    )
    assert client_for(asha).post("/api/v1/forum/moderation/actions/", {
        "action": "pin", "target_type": "discussion", "target": first["public_id"], "reason": "Self promotion",
    }, format="json").status_code == 403  # fmt: skip


def test_follows_bookmarks_search_and_filters(people):
    asha, bhim = people["asha"], people["bhim"]
    follows = client_for(bhim)
    assert (
        follows.post(
            "/api/v1/forum/follows/", {"kind": "topic", "target": "family"}, format="json"
        ).status_code
        == 204
    )
    assert follows.post("/api/v1/forum/follows/", {"kind": "advocate", "target": str(asha.public_id)},
                        format="json").status_code == 204  # fmt: skip
    d = start(asha, topic="family", title="Maintenance under section 144 BNSS").json()
    assert kinds(bhim).count("forum.new_discussion") == 1  # one notice, though two follows match
    start(people["chetan"], topic="family", title="Custody of a minor child", tags=["custody"])
    start(people["chetan"], topic="tax", title="GST registration for advocates")
    api = client_for(bhim)
    assert {x["title"] for x in api.get("/api/v1/forum/discussions/?following=1").json()["results"]} == {
        "Maintenance under section 144 BNSS", "Custody of a minor child"}  # fmt: skip
    assert api.get("/api/v1/forum/discussions/?q=custody").json()["count"] == 1
    assert api.get("/api/v1/forum/discussions/?tag=custody").json()["count"] == 1
    assert api.get("/api/v1/forum/discussions/?topic=tax").json()["count"] == 1
    assert api.post(f"/api/v1/forum/discussions/{d['public_id']}/bookmark/").status_code == 204
    assert [x["public_id"] for x in api.get("/api/v1/forum/discussions/?bookmarked=1").json()["results"]] == [
        d["public_id"]
    ]
    assert api.get("/api/v1/forum/follows/").json()["topics"] == ["family"]
    assert (
        api.delete("/api/v1/forum/follows/", {"kind": "topic", "target": "family"}, format="json").status_code
        == 204
    )


def test_report_remove_with_reason_appeal_and_restore(people):
    asha, bhim, mod, mod2 = people["asha"], people["bhim"], people["mod"], people["mod2"]
    d = start(asha).json()
    c = client_for(asha).post(f"/api/v1/forum/discussions/{d['public_id']}/comments/",
                              {"body": "My client Mr X told me privately..."}, format="json").json()  # fmt: skip
    report = {"target_type": "comment", "target": c["public_id"], "category": "confidential"}
    assert (
        client_for(asha).post("/api/v1/forum/reports/", report, format="json").status_code == 400
    )  # own post
    assert client_for(bhim).post("/api/v1/forum/reports/", report, format="json").status_code == 201
    r = client_for(bhim).post("/api/v1/forum/reports/", report, format="json")
    assert r.status_code == 400 and r.json()["code"] == "already_reported"
    client_for(people["chetan"]).post("/api/v1/forum/reports/", {**report, "category": "other", "details": "Client data"},
                                      format="json")  # fmt: skip
    # only moderators see the queue; reports on one post are grouped
    assert client_for(bhim).get("/api/v1/forum/moderation/queue/").status_code == 403
    queue = client_for(mod).get("/api/v1/forum/moderation/queue/").json()
    assert len(queue["reports"]) == 1 and len(queue["reports"][0]["reports"]) == 2
    act = {"action": "remove", "target_type": "comment", "target": c["public_id"]}
    assert (
        client_for(mod).post("/api/v1/forum/moderation/actions/", act, format="json").status_code == 400
    )  # reason needed
    r = client_for(mod).post("/api/v1/forum/moderation/actions/", {**act, "reason": "Client-confidential details."},
                             format="json")  # fmt: skip
    assert r.status_code == 201
    assert set(Report.objects.values_list("state", flat=True)) == {"actioned"}
    assert "forum.moderation.remove" in kinds(asha)

    def seen_by(u):
        return client_for(u).get(f"/api/v1/forum/discussions/{d['public_id']}/").json()["comments"][0]

    assert seen_by(bhim)["body"] == "" and seen_by(bhim)["status"] == "removed"
    assert (
        seen_by(asha)["body"].startswith("My client")
        and seen_by(asha)["removed_reason"] == "Client-confidential details."
    )
    # the author appeals once; the removing moderator cannot decide it
    action_id = r.json()["public_id"]
    assert (
        client_for(bhim)
        .post("/api/v1/forum/appeals/", {"action": action_id, "text": "Not mine"}, format="json")
        .status_code
        == 404
    )
    a = client_for(asha).post("/api/v1/forum/appeals/", {"action": action_id, "text": "The name is invented, not a client."},
                              format="json").json()  # fmt: skip
    assert client_for(asha).post("/api/v1/forum/appeals/", {"action": action_id, "text": "Again please, look again."},
                                 format="json").json()["code"] == "already_appealed"  # fmt: skip
    queue = client_for(mod).get("/api/v1/forum/moderation/queue/").json()
    assert queue["appeals"][0]["can_decide"] is False
    decide = f"/api/v1/forum/moderation/appeals/{a['public_id']}/decide/"
    assert (
        client_for(mod).post(decide, {"decision": "reversed", "reason": "Fine"}, format="json").status_code
        == 403
    )
    r = client_for(mod2).post(
        decide, {"decision": "reversed", "reason": "No real client data."}, format="json"
    )
    assert r.status_code == 200 and r.json()["state"] == "reversed"
    assert seen_by(bhim)["body"].startswith("My client") and "forum.appeal" in kinds(asha)
    # a warning is recorded against the author and they are told
    client_for(mod).post("/api/v1/forum/moderation/actions/", {"action": "warn", "target_type": "comment",
                         "target": c["public_id"], "reason": "Please avoid client details."}, format="json")  # fmt: skip
    history = client_for(mod).get(f"/api/v1/forum/moderation/actions/?user={asha.public_id}").json()
    assert [h["action"] for h in history] == ["warn", "restore", "remove"]
    assert "forum.moderation.warn" in kinds(asha)


def test_removed_discussion_is_hidden_except_for_author_and_moderators(people):
    d = start(people["asha"]).json()
    client_for(people["mod"]).post("/api/v1/forum/moderation/actions/", {
        "action": "remove", "target_type": "discussion", "target": d["public_id"], "reason": "Off topic advertising.",
    }, format="json")  # fmt: skip
    url = f"/api/v1/forum/discussions/{d['public_id']}/"
    assert client_for(people["bhim"]).get(url).status_code == 404
    mine = client_for(people["asha"]).get(url).json()
    assert mine["status"] == "removed" and mine["appeal"]["can_appeal"] is True
    assert client_for(people["bhim"]).get("/api/v1/forum/discussions/").json()["count"] == 0
    r = client_for(people["asha"]).post(url + "comments/", {"body": "Can I still comment?"}, format="json")
    assert r.status_code == 400 and r.json()["code"] == "closed"


def test_headlines_are_added_by_moderators_with_own_summary_and_link(people):
    body = {"title": "Supreme Court on bail conditions (synthetic)", "summary": "Our own two-line summary.",
            "source_url": "https://news.example.test/bail", "source_name": "Example News"}  # fmt: skip
    assert client_for(people["asha"]).post("/api/v1/forum/headlines/", body, format="json").status_code == 403
    h = client_for(people["mod"]).post("/api/v1/forum/headlines/", body, format="json").json()
    assert (
        client_for(people["mod"]).post("/api/v1/forum/headlines/", body, format="json").status_code == 400
    )  # duplicate
    d = start(people["asha"], headline=h["public_id"], topic="news").json()
    assert d["headline"]["source_url"] == "https://news.example.test/bail"
    found = client_for(people["bhim"]).get(f"/api/v1/forum/discussions/?headline={h['public_id']}").json()
    assert found["count"] == 1
    client_for(people["mod"]).patch(
        f"/api/v1/forum/headlines/{h['public_id']}/", {"hidden": True}, format="json"
    )
    assert client_for(people["bhim"]).get("/api/v1/forum/headlines/").json() == []


RSS = b"""<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]>
<rss version="2.0"><channel><title>Legal news</title>
<item><title>High Court on tenancy (synthetic)</title><link>https://news.example.test/a</link>
<description>FULL ARTICLE TEXT &e; must never be stored</description><pubDate>Tue, 01 Dec 2026 10:00:00 +0530</pubDate></item>
<item><title>No link item</title></item>
<item><title>Bad scheme</title><link>javascript:alert(1)</link></item>
</channel></rss>"""
ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Bar news</title>
<entry><title>Bar Council circular (synthetic)</title><link rel="alternate" href="https://bar.example.test/c1"/>
<summary>Body that must not be stored</summary><updated>2026-12-02T08:00:00Z</updated></entry></feed>"""


def test_feeds_store_only_headline_link_and_date(people, monkeypatch):
    items = services.parse_feed(RSS)
    assert items == [{"title": "High Court on tenancy (synthetic)", "url": "https://news.example.test/a",
                      "published_at": items[0]["published_at"]}]  # fmt: skip
    assert items[0]["published_at"].isoformat() == "2026-12-01T10:00:00+05:30"
    assert services.parse_feed(ATOM)[0]["url"] == "https://bar.example.test/c1"
    api = client_for(people["mod"])
    assert api.post("/api/v1/forum/feeds/", {"name": "Plain", "url": "http://news.example.test/rss"},
                    format="json").status_code == 400  # fmt: skip
    f = api.post(
        "/api/v1/forum/feeds/",
        {"name": "Example News", "url": "https://news.example.test/rss"},
        format="json",
    ).json()
    assert client_for(people["asha"]).get("/api/v1/forum/feeds/").status_code == 403
    monkeypatch.setattr(services, "fetch", lambda url: RSS)
    r = api.post(f"/api/v1/forum/feeds/{f['public_id']}/refresh/").json()
    assert r["added"] == 1 and r["last_error"] == ""
    h = Headline.objects.get()
    assert h.summary == "" and h.source_name == "Example News" and "FULL ARTICLE" not in h.title
    assert api.post(f"/api/v1/forum/feeds/{f['public_id']}/refresh/").json()["added"] == 0  # no duplicates


def test_feed_fetch_refuses_internal_addresses(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("10.0.0.5", 443))])
    with pytest.raises(services.FeedError, match="internal"):
        services.fetch("https://feeds.example.test/rss")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 443))])
    with pytest.raises(services.FeedError):
        services.fetch("https://localhost/rss")
    with pytest.raises(services.FeedError, match="https"):
        services.fetch("http://feeds.example.test/rss")
    feed = HeadlineFeed.objects.create(name="Internal", url="https://intranet.example.test/rss")
    assert services.refresh_feed(feed) == 0
    feed.refresh_from_db()
    assert "internal" in feed.last_error


def test_attachments_for_readers_only(people):
    from django.core.files.uploadedfile import SimpleUploadedFile

    d = start(people["asha"]).json()
    url = f"/api/v1/forum/discussions/{d['public_id']}/attachments/"

    def up(u, name="order.pdf"):
        return client_for(u).post(url, {"file": SimpleUploadedFile(name, PDF, "application/pdf")})

    assert up(people["bhim"]).status_code == 403
    a = up(people["asha"]).json()
    exe = client_for(people["asha"]).post(
        url, {"file": SimpleUploadedFile("x.pdf", b"MZ\x90\x00", "application/pdf")}
    )
    assert exe.status_code == 400
    link = client_for(people["bhim"]).get(f"/api/v1/forum/attachments/{a['public_id']}/link/").json()["url"]
    got = client_for(people["bhim"]).get(link)
    assert got.status_code == 200 and b"".join(got.streaming_content).startswith(b"%PDF")
    assert (
        client_for(people["client"]).get(f"/api/v1/forum/attachments/{a['public_id']}/link/").status_code
        == 403
    )
    # a link made for one reader does not work for someone who may not read the forum
    assert client_for(people["client"]).get(link).status_code in (403, 404)
    for _ in range(2):
        up(people["asha"])
    r = up(people["asha"])
    assert r.status_code == 400 and r.json()["code"] == "too_many"


def test_mention_search_returns_forum_readers_only(people):
    names = [p["full_name"] for p in client_for(people["asha"]).get("/api/v1/forum/members/?q=e").json()]
    assert "Client" not in names and "Staff" not in names
    found = client_for(people["asha"]).get("/api/v1/forum/members/?q=Bhim").json()
    assert found == [{"public_id": str(people["bhim"].public_id), "full_name": "Bhim Rao", "verified": True}]
    assert client_for(people["asha"]).get("/api/v1/forum/members/?q=client").json() == []
