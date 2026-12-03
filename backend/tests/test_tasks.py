import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.notifications.models import Notification
from apps.tasks.models import Task
from apps.tasks.tasks import dispatch_task_reminders

from .conftest import client_for, make_case

TASKS = "/api/v1/tasks/"
TODAY = timezone.localdate()


def d(days: int) -> str:
    return (TODAY + dt.timedelta(days=days)).isoformat()


@pytest.fixture
def case(world):
    return make_case(world["chamber_a"], title="Patil vs. Joshi")


def create(api, **body):
    return api.post(TASKS, body, format="json")


def test_owner_assigns_case_task_junior_gets_access_and_notice(world, case):
    owner = client_for(world["owner_a"])
    junior = client_for(world["junior_a"])
    assert junior.get(f"/api/v1/cases/{case.public_id}/").status_code == 404  # not assigned yet
    r = create(
        owner,
        title="Draft written statement",
        case=str(case.public_id),
        assignee=str(world["m_junior_a"].public_id),
        deadline=d(3),
        priority="high",
    )
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["status"] == "todo" and body["assignee"]["full_name"] == "Junior A"
    assert junior.get(f"/api/v1/cases/{case.public_id}/").status_code == 200  # can now work on it
    mine = junior.get(TASKS, {"assignee": "me"}).json()
    assert [t["title"] for t in mine] == ["Draft written statement"]
    assert Notification.objects.filter(user=world["junior_a"], kind="task_assigned").count() == 1


def test_junior_can_only_create_tasks_for_self(world):
    junior = client_for(world["junior_a"])
    own = create(junior, title="Read file")
    assert own.status_code == 201 and own.json()["assignee"]["full_name"] == "Junior A"
    assert own.json()["requires_review"] is False  # a personal to-do
    owner_m = world["chamber_a"].memberships.get(user=world["owner_a"])
    other = create(junior, title="Boss task", assignee=str(owner_m.public_id))
    assert other.status_code == 403 and other.json()["code"] == "cannot_assign"


def test_board_rules_and_task_review_cycle(world, case):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    t = create(
        owner,
        title="Prepare list of dates",
        case=str(case.public_id),
        assignee=str(world["m_junior_a"].public_id),
    ).json()
    url = f"{TASKS}{t['public_id']}/"
    assert junior.post(f"{url}move/", {"status": "approved"}, format="json").json()["code"] == "review_only"
    assert junior.post(f"{url}move/", {"status": "in_progress"}, format="json").status_code == 200
    done = junior.post(f"{url}move/", {"status": "done"}, format="json")
    assert done.status_code == 400 and done.json()["code"] == "review_required"

    review = junior.post(f"{url}submit/", {"note": "Please check"}, format="json")
    assert review.status_code == 201
    rid = review.json()["public_id"]
    assert junior.get(url).json()["status"] == "submitted"
    own = junior.post(f"/api/v1/reviews/{rid}/decide/", {"decision": "approve"}, format="json")
    assert own.status_code == 403 and own.json()["code"] == "own_work"

    no_reason = owner.post(f"/api/v1/reviews/{rid}/decide/", {"decision": "request_changes"}, format="json")
    assert no_reason.json()["code"] == "reason_required"
    owner.post(
        f"/api/v1/reviews/{rid}/decide/",
        {"decision": "request_changes", "reason": "Add 2019 dates"},
        format="json",
    )
    assert junior.get(url).json()["status"] == "changes_requested"
    again = junior.post(f"{url}submit/", {"note": "Added"}, format="json")
    assert again.json()["public_id"] == rid  # same request reopened
    assert (
        owner.post(f"/api/v1/reviews/{rid}/decide/", {"decision": "approve"}, format="json").status_code
        == 200
    )
    assert junior.get(url).json()["status"] == "approved"
    assert junior.post(f"{url}move/", {"status": "done"}, format="json").json()["status"] == "done"

    history = [(h["from_status"], h["to_status"]) for h in owner.get(url).json()["history"]]
    assert history == [
        ("", "todo"),
        ("todo", "in_progress"),
        ("in_progress", "submitted"),
        ("submitted", "changes_requested"),
        ("changes_requested", "submitted"),
        ("submitted", "approved"),
        ("approved", "done"),
    ]
    assert Notification.objects.filter(user=world["junior_a"], kind="review").count() == 2


def test_comments_notify_the_other_side(world):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    t = create(owner, title="Call client", assignee=str(world["m_junior_a"].public_id)).json()
    r = junior.post(f"{TASKS}{t['public_id']}/comments/", {"body": "Client unreachable"}, format="json")
    assert r.status_code == 201
    assert Notification.objects.filter(user=world["owner_a"], kind="task_comment").count() == 1
    assert owner.get(f"{TASKS}{t['public_id']}/").json()["comments"][0]["body"] == "Client unreachable"


def test_tasks_on_cases_a_junior_cannot_see_stay_hidden(world, case):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    create(owner, title="Secret case work", case=str(case.public_id))  # assigned to owner
    create(owner, title="Office errand")
    titles = [t["title"] for t in junior.get(TASKS).json()]
    assert titles == ["Office errand"]


def test_workload_and_overdue(world):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    jm = str(world["m_junior_a"].public_id)
    create(owner, title="Late", assignee=jm, deadline=d(-2))
    create(owner, title="Soon", assignee=jm, deadline=d(2))
    done = create(owner, title="Finished", assignee=jm).json()
    owner.post(f"{TASKS}{done['public_id']}/move/", {"status": "done"}, format="json")  # manager may close
    rows = {r["member"]["full_name"]: r for r in owner.get(f"{TASKS}workload/").json()}
    assert rows["Junior A"]["open"] == 2 and rows["Junior A"]["overdue"] == 1
    assert rows["Junior A"]["completed_this_month"] == 1
    assert [r["member"]["full_name"] for r in junior.get(f"{TASKS}workload/").json()] == ["Junior A"]
    overdue = owner.get(TASKS, {"overdue": "true"}).json()
    assert [t["title"] for t in overdue] == ["Late"] and overdue[0]["is_overdue"] is True


def test_owner_reassigns_open_work(world, case):
    from apps.accounts.models import AccountType

    from .conftest import add_member, make_user

    other = add_member(world["chamber_a"], make_user("junior.c@example.test", AccountType.JUNIOR))
    owner = client_for(world["owner_a"])
    create(owner, title="Draft", case=str(case.public_id), assignee=str(world["m_junior_a"].public_id))
    body = {"from_member": str(world["m_junior_a"].public_id), "to_member": str(other.public_id)}
    assert client_for(world["junior_a"]).post(f"{TASKS}reassign/", body, format="json").status_code == 403
    r = owner.post(f"{TASKS}reassign/", body, format="json")
    assert r.json() == {"tasks": 1, "cases": 1}
    assert Task.objects.get(title="Draft").assignee == other
    assert list(case.assigned_members.all()) == [other]


def test_only_unstarted_tasks_can_be_deleted(world):
    owner = client_for(world["owner_a"])
    t = create(owner, title="Mistake").json()
    started = create(owner, title="Started").json()
    owner.post(f"{TASKS}{started['public_id']}/move/", {"status": "in_progress"}, format="json")
    assert owner.delete(f"{TASKS}{t['public_id']}/").status_code == 204
    assert owner.delete(f"{TASKS}{started['public_id']}/").json()["code"] == "task_started"
    assert client_for(world["junior_a"]).delete(f"{TASKS}{started['public_id']}/").status_code == 403


def test_deadline_reminders_fire_once_at_the_reminder_hour(world):
    owner = client_for(world["owner_a"])
    create(owner, title="File reply", assignee=str(world["m_junior_a"].public_id), deadline=d(1))
    tz = ZoneInfo("Asia/Kolkata")
    early = dt.datetime.combine(TODAY, dt.time(6), tzinfo=tz)
    later = dt.datetime.combine(TODAY, dt.time(9), tzinfo=tz)
    assert dispatch_task_reminders(now=early) == 0
    assert dispatch_task_reminders(now=later) == 1
    assert dispatch_task_reminders(now=later) == 0  # no duplicates on rerun
    note = Notification.objects.get(user=world["junior_a"], kind="task_due_tomorrow")
    assert "File reply" in note.title


def test_calendar_and_dashboard_include_tasks(world):
    owner = client_for(world["owner_a"])
    create(owner, title="Today item", deadline=d(0))
    events = owner.get("/api/v1/calendar/", {"start": d(-1), "end": d(5)}).json()
    assert [e["title"] for e in events["events"] if e["type"] == "task"] == ["Today item"]
    assert "tasks" in events["includes"]
    dash = owner.get("/api/v1/dashboard/").json()
    assert dash["tasks_today"]["due_today"] == 1
    assert dash["tasks_today"]["items"][0]["title"] == "Today item"


def test_activity_log_filters_by_member_within_own_chamber(world):
    owner, junior = client_for(world["owner_a"]), client_for(world["junior_a"])
    create(owner, title="Owner task")
    create(junior, title="Junior task")
    url = "/api/v1/chambers/current/audit/"
    rows = owner.get(url, {"member": str(world["m_junior_a"].public_id), "action": "task"}).json()["results"]
    assert [r["action"] for r in rows] == ["task.create"] and rows[0]["actor_name"] == "Junior A"
    other = owner.get(url, {"member": str(world["m_junior_b"].public_id)})
    assert other.status_code == 404  # another chamber's member is not found
