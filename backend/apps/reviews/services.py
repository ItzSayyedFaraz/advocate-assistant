"""Versioned records and review requests: the commit → submit → review → merge workflow."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.audit import service as audit
from apps.cases.timeline import add_event
from apps.chambers.models import Membership
from apps.notifications.service import notify
from apps.tasks.models import BoardStatus, Task
from apps.tasks.services import set_status

from . import diff
from .models import (
    ApprovalAction,
    Commit,
    ReviewDecision,
    ReviewRequest,
    VersionedRecord,
    WorkingCopy,
)
from .rules import can_review, needs_approval, reviewers


def clean_content(content) -> dict:
    try:
        return diff.normalise(content)
    except diff.ContentError as exc:
        raise ValidationError({"content": [str(exc)]}, code="invalid_content") from exc


def _commit(
    record, *, author, message, content, working_copy=None, parent=None, locked=False, approved_by=None
):
    return Commit.objects.create(
        record=record,
        working_copy=working_copy,
        parent=parent,
        author=author,
        message=message[:200],
        content=content,
        content_hash=diff.content_hash(content),
        is_locked=locked,
        approved_by=approved_by,
    )


def may_change_main(membership: Membership) -> bool:
    return not needs_approval(membership, ApprovalAction.DRAFT_FINALISE)


@transaction.atomic
def create_record(
    request, case, title: str, content: dict, task: Task | None = None, kind: str = "work_document"
):
    """New document. Members who need approval start with an empty official version and
    their text goes into their own working copy."""
    membership = request.membership
    record = VersionedRecord.objects.create(
        chamber=case.chamber, case=case, title=title, created_by=request.user, kind=kind
    )
    direct = may_change_main(membership)
    main = _commit(
        record,
        author=request.user,
        message="Created" if direct else "Created (empty)",
        content=content if direct else {"blocks": []},
        locked=True,
    )
    record.main_commit = main
    record.save(update_fields=["main_commit", "updated_at"])
    copy = None
    if not direct:
        copy = start_working_copy(record, membership, task=task)
        if content["blocks"]:
            commit_to_copy(copy, request.user, "First draft", content)
    add_event(case, "document_created", actor=request.user, title=title, record=str(record.public_id))
    audit.record("record.create", request=request, chamber=case.chamber, obj=record)
    return record, copy


def commit_main(request, record: VersionedRecord, message: str, content: dict, expected_head) -> Commit:
    """Direct change to the official version (owner, or members allowed to act directly)."""
    if not may_change_main(request.membership):
        raise PermissionDenied(
            "Your changes to the official version need approval. Work on your own copy.",
            code="approval_required",
        )
    record = VersionedRecord.objects.select_for_update().get(pk=record.pk)
    if expected_head and str(record.main_commit.public_id) != str(expected_head):
        raise ValidationError(
            {"non_field_errors": ["Someone changed the official version. Reload and try again."]},
            code="stale_version",
        )
    if diff.content_hash(content) == record.main_commit.content_hash:
        raise ValidationError({"content": ["Nothing changed."]}, code="no_changes")
    commit = _commit(
        record, author=request.user, message=message, content=content, parent=record.main_commit, locked=True
    )
    record.main_commit = commit
    record.save(update_fields=["main_commit", "updated_at"])
    audit.record("record.commit_main", request=request, chamber=record.chamber, obj=commit)
    return commit


def start_working_copy(
    record: VersionedRecord, membership: Membership, task: Task | None = None
) -> WorkingCopy:
    existing = WorkingCopy.objects.filter(
        record=record, owner=membership, status__in=[WorkingCopy.Status.OPEN, WorkingCopy.Status.SUBMITTED]
    ).first()
    if existing:
        return existing
    copy = WorkingCopy.objects.create(
        record=record,
        owner=membership,
        task=task,
        base_commit=record.main_commit,
        head_commit=record.main_commit,
    )
    if task is not None and task.status == BoardStatus.TODO:
        set_status(task, BoardStatus.IN_PROGRESS, membership.user, "Started working copy")
    return copy


def _editable(copy: WorkingCopy, user) -> None:
    if copy.owner.user_id != user.id:
        raise PermissionDenied("This is someone else's working copy.", code="not_owner")
    if copy.status != WorkingCopy.Status.OPEN:
        raise ValidationError(
            {"non_field_errors": ["This copy is submitted or closed. Withdraw it to keep working."]},
            code="copy_locked",
        )


def commit_to_copy(copy: WorkingCopy, user, message: str, content: dict) -> Commit:
    _editable(copy, user)
    if diff.content_hash(content) == copy.head_commit.content_hash:
        raise ValidationError({"content": ["Nothing changed since your last save."]}, code="no_changes")
    commit = _commit(
        copy.record, author=user, message=message, content=content, working_copy=copy, parent=copy.head_commit
    )
    copy.head_commit = commit
    copy.autosave, copy.autosaved_at = None, None
    copy.save(update_fields=["head_commit", "autosave", "autosaved_at", "updated_at"])
    return commit


def autosave_copy(copy: WorkingCopy, user, content: dict) -> WorkingCopy:
    _editable(copy, user)
    copy.autosave, copy.autosaved_at = content, timezone.now()
    copy.save(update_fields=["autosave", "autosaved_at", "updated_at"])
    return copy


@transaction.atomic
def publish_copy(request, copy: WorkingCopy, message: str) -> Commit:
    """Members allowed to change the official version directly publish their copy without review."""
    _editable(copy, request.user)
    if not may_change_main(request.membership):
        raise PermissionDenied(
            "Your changes need approval. Submit them for review.", code="approval_required"
        )
    record = VersionedRecord.objects.select_for_update().get(pk=copy.record_id)
    if record.main_commit_id != copy.base_commit_id:
        raise ValidationError(
            {"non_field_errors": ["The official version changed. Update your copy first."]}, code="conflict"
        )
    if copy.head_commit.content_hash == record.main_commit.content_hash:
        raise ValidationError(
            {"non_field_errors": ["Nothing changed since the official version."]}, code="no_changes"
        )
    head = copy.head_commit
    commit = _commit(
        record,
        author=request.user,
        message=(message or head.message),
        content=head.content,
        parent=record.main_commit,
        locked=True,
    )
    record.main_commit = commit
    record.save(update_fields=["main_commit", "updated_at"])
    copy.status = WorkingCopy.Status.MERGED
    copy.save(update_fields=["status", "updated_at"])
    audit.record("record.publish", request=request, chamber=record.chamber, obj=commit)
    return commit


def is_behind(copy: WorkingCopy) -> bool:
    return copy.record.main_commit_id != copy.base_commit_id


def update_from_main(copy: WorkingCopy, user, choices: dict | None) -> tuple[Commit | None, list]:
    """Bring the latest official version into the copy. Returns (commit, conflicts)."""
    _editable(copy, user)
    record = copy.record
    if not is_behind(copy):
        return None, []
    merged, conflicts = diff.merge3(
        copy.base_commit.content, copy.head_commit.content, record.main_commit.content
    )
    if conflicts:
        if not choices:
            return None, conflicts
        try:
            merged = diff.resolve(
                copy.base_commit.content, copy.head_commit.content, record.main_commit.content, choices
            )
        except diff.ContentError as exc:
            raise ValidationError({"choices": [str(exc)]}, code="choose_all") from exc
    commit = _commit(
        record,
        author=user,
        message="Updated from the official version",
        content=merged,
        working_copy=copy,
        parent=copy.head_commit,
    )
    copy.base_commit = record.main_commit
    copy.head_commit = commit
    copy.save(update_fields=["base_commit", "head_commit", "updated_at"])
    return commit, []


# --- review requests ----------------------------------------------------------------------
TEXT = {
    "submitted": {"en": "Review requested: {what}", "mr": "परीक्षणासाठी पाठवले: {what}"},
    "approve": {"en": "Approved: {what}", "mr": "मंजूर: {what}"},
    "request_changes": {"en": "Changes requested: {what}", "mr": "बदल सुचवले: {what}"},
    "reject": {"en": "Not approved: {what}", "mr": "नामंजूर: {what}"},
}


def describe(review: ReviewRequest) -> str:
    if review.kind == ReviewRequest.Kind.MERGE:
        return review.working_copy.record.title
    if review.kind == ReviewRequest.Kind.TASK:
        return review.task.title
    return review.summary.get("case") or review.summary.get("client") or review.action


def _notify(user, review: ReviewRequest, key: str) -> None:
    lang = "mr" if user.preferred_language == "mr" else "en"
    notify(
        user=user,
        chamber=review.chamber,
        kind="review",
        title=TEXT[key][lang].format(what=describe(review))[:200],
        body=review.note[:300],
        link=f"/app/reviews/{review.public_id}",
        dedupe_key=f"review:{review.pk}:{key}:{review.decisions.count()}:{user.pk}",
        data={"review": str(review.public_id)},
    )


def _announce(review: ReviewRequest) -> None:
    for user in reviewers(review.chamber):
        if user.pk != review.author_id:
            _notify(user, review, "submitted")


def submit_action(request, *, name, target, payload, case, summary) -> ReviewRequest:
    review = ReviewRequest.objects.create(
        chamber=request.membership.chamber,
        kind=ReviewRequest.Kind.ACTION,
        author=request.user,
        author_membership=request.membership,
        case=case,
        action=name,
        target=target,
        payload=payload,
        summary=summary,
    )
    audit.record(
        "review.submit", request=request, chamber=review.chamber, obj=review, metadata={"action": name}
    )
    _announce(review)
    return review


@transaction.atomic
def submit_copy(request, copy: WorkingCopy, note: str) -> ReviewRequest:
    _editable(copy, request.user)
    if copy.head_commit_id == copy.base_commit_id:
        raise ValidationError({"non_field_errors": ["Save at least one change first."]}, code="no_changes")
    review = ReviewRequest.objects.filter(
        working_copy=copy, status=ReviewRequest.Status.CHANGES_REQUESTED
    ).first()
    if review is not None:  # resubmission after "request changes"
        review.status, review.note = ReviewRequest.Status.OPEN, note or review.note
        review.save(update_fields=["status", "note", "updated_at"])
    else:
        review = ReviewRequest.objects.create(
            chamber=copy.record.chamber,
            kind=ReviewRequest.Kind.MERGE,
            author=request.user,
            author_membership=request.membership,
            case=copy.record.case,
            task=copy.task,
            working_copy=copy,
            note=note,
        )
    copy.status = WorkingCopy.Status.SUBMITTED
    copy.save(update_fields=["status", "updated_at"])
    if copy.task_id:
        set_status(copy.task, BoardStatus.SUBMITTED, request.user, note[:300])
    audit.record(
        "review.submit", request=request, chamber=review.chamber, obj=review, metadata={"kind": "merge"}
    )
    _announce(review)
    return review


@transaction.atomic
def submit_task(request, task: Task, note: str) -> ReviewRequest:
    if task.assignee_id != request.membership.pk:
        raise PermissionDenied("Only the assignee can submit this task.", code="not_assignee")
    if task.status not in (BoardStatus.IN_PROGRESS, BoardStatus.CHANGES_REQUESTED, BoardStatus.TODO):
        raise ValidationError({"status": ["This task cannot be submitted now."]}, code="bad_status")
    review = ReviewRequest.objects.filter(
        task=task, kind=ReviewRequest.Kind.TASK, status=ReviewRequest.Status.CHANGES_REQUESTED
    ).first()
    if review is not None:
        review.status, review.note = ReviewRequest.Status.OPEN, note or review.note
        review.save(update_fields=["status", "note", "updated_at"])
    else:
        review = ReviewRequest.objects.create(
            chamber=task.chamber,
            kind=ReviewRequest.Kind.TASK,
            author=request.user,
            author_membership=request.membership,
            case=task.case,
            task=task,
            note=note,
        )
    set_status(task, BoardStatus.SUBMITTED, request.user, note[:300])
    audit.record(
        "review.submit", request=request, chamber=task.chamber, obj=review, metadata={"kind": "task"}
    )
    _announce(review)
    return review


def may_decide(membership: Membership, review: ReviewRequest) -> bool:
    if review.author_id == membership.user_id:
        return False
    if review.kind == ReviewRequest.Kind.TASK and review.task.created_by_id == membership.user_id:
        return True
    return can_review(membership)


@transaction.atomic
def decide(request, review: ReviewRequest, decision: str, reason: str) -> ReviewRequest:
    from .actions import HANDLERS, apply_approved

    membership = request.membership
    review = ReviewRequest.objects.select_for_update().get(pk=review.pk)
    if review.author_id == request.user.id:
        raise PermissionDenied("You cannot review your own work.", code="own_work")
    if not may_decide(membership, review):
        raise PermissionDenied(
            "Only the senior advocate or an allowed reviewer can decide.", code="not_reviewer"
        )
    if review.status != ReviewRequest.Status.OPEN:
        raise ValidationError(
            {"non_field_errors": ["This request is not waiting for review."]}, code="not_open"
        )
    if decision == ReviewDecision.Decision.REJECT and review.kind == ReviewRequest.Kind.TASK:
        raise ValidationError({"decision": ["Use Request changes for a task."]}, code="bad_decision")
    if decision == ReviewDecision.Decision.REQUEST_CHANGES and review.kind == ReviewRequest.Kind.ACTION:
        raise ValidationError(
            {"decision": ["Approve or reject this request; the member can then do it again."]},
            code="bad_decision",
        )
    if decision != ReviewDecision.Decision.APPROVE and not reason.strip():
        raise ValidationError({"reason": ["Say what needs to change."]}, code="reason_required")

    if decision == ReviewDecision.Decision.APPROVE:
        if review.kind == ReviewRequest.Kind.ACTION:
            permission = HANDLERS[review.action].permission
            if permission:
                from apps.cases.access import require

                require(membership, permission)
            review.result = apply_approved(review, request)
        elif review.kind == ReviewRequest.Kind.MERGE:
            review.merged_commit = _merge(review, request.user)
        if review.task_id:
            set_status(review.task, BoardStatus.APPROVED, request.user, reason[:300])
        review.status = ReviewRequest.Status.APPROVED
    else:
        review.status = (
            ReviewRequest.Status.CHANGES_REQUESTED
            if decision == ReviewDecision.Decision.REQUEST_CHANGES
            else ReviewRequest.Status.REJECTED
        )
        if review.working_copy_id:
            copy = review.working_copy
            copy.status = (
                WorkingCopy.Status.OPEN
                if decision == ReviewDecision.Decision.REQUEST_CHANGES
                else WorkingCopy.Status.CLOSED
            )
            copy.save(update_fields=["status", "updated_at"])
        if review.task_id:
            set_status(review.task, BoardStatus.CHANGES_REQUESTED, request.user, reason[:300])
    review.decided_by = request.user
    review.decided_at = timezone.now()
    review.save()
    ReviewDecision.objects.create(
        review=review,
        review_author=review.author,
        decided_by=request.user,
        decision=decision,
        reason=reason[:500],
    )
    if review.case_id:
        add_event(
            review.case,
            f"review_{decision}",
            actor=request.user,
            what=describe(review),
            author=review.author.full_name,
        )
    audit.record(
        f"review.{decision}",
        request=request,
        chamber=review.chamber,
        obj=review,
        metadata={"kind": review.kind, "action": review.action},
    )
    _notify(review.author, review, decision)
    return review


def _merge(review: ReviewRequest, approver) -> Commit:
    copy = review.working_copy
    record = VersionedRecord.objects.select_for_update().get(pk=copy.record_id)
    if record.main_commit_id != copy.base_commit_id:
        raise ValidationError(
            {
                "non_field_errors": [
                    "The official version changed after this copy was made. "
                    "The author must update their copy first."
                ]
            },
            code="conflict",
        )
    head = copy.head_commit
    commit = _commit(
        record,
        author=review.author,
        message=head.message if not review.note else f"{head.message} — {review.note}"[:200],
        content=head.content,
        parent=record.main_commit,
        locked=True,
        approved_by=approver,
    )
    record.main_commit = commit
    record.save(update_fields=["main_commit", "updated_at"])
    copy.status = WorkingCopy.Status.MERGED
    copy.save(update_fields=["status", "updated_at"])
    return commit


@transaction.atomic
def withdraw(request, review: ReviewRequest) -> ReviewRequest:
    if review.author_id != request.user.id:
        raise PermissionDenied("Only the author can withdraw.", code="not_author")
    if review.status not in (ReviewRequest.Status.OPEN, ReviewRequest.Status.CHANGES_REQUESTED):
        raise ValidationError({"non_field_errors": ["This request is already decided."]}, code="not_open")
    review.status = ReviewRequest.Status.WITHDRAWN
    review.save(update_fields=["status", "updated_at"])
    if review.working_copy_id:
        copy = review.working_copy
        copy.status = WorkingCopy.Status.OPEN
        copy.save(update_fields=["status", "updated_at"])
    if review.task_id and review.task.status == BoardStatus.SUBMITTED:
        set_status(review.task, BoardStatus.IN_PROGRESS, request.user, "Submission withdrawn")
    audit.record("review.withdraw", request=request, chamber=review.chamber, obj=review)
    return review
