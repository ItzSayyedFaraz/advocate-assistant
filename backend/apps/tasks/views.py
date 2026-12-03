"""Tasks, activity board, "My tasks", workload, reassignment."""

import datetime as dt

from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.cases.access import get_visible_case
from apps.chambers.models import Membership
from apps.chambers.permissions import IsActiveChamberMember, IsChamberOwner

from . import services
from .models import OPEN_STATUSES, PRIORITY_RANK, BoardStatus, Task, TaskStatusChange
from .serializers import (
    MoveSerializer,
    ReassignSerializer,
    SubmitSerializer,
    TaskCommentSerializer,
    TaskSerializer,
    TaskStatusChangeSerializer,
)

MEMBER = [IsAuthenticated, IsActiveChamberMember]
MAX_LIST = 500


def _ctx() -> dict:
    return {"today": timezone.localdate()}


def get_task(membership, public_id) -> Task:
    return get_object_or_404(services.visible_tasks(membership), public_id=public_id)


def _member(membership, public_id) -> Membership:
    return get_object_or_404(
        Membership.objects.select_related("user"),
        public_id=public_id,
        chamber=membership.chamber,
        status=Membership.Status.ACTIVE,
    )


def _apply_links(membership, task: Task, data: dict, actor) -> None:
    """Resolve case/assignee ids (same chamber only) and enforce who may assign."""
    if "case" in data:
        case_id = data.pop("case")
        task.case = get_visible_case(membership, case_id) if case_id else None
    if "assignee" in data:
        assignee_id = data.pop("assignee")
        assignee = _member(membership, assignee_id) if assignee_id else None
        if assignee is not None and assignee.pk != membership.pk and not services.manages_tasks(membership):
            raise PermissionDenied("You can only create tasks for yourself.", code="cannot_assign")
        task.assignee = assignee
    # Assigning a case task gives the assignee access to that case (they cannot work blind).
    if task.case_id and task.assignee_id and not task.assignee.is_owner:
        task.case.assigned_members.add(task.assignee)


class TaskListCreateView(APIView):
    permission_classes = MEMBER

    @extend_schema(
        parameters=[
            OpenApiParameter("assignee", str, description="'me' or a member id"),
            OpenApiParameter("status", str),
            OpenApiParameter("case", str),
            OpenApiParameter("q", str),
            OpenApiParameter("open", bool),
            OpenApiParameter("overdue", bool),
        ],
        responses=TaskSerializer(many=True),
    )
    def get(self, request):
        membership = request.membership
        qs = services.visible_tasks(membership)
        p = request.query_params
        if p.get("assignee") == "me":
            qs = qs.filter(assignee=membership)
        elif p.get("assignee"):
            qs = qs.filter(assignee__public_id=p["assignee"])
        if p.get("status"):
            qs = qs.filter(status__in=p["status"].split(","))
        if p.get("case"):
            qs = qs.filter(case__public_id=p["case"])
        if p.get("q", "").strip():
            qs = qs.filter(Q(title__icontains=p["q"].strip()) | Q(description__icontains=p["q"].strip()))
        today = timezone.localdate()
        if p.get("open") == "true":
            # board: open tasks + those done in the last 30 days
            qs = qs.filter(
                Q(status__in=OPEN_STATUSES) | Q(completed_at__date__gte=today - dt.timedelta(days=30))
            )
        if p.get("overdue") == "true":
            qs = qs.filter(status__in=OPEN_STATUSES, deadline__lt=today)
        tasks = sorted(
            qs[:MAX_LIST],
            key=lambda t: (t.deadline or dt.date.max, PRIORITY_RANK.get(t.priority, 9), t.created_at),
        )
        return Response(TaskSerializer(tasks, many=True, context=_ctx()).data)

    @extend_schema(request=TaskSerializer, responses={201: TaskSerializer})
    @transaction.atomic
    def post(self, request):
        membership = request.membership
        serializer = TaskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        data.setdefault("assignee", membership.public_id)
        task = Task(chamber=membership.chamber, created_by=request.user)
        _apply_links(membership, task, data, request.user)
        for key, value in data.items():
            setattr(task, key, value)
        if task.assignee_id == membership.pk and not services.manages_tasks(membership):
            task.requires_review = data.get("requires_review", False)  # own to-do
        task.save()
        TaskStatusChange.objects.create(
            task=task, from_status="", to_status=task.status, changed_by=request.user
        )
        audit.record("task.create", request=request, chamber=task.chamber, obj=task)
        if task.assignee and task.assignee.user_id != request.user.id:
            services.notify_task(
                task,
                task.assignee.user,
                "assigned",
                f"task:{task.pk}:assigned:{task.assignee_id}",
                body=f"{request.user.full_name}",
            )
        return Response(TaskSerializer(task, context=_ctx()).data, status=status.HTTP_201_CREATED)


class TaskDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=TaskSerializer)
    def get(self, request, public_id):
        task = get_task(request.membership, public_id)
        data = TaskSerializer(task, context=_ctx()).data
        data["history"] = TaskStatusChangeSerializer(
            task.status_changes.select_related("changed_by"), many=True
        ).data
        data["comments"] = TaskCommentSerializer(task.comments.select_related("author"), many=True).data
        data["can_edit"] = services.can_edit(request.membership, task)
        data["is_assignee"] = task.assignee_id == request.membership.pk
        open_review = task.review_requests.filter(status="open").first()
        data["open_review"] = str(open_review.public_id) if open_review else None
        data["documents"] = [
            {
                "copy": str(c.public_id),
                "record": str(c.record.public_id),
                "title": c.record.title,
                "status": c.status,
                "owner_name": c.owner.user.full_name,
            }
            for c in task.working_copies.select_related("record", "owner__user")
        ]
        return Response(data)

    @extend_schema(request=TaskSerializer, responses=TaskSerializer)
    @transaction.atomic
    def patch(self, request, public_id):
        membership = request.membership
        task = get_task(membership, public_id)
        if not services.can_edit(membership, task):
            raise PermissionDenied("Only the person managing this task can change it.", code="cannot_edit")
        serializer = TaskSerializer(task, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        old_assignee = task.assignee_id
        _apply_links(membership, task, data, request.user)
        for key, value in data.items():
            setattr(task, key, value)
        task.save()
        audit.record(
            "task.update",
            request=request,
            chamber=task.chamber,
            obj=task,
            metadata={"fields": sorted(request.data)},
        )
        if task.assignee_id and task.assignee_id != old_assignee and task.assignee.user_id != request.user.id:
            services.notify_task(
                task,
                task.assignee.user,
                "assigned",
                f"task:{task.pk}:assigned:{task.assignee_id}",
                body=request.user.full_name,
            )
        return Response(TaskSerializer(task, context=_ctx()).data)

    @extend_schema(responses={204: None})
    @transaction.atomic
    def delete(self, request, public_id):
        membership = request.membership
        task = get_task(membership, public_id)
        if not services.can_edit(membership, task):
            raise PermissionDenied("Only the person managing this task can delete it.", code="cannot_edit")
        if task.status != BoardStatus.TODO or task.review_requests.exists() or task.working_copies.exists():
            raise ValidationError(
                {"non_field_errors": ["Only a task that has not been started can be deleted."]},
                code="task_started",
            )
        audit.record(
            "task.delete",
            request=request,
            chamber=task.chamber,
            obj=task,
            metadata={"title_len": len(task.title)},
        )
        task.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TaskMoveView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=MoveSerializer, responses=TaskSerializer)
    @transaction.atomic
    def post(self, request, public_id):
        task = get_task(request.membership, public_id)
        serializer = MoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.move(
            task, request.membership, serializer.validated_data["status"], serializer.validated_data["note"]
        )
        audit.record(
            "task.move", request=request, chamber=task.chamber, obj=task, metadata={"to": task.status}
        )
        return Response(TaskSerializer(task, context=_ctx()).data)


class TaskSubmitView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=SubmitSerializer, responses={201: None})
    def post(self, request, public_id):
        from apps.reviews.serializers import ReviewListSerializer
        from apps.reviews.services import submit_task

        task = get_task(request.membership, public_id)
        serializer = SubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = submit_task(request, task, serializer.validated_data["note"])
        return Response(ReviewListSerializer(review).data, status=status.HTTP_201_CREATED)


class TaskCommentsView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=TaskCommentSerializer, responses={201: TaskCommentSerializer})
    @transaction.atomic
    def post(self, request, public_id):
        task = get_task(request.membership, public_id)
        serializer = TaskCommentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = serializer.save(task=task, author=request.user)
        audit.record("task.comment", request=request, chamber=task.chamber, obj=task)
        targets = {task.created_by}
        if task.assignee:
            targets.add(task.assignee.user)
        for user in targets:
            if user.pk != request.user.pk:
                services.notify_task(
                    task,
                    user,
                    "comment",
                    f"task:{task.pk}:comment:{comment.pk}:{user.pk}",
                    body=f"{request.user.full_name}: {comment.body[:200]}",
                )
        return Response(TaskCommentSerializer(comment).data, status=status.HTTP_201_CREATED)


class WorkloadView(APIView):
    """Per member: open, overdue, completed this month. Managers see everyone; others see themselves."""

    permission_classes = MEMBER

    @extend_schema(responses={200: None})
    def get(self, request):
        membership = request.membership
        today = timezone.localdate()
        month_start = today.replace(day=1)
        members = Membership.objects.filter(chamber=membership.chamber, status=Membership.Status.ACTIVE)
        if not services.manages_tasks(membership):
            members = members.filter(pk=membership.pk)
        members = (
            members.select_related("user")
            .annotate(
                open=Count("tasks", filter=Q(tasks__status__in=OPEN_STATUSES)),
                overdue=Count("tasks", filter=Q(tasks__status__in=OPEN_STATUSES, tasks__deadline__lt=today)),
                in_review=Count("tasks", filter=Q(tasks__status=BoardStatus.SUBMITTED)),
                completed_this_month=Count(
                    "tasks",
                    filter=Q(tasks__status=BoardStatus.DONE, tasks__completed_at__date__gte=month_start),
                ),
            )
            .order_by("user__full_name")
        )
        return Response(
            [
                {
                    "member": {"public_id": str(m.public_id), "full_name": m.user.full_name, "role": m.role},
                    "open": m.open,
                    "overdue": m.overdue,
                    "in_review": m.in_review,
                    "completed_this_month": m.completed_this_month,
                }
                for m in members
            ]
        )


class ReassignView(APIView):
    """Senior moves a member's open tasks (and optionally case assignments) to someone else."""

    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(request=ReassignSerializer, responses={200: None})
    @transaction.atomic
    def post(self, request):
        serializer = ReassignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        chamber = request.membership.chamber
        source = get_object_or_404(
            Membership, public_id=serializer.validated_data["from_member"], chamber=chamber
        )
        target = _member(request.membership, serializer.validated_data["to_member"])
        if source.pk == target.pk:
            raise ValidationError({"to_member": ["Choose a different member."]})
        tasks = Task.objects.filter(chamber=chamber, assignee=source, status__in=OPEN_STATUSES)
        moved = 0
        for task in tasks.select_related("case"):
            task.assignee = target
            task.save(update_fields=["assignee", "updated_at"])
            if task.case_id and not target.is_owner:
                task.case.assigned_members.add(target)
            moved += 1
        cases = 0
        if serializer.validated_data["include_cases"]:
            for case in source.assigned_cases.all():
                case.assigned_members.remove(source)
                if not target.is_owner:
                    case.assigned_members.add(target)
                cases += 1
        audit.record(
            "tasks.reassign",
            request=request,
            chamber=chamber,
            obj=source,
            metadata={"to": str(target.public_id), "tasks": moved, "cases": cases},
        )
        return Response({"tasks": moved, "cases": cases})
