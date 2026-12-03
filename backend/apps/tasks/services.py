"""Task rules: who can see, create, change and move tasks."""

from django.db.models import Q, QuerySet
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.cases.access import visible_cases
from apps.chambers.models import Membership
from apps.chambers.permissions import has_perm
from apps.notifications.service import notify

from .models import BoardStatus, Task, TaskStatusChange

# Moves a member can make by hand. "submitted", "changes_requested" and "approved" are
# only ever set by the review workflow.
MANUAL = {BoardStatus.TODO, BoardStatus.IN_PROGRESS, BoardStatus.DONE}


def manages_tasks(membership: Membership) -> bool:
    return has_perm(membership, "tasks.assign")


def visible_tasks(membership: Membership) -> QuerySet[Task]:
    """Tasks without a case: whole chamber. Tasks on a case: whoever can see that case."""
    return (
        Task.objects.filter(chamber=membership.chamber)
        .filter(Q(case__isnull=True) | Q(case__in=visible_cases(membership)) | Q(assignee=membership))
        .select_related("case", "assignee__user", "created_by")
    )


def can_edit(membership: Membership, task: Task) -> bool:
    return manages_tasks(membership) or task.created_by_id == membership.user_id


def set_status(task: Task, to: str, actor, note: str = "") -> Task:
    if task.status == to:
        return task
    TaskStatusChange.objects.create(
        task=task, from_status=task.status, to_status=to, changed_by=actor, note=note[:300]
    )
    task.status = to
    task.completed_at = timezone.now() if to == BoardStatus.DONE else None
    task.save(update_fields=["status", "completed_at", "updated_at"])
    return task


def move(task: Task, membership: Membership, to: str, note: str = "") -> Task:
    """A hand move on the board, with the rules from WORKFLOW.md §5."""
    if to not in MANUAL:
        raise ValidationError(
            {"status": ["Use Submit for review; approval comes from the reviewer."]}, code="review_only"
        )
    is_assignee = task.assignee_id == membership.pk
    if not (is_assignee or can_edit(membership, task)):
        raise PermissionDenied("Only the assignee or the person managing this task can move it.")
    if task.status == BoardStatus.SUBMITTED and not manages_tasks(membership):
        raise ValidationError({"status": ["This task is waiting for review."]}, code="in_review")
    if (
        to == BoardStatus.DONE
        and task.requires_review
        and task.status != BoardStatus.APPROVED
        and not manages_tasks(membership)
    ):
        raise ValidationError(
            {"status": ["This task needs an approved review before it is done."]}, code="review_required"
        )
    return set_status(task, to, membership.user, note)


TEXT = {
    "assigned": {"en": "New task: {title}", "mr": "नवीन काम: {title}"},
    "comment": {"en": "Comment on task: {title}", "mr": "कामावर टिप्पणी: {title}"},
    "due_today": {"en": "Task due today: {title}", "mr": "आज मुदत: {title}"},
    "due_tomorrow": {"en": "Task due tomorrow: {title}", "mr": "उद्या मुदत: {title}"},
}


def lang(user) -> str:
    return "mr" if user.preferred_language == "mr" else "en"


def notify_task(task: Task, user, kind: str, key: str, body: str = "", email: bool = False):
    return notify(
        user=user,
        chamber=task.chamber,
        kind=f"task_{kind}",
        title=TEXT[kind][lang(user)].format(title=task.title)[:200],
        body=body[:500],
        link=f"/app/tasks/{task.public_id}",
        dedupe_key=key,
        email=email,
        data={"task": str(task.public_id)},
    )
