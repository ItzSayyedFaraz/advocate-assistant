"""GitHub-style workflow: documents, working copies, review & merge, approval rules."""

import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction

from apps.chambers.permissions import normalise
from apps.clients.models import Payment
from apps.hearings.models import Hearing
from apps.reviews.models import Commit, ReviewRequest

from .conftest import client_for, make_case, make_client


def doc(*pairs):
    return {"blocks": [{"id": i, "text": t} for i, t in pairs]}


@pytest.fixture
def case(world):
    c = make_case(world["chamber_a"], title="Patil vs. Joshi", client=make_client(world["chamber_a"]))
    c.assigned_members.add(world["m_junior_a"])
    c.fee_agreed = 25000
    c.save()
    return c


def grant(membership, **flags):
    membership.permissions = normalise(membership.role, {**membership.permissions, **flags})
    membership.save()


def new_record(api, case, content, title="Written statement"):
    return api.post(
        f"/api/v1/cases/{case.public_id}/records/", {"title": title, "content": content}, format="json"
    )


def test_owner_changes_official_version_directly(world, case):
    owner = client_for(world["owner_a"])
    r = new_record(owner, case, doc(("p1", "Facts")))
    assert r.status_code == 201 and r.json()["my_copy"] is None
    rid, head = r.json()["public_id"], r.json()["main"]["public_id"]
    c = owner.post(
        f"/api/v1/records/{rid}/commits/",
        {"message": "Added prayer", "content": doc(("p1", "Facts"), ("p2", "Prayer")), "expected_head": head},
        format="json",
    )
    assert c.status_code == 201 and c.json()["is_locked"] is True
    stale = owner.post(
        f"/api/v1/records/{rid}/commits/",
        {"message": "x", "content": doc(("p1", "Other")), "expected_head": head},
        format="json",
    )
    assert stale.json()["code"] == "stale_version"
    history = owner.get(f"/api/v1/records/{rid}/").json()["history"]
    assert [h["message"] for h in history] == ["Added prayer", "Created"]
    diff_rows = owner.get(f"/api/v1/commits/{c.json()['public_id']}/").json()["diff"]
    assert [r["status"] for r in diff_rows] == ["same", "added"]


def test_saved_versions_are_immutable(world, case):
    new_record(client_for(world["owner_a"]), case, doc(("p1", "Facts")))
    commit = Commit.objects.get()
    commit.message = "tampered"
    with pytest.raises(DjangoValidationError):
        commit.save()
    with pytest.raises(DjangoValidationError):
        commit.delete()


def test_junior_commits_submits_and_senior_merges(world, case):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    rid = new_record(owner, case, doc(("p1", "श्री. रमेश पाटील यांचे म्हणणे"))).json()["public_id"]
    assert (
        junior.post(
            f"/api/v1/records/{rid}/commits/", {"message": "x", "content": doc(("p1", "y"))}, format="json"
        ).json()["code"]
        == "approval_required"
    )

    copy = junior.post(f"/api/v1/records/{rid}/copies/", {}, format="json").json()
    cid = copy["public_id"]
    edited = doc(("p1", "श्री. रमेश पाटील यांचे सविस्तर म्हणणे"), ("p2", "मुदतीबाबत परिच्छेद"))
    c1 = junior.post(
        f"/api/v1/copies/{cid}/commits/",
        {"message": "Added para on limitation", "content": edited},
        format="json",
    )
    assert c1.status_code == 201
    assert (
        junior.post(
            f"/api/v1/copies/{cid}/commits/", {"message": "same", "content": edited}, format="json"
        ).json()["code"]
        == "no_changes"
    )
    review = junior.post(f"/api/v1/copies/{cid}/submit/", {"note": "Ready"}, format="json")
    assert review.status_code == 201
    rvid = review.json()["public_id"]
    assert (
        junior.post(
            f"/api/v1/copies/{cid}/commits/", {"message": "more", "content": doc(("p1", "z"))}, format="json"
        ).json()["code"]
        == "copy_locked"
    )

    detail = owner.get(f"/api/v1/reviews/{rvid}/").json()
    assert detail["can_decide"] is True and detail["is_behind"] is False
    assert [(r["block_id"], r["status"]) for r in detail["rows"]] == [("p1", "changed"), ("p2", "added")]
    assert junior.get(f"/api/v1/reviews/{rvid}/").json()["can_decide"] is False

    comment = owner.post(
        f"/api/v1/reviews/{rvid}/comments/", {"block_id": "p2", "body": "Cite the Act"}, format="json"
    )
    assert comment.status_code == 201
    bad = owner.post(f"/api/v1/reviews/{rvid}/comments/", {"block_id": "nope", "body": "x"}, format="json")
    assert bad.status_code == 400

    merged = owner.post(f"/api/v1/reviews/{rvid}/decide/", {"decision": "approve"}, format="json")
    assert merged.status_code == 200
    record = owner.get(f"/api/v1/records/{rid}/").json()
    assert record["main"]["content"] == edited
    assert record["main"]["approved_by_name"] == "Senior A" and record["main"]["author_name"] == "Junior A"
    assert record["main"]["is_locked"] is True
    assert junior.get(f"/api/v1/copies/{cid}/").json()["status"] == "merged"


def test_junior_never_approves_own_work_even_as_reviewer(world, case):
    grant(world["m_junior_a"], **{"reviews.approve": True})
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    rid = new_record(owner, case, doc(("p1", "a"))).json()["public_id"]
    cid = junior.post(f"/api/v1/records/{rid}/copies/", {}, format="json").json()["public_id"]
    junior.post(
        f"/api/v1/copies/{cid}/commits/", {"message": "m", "content": doc(("p1", "b"))}, format="json"
    )
    rvid = junior.post(f"/api/v1/copies/{cid}/submit/", {}, format="json").json()["public_id"]
    r = junior.post(f"/api/v1/reviews/{rvid}/decide/", {"decision": "approve"}, format="json")
    assert r.status_code == 403 and r.json()["code"] == "own_work"
    # and the database refuses it too
    review = ReviewRequest.objects.get(public_id=rvid)
    review.decided_by = review.author
    with pytest.raises(IntegrityError), transaction.atomic():
        review.save()


def test_conflict_warning_and_update_copy(world, case):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    rec = new_record(owner, case, doc(("p1", "Facts"), ("p2", "Prayer"))).json()
    rid = rec["public_id"]
    cid = junior.post(f"/api/v1/records/{rid}/copies/", {}, format="json").json()["public_id"]
    junior.post(
        f"/api/v1/copies/{cid}/commits/",
        {"message": "mine", "content": doc(("p1", "Facts (junior)"), ("p2", "Prayer"))},
        format="json",
    )
    owner.post(
        f"/api/v1/records/{rid}/commits/",
        {"message": "senior", "content": doc(("p1", "Facts (senior)"), ("p2", "Prayer amended"))},
        format="json",
    )
    rvid = junior.post(f"/api/v1/copies/{cid}/submit/", {}, format="json").json()["public_id"]
    assert owner.get(f"/api/v1/reviews/{rvid}/").json()["is_behind"] is True
    blocked = owner.post(f"/api/v1/reviews/{rvid}/decide/", {"decision": "approve"}, format="json")
    assert blocked.status_code == 400 and blocked.json()["code"] == "conflict"

    owner.post(
        f"/api/v1/reviews/{rvid}/decide/",
        {"decision": "request_changes", "reason": "Update your copy"},
        format="json",
    )
    conflict = junior.post(f"/api/v1/copies/{cid}/update/", {}, format="json")
    assert conflict.status_code == 409
    assert [c["block_id"] for c in conflict.json()["conflicts"]] == ["p1"]
    ok = junior.post(f"/api/v1/copies/{cid}/update/", {"choices": {"p1": "mine"}}, format="json")
    assert ok.status_code == 200 and ok.json()["copy"]["is_behind"] is False
    assert ok.json()["copy"]["head"]["content"] == doc(("p1", "Facts (junior)"), ("p2", "Prayer amended"))
    again = junior.post(f"/api/v1/copies/{cid}/submit/", {}, format="json").json()
    assert again["public_id"] == rvid
    assert (
        owner.post(f"/api/v1/reviews/{rvid}/decide/", {"decision": "approve"}, format="json").status_code
        == 200
    )


def test_junior_new_document_starts_as_working_copy(world, case):
    junior = client_for(world["junior_a"])
    r = new_record(junior, case, doc(("p1", "Draft by junior")))
    assert r.status_code == 201
    assert r.json()["main"]["content"] == {"blocks": []} and r.json()["my_copy"]
    copy = junior.get(f"/api/v1/copies/{r.json()['my_copy']}/").json()
    assert copy["head"]["content"] == doc(("p1", "Draft by junior"))


# --- approval rules on actions --------------------------------------------------------------
def pay(api, client, amount="5000"):
    return api.post(
        f"/api/v1/clients/{client.public_id}/payments/",
        {"date": "2026-12-01", "amount": amount, "mode": "upi"},
        format="json",
    )


def test_junior_payment_waits_for_approval_then_is_recorded_as_theirs(world, case):
    grant(world["m_junior_a"], **{"fees.record": True})
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    client = case.clients.get()
    r = pay(junior, client)
    assert r.status_code == 202 and r.json()["approval_required"] is True
    assert Payment.objects.count() == 0  # nothing recorded yet
    rvid = r.json()["review"]["public_id"]
    assert owner.get("/api/v1/dashboard/").json()["pending_reviews"]["count"] == 1
    ok = owner.post(f"/api/v1/reviews/{rvid}/decide/", {"decision": "approve"}, format="json")
    assert ok.status_code == 200, ok.json()
    payment = Payment.objects.get()
    assert payment.recorded_by == world["junior_a"] and payment.receipt_number == 1
    assert ok.json()["result"]["receipt_number"] == 1


def test_approval_revalidates_the_members_current_permissions(world, case):
    grant(world["m_junior_a"], **{"fees.record": True})
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    rvid = pay(junior, case.clients.get()).json()["review"]["public_id"]
    grant(world["m_junior_a"], **{"fees.record": False})
    r = owner.post(f"/api/v1/reviews/{rvid}/decide/", {"decision": "approve"}, format="json")
    assert r.status_code == 403
    assert Payment.objects.count() == 0
    assert ReviewRequest.objects.get(public_id=rvid).status == "open"


def test_rejected_action_is_never_applied_and_request_changes_not_allowed(world, case):
    grant(world["m_junior_a"], **{"fees.record": True})
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    rvid = pay(junior, case.clients.get()).json()["review"]["public_id"]
    rc = owner.post(
        f"/api/v1/reviews/{rvid}/decide/", {"decision": "request_changes", "reason": "x"}, format="json"
    )
    assert rc.json()["code"] == "bad_decision"
    owner.post(
        f"/api/v1/reviews/{rvid}/decide/", {"decision": "reject", "reason": "Wrong amount"}, format="json"
    )
    assert Payment.objects.count() == 0
    assert junior.get(f"/api/v1/reviews/{rvid}/").json()["status"] == "rejected"


def test_rules_can_be_turned_off_or_member_exempted_by_owner_only(world, case):
    grant(world["m_junior_a"], **{"fees.record": True})
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    rules = {r["action"]: r for r in owner.get("/api/v1/chamber/approval-rules/").json()}
    assert (
        rules["fee.record"]["requires_approval"] is True
        and rules["note.create"]["requires_approval"] is False
    )
    body = [
        {"action": "fee.record", "requires_approval": True, "exempt": [str(world["m_junior_a"].public_id)]}
    ]
    assert junior.put("/api/v1/chamber/approval-rules/", body, format="json").status_code == 403
    assert owner.put("/api/v1/chamber/approval-rules/", body, format="json").status_code == 200
    assert pay(junior, case.clients.get()).status_code == 201  # exempt: acts directly
    owner.put(
        "/api/v1/chamber/approval-rules/",
        [{"action": "fee.record", "requires_approval": True, "exempt": []}],
        format="json",
    )
    assert pay(junior, case.clients.get()).status_code == 202
    other = [
        {"action": "fee.record", "requires_approval": True, "exempt": [str(world["m_junior_b"].public_id)]}
    ]
    assert owner.put("/api/v1/chamber/approval-rules/", other, format="json").status_code == 400


def test_hearing_outcome_needs_approval_but_scheduling_does_not(world, case):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    url = f"/api/v1/cases/{case.public_id}/hearings/"
    plain = junior.post(url, {"hearing_date": "2026-12-20", "purpose": "Evidence"}, format="json")
    assert plain.status_code == 201
    outcome = junior.post(
        url,
        {"hearing_date": "2026-11-20", "what_happened": "Adjourned", "next_date": "2026-12-28"},
        format="json",
    )
    assert outcome.status_code == 202
    assert not Hearing.objects.filter(hearing_date="2026-11-20").exists()
    rvid = outcome.json()["review"]["public_id"]
    assert (
        owner.post(f"/api/v1/reviews/{rvid}/decide/", {"decision": "approve"}, format="json").status_code
        == 200
    )
    h = Hearing.objects.get(hearing_date="2026-11-20")
    assert h.what_happened == "Adjourned" and h.created_by == world["junior_a"]
    assert Hearing.objects.filter(hearing_date="2026-12-28").exists()  # next date auto-scheduled


def test_client_message_approval_returns_the_link(world, case):
    grant(world["m_junior_a"], **{"messages.send_client": True})
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    hearing = owner.post(
        f"/api/v1/cases/{case.public_id}/hearings/", {"hearing_date": "2026-12-20"}, format="json"
    ).json()
    client = case.clients.get()
    r = junior.post(
        f"/api/v1/hearings/{hearing['public_id']}/client-message/",
        {"client": str(client.public_id), "channel": "whatsapp_link"},
        format="json",
    )
    assert r.status_code == 202
    assert "20-12-2026" in r.json()["review"]["summary"]["text"]  # senior sees the exact text
    rvid = r.json()["review"]["public_id"]
    owner.post(f"/api/v1/reviews/{rvid}/decide/", {"decision": "approve"}, format="json")
    result = junior.get(f"/api/v1/reviews/{rvid}/").json()["result"]
    assert result["link"].startswith("https://wa.me/919876543210")


def test_notes_are_direct_by_default(world, case):
    r = client_for(world["junior_a"]).post(
        f"/api/v1/cases/{case.public_id}/notes/", {"body": "Called court clerk"}, format="json"
    )
    assert r.status_code == 201


def test_member_sees_only_own_reviews_others_see_none(world, case):
    grant(world["m_junior_a"], **{"fees.record": True})
    junior = client_for(world["junior_a"])
    pay(junior, case.clients.get())
    assert len(junior.get("/api/v1/reviews/").json()) == 1
    assert client_for(world["owner_b"]).get("/api/v1/reviews/").json() == []


def test_withdraw_reopens_copy(world, case):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    rid = new_record(owner, case, doc(("p1", "a"))).json()["public_id"]
    cid = junior.post(f"/api/v1/records/{rid}/copies/", {}, format="json").json()["public_id"]
    junior.post(
        f"/api/v1/copies/{cid}/commits/", {"message": "m", "content": doc(("p1", "b"))}, format="json"
    )
    rvid = junior.post(f"/api/v1/copies/{cid}/submit/", {}, format="json").json()["public_id"]
    assert owner.post(f"/api/v1/reviews/{rvid}/withdraw/", {}, format="json").status_code == 403
    assert junior.post(f"/api/v1/reviews/{rvid}/withdraw/", {}, format="json").json()["status"] == "withdrawn"
    assert junior.get(f"/api/v1/copies/{cid}/").json()["status"] == "open"


@pytest.mark.parametrize(
    "method,url",
    [
        ("get", "/api/v1/tasks/{task}/"),
        ("patch", "/api/v1/tasks/{task}/"),
        ("post", "/api/v1/tasks/{task}/move/"),
        ("post", "/api/v1/tasks/{task}/submit/"),
        ("post", "/api/v1/tasks/{task}/comments/"),
        ("get", "/api/v1/cases/{case}/records/"),
        ("post", "/api/v1/cases/{case}/records/"),
        ("get", "/api/v1/records/{record}/"),
        ("post", "/api/v1/records/{record}/commits/"),
        ("post", "/api/v1/records/{record}/copies/"),
        ("get", "/api/v1/commits/{commit}/"),
        ("get", "/api/v1/copies/{copy}/"),
        ("post", "/api/v1/copies/{copy}/commits/"),
        ("post", "/api/v1/copies/{copy}/update/"),
        ("post", "/api/v1/copies/{copy}/submit/"),
        ("get", "/api/v1/copies/{copy}/diff/"),
        ("get", "/api/v1/reviews/{review}/"),
        ("post", "/api/v1/reviews/{review}/decide/"),
        ("post", "/api/v1/reviews/{review}/withdraw/"),
        ("post", "/api/v1/reviews/{review}/comments/"),
    ],
)
def test_other_chamber_cannot_reach_phase3_data(world, case, method, url):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    task = owner.post(
        "/api/v1/tasks/", {"title": "t", "assignee": str(world["m_junior_a"].public_id)}, format="json"
    ).json()
    rid = new_record(owner, case, doc(("p1", "a"))).json()["public_id"]
    copy = junior.post(f"/api/v1/records/{rid}/copies/", {}, format="json").json()
    junior.post(
        f"/api/v1/copies/{copy['public_id']}/commits/",
        {"message": "m", "content": doc(("p1", "b"))},
        format="json",
    )
    review = junior.post(f"/api/v1/copies/{copy['public_id']}/submit/", {}, format="json").json()
    ids = {
        "task": task["public_id"],
        "case": case.public_id,
        "record": rid,
        "commit": Commit.objects.first().public_id,
        "copy": copy["public_id"],
        "review": review["public_id"],
    }
    body = {
        "title": "x",
        "status": "done",
        "body": "x",
        "message": "x",
        "content": doc(("p1", "x")),
        "decision": "approve",
        "note": "x",
    }
    for who in ("owner_b", "junior_b"):
        r = getattr(client_for(world[who]), method)(url.format(**ids), body, format="json")
        assert r.status_code == 404, (who, url, r.status_code)


def test_merging_a_copy_made_for_a_task_moves_the_task(world, case):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    task = owner.post(
        "/api/v1/tasks/",
        {"title": "Draft", "case": str(case.public_id), "assignee": str(world["m_junior_a"].public_id)},
        format="json",
    ).json()
    rid = new_record(owner, case, doc(("p1", "a"))).json()["public_id"]
    copy = junior.post(f"/api/v1/records/{rid}/copies/", {"task": task["public_id"]}, format="json").json()
    assert copy["task"] == task["public_id"]
    assert junior.get(f"/api/v1/tasks/{task['public_id']}/").json()["status"] == "in_progress"
    cid = copy["public_id"]
    junior.post(
        f"/api/v1/copies/{cid}/commits/", {"message": "m", "content": doc(("p1", "b"))}, format="json"
    )
    rvid = junior.post(f"/api/v1/copies/{cid}/submit/", {"note": "done"}, format="json").json()["public_id"]
    assert junior.get(f"/api/v1/tasks/{task['public_id']}/").json()["status"] == "submitted"
    owner.post(f"/api/v1/reviews/{rvid}/comments/", {"block_id": "p1", "body": "ok"}, format="json")
    r = owner.post(f"/api/v1/reviews/{rvid}/decide/", {"decision": "approve"}, format="json")
    assert r.status_code == 200, r.content
    assert junior.get(f"/api/v1/tasks/{task['public_id']}/").json()["status"] == "approved"
