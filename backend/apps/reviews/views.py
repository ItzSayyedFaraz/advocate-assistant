"""Working documents, working copies, review requests, approval rules."""

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.cases.access import get_visible_case, visible_cases
from apps.chambers.models import Membership
from apps.chambers.permissions import IsActiveChamberMember

from . import diff, services
from .models import ApprovalRule, Commit, ReviewComment, ReviewRequest, VersionedRecord, WorkingCopy
from .rules import can_review, rules_for
from .serializers import (
    ApprovalRuleSerializer,
    CommitBriefSerializer,
    CommitCreateSerializer,
    CommitSerializer,
    DecisionSerializer,
    RecordCreateSerializer,
    RecordSerializer,
    ReviewCommentSerializer,
    ReviewDecisionSerializer,
    ReviewListSerializer,
    UpdateCopySerializer,
    WorkingCopySerializer,
)

MEMBER = [IsAuthenticated, IsActiveChamberMember]


def visible_records(membership):
    return VersionedRecord.objects.filter(case__in=visible_cases(membership)).select_related(
        "case", "main_commit", "main_commit__author", "created_by"
    )


def get_record(membership, public_id) -> VersionedRecord:
    return get_object_or_404(visible_records(membership), public_id=public_id)


def get_copy(membership, public_id) -> WorkingCopy:
    """Own copies; reviewers may also open others' copies (read-only)."""
    qs = WorkingCopy.objects.filter(record__in=visible_records(membership)).select_related(
        "record", "owner__user", "base_commit", "head_commit", "task"
    )
    if not can_review(membership):
        qs = qs.filter(owner=membership)
    return get_object_or_404(qs, public_id=public_id)


def visible_reviews(membership):
    qs = ReviewRequest.objects.filter(chamber=membership.chamber).filter(
        Q(case__isnull=True) | Q(case__in=visible_cases(membership))
    )
    if not can_review(membership):
        qs = qs.filter(Q(author=membership.user) | Q(task__created_by=membership.user))
    return qs.select_related("author", "decided_by", "case", "task", "working_copy__record")


# --- records ------------------------------------------------------------------------------
class CaseRecordsView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=RecordSerializer(many=True))
    def get(self, request, public_id):
        case = get_visible_case(request.membership, public_id)
        records = (
            visible_records(request.membership)
            .filter(case=case, kind=VersionedRecord.Kind.WORK_DOCUMENT)
            .order_by("-updated_at")
        )
        return Response(RecordSerializer(records, many=True).data)

    @extend_schema(request=RecordCreateSerializer, responses={201: RecordSerializer})
    def post(self, request, public_id):
        from apps.tasks.services import visible_tasks

        case = get_visible_case(request.membership, public_id)
        serializer = RecordCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        title = data["title"].strip()
        if not title:
            raise ValidationError({"title": ["Give the document a title."]})
        content = services.clean_content(data["content"] or {"blocks": []})
        task = (
            get_object_or_404(visible_tasks(request.membership), public_id=data["task"])
            if data.get("task")
            else None
        )
        record, copy = services.create_record(request, case, title, content, task=task)
        out = RecordSerializer(record).data
        out["my_copy"] = str(copy.public_id) if copy else None
        return Response(out, status=status.HTTP_201_CREATED)


class RecordDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=RecordSerializer)
    def get(self, request, public_id):
        membership = request.membership
        record = get_record(membership, public_id)
        data = RecordSerializer(record).data
        data["history"] = CommitBriefSerializer(
            record.commits.filter(working_copy__isnull=True)
            .select_related("author", "approved_by")
            .order_by("-created_at"),
            many=True,
        ).data
        mine = record.working_copies.filter(owner=membership, status__in=["open", "submitted"]).first()
        data["my_copy"] = str(mine.public_id) if mine else None
        data["can_change_main"] = services.may_change_main(membership)
        data["copies"] = (
            [
                {"public_id": str(c.public_id), "owner_name": c.owner.user.full_name, "status": c.status}
                for c in record.working_copies.select_related("owner__user").filter(
                    status__in=["open", "submitted"]
                )
            ]
            if can_review(membership)
            else []
        )
        return Response(data)


class RecordCommitView(APIView):
    """Direct change to the official version (only for members allowed to act directly)."""

    permission_classes = MEMBER

    @extend_schema(request=CommitCreateSerializer, responses={201: CommitSerializer})
    @transaction.atomic
    def post(self, request, public_id):
        record = get_record(request.membership, public_id)
        serializer = CommitCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        commit = services.commit_main(
            request,
            record,
            data["message"],
            services.clean_content(data["content"]),
            data.get("expected_head"),
        )
        return Response(CommitSerializer(commit).data, status=status.HTTP_201_CREATED)


class CommitDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=CommitSerializer)
    def get(self, request, public_id):
        membership = request.membership
        qs = Commit.objects.filter(record__in=visible_records(membership)).select_related(
            "author", "approved_by"
        )
        if not can_review(membership):
            qs = qs.filter(Q(working_copy__isnull=True) | Q(working_copy__owner=membership))
        commit = get_object_or_404(qs, public_id=public_id)
        data = CommitSerializer(commit).data
        if commit.parent_id:
            data["diff"] = diff.diff(commit.parent.content, commit.content)
        return Response(data)


class StartCopyView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=None, responses={201: WorkingCopySerializer})
    @transaction.atomic
    def post(self, request, public_id):
        from apps.tasks.services import visible_tasks

        record = get_record(request.membership, public_id)
        task_id = request.data.get("task")
        task = get_object_or_404(visible_tasks(request.membership), public_id=task_id) if task_id else None
        copy = services.start_working_copy(record, request.membership, task=task)
        audit.record("record.copy", request=request, chamber=record.chamber, obj=copy)
        return Response(WorkingCopySerializer(copy).data, status=status.HTTP_201_CREATED)


# --- working copies -----------------------------------------------------------------------
class CopyDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=WorkingCopySerializer)
    def get(self, request, public_id):
        copy = get_copy(request.membership, public_id)
        data = WorkingCopySerializer(copy).data
        data["commits"] = CommitBriefSerializer(
            copy.commits.select_related("author").order_by("-created_at"), many=True
        ).data
        data["is_mine"] = copy.owner_id == request.membership.pk
        if not data["is_mine"]:  # unsaved work is private to its author
            data["autosave"], data["autosaved_at"] = None, None
        return Response(data)


class CopyCommitView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=CommitCreateSerializer, responses={201: CommitSerializer})
    @transaction.atomic
    def post(self, request, public_id):
        copy = get_copy(request.membership, public_id)
        serializer = CommitCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        commit = services.commit_to_copy(
            copy, request.user, data["message"], services.clean_content(data["content"])
        )
        return Response(CommitSerializer(commit).data, status=status.HTTP_201_CREATED)


class CopyUpdateView(APIView):
    """Bring the latest official version into my copy; on conflicts, ask which text to keep."""

    permission_classes = MEMBER

    @extend_schema(request=UpdateCopySerializer, responses={200: None, 409: None})
    @transaction.atomic
    def post(self, request, public_id):
        copy = get_copy(request.membership, public_id)
        serializer = UpdateCopySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        commit, conflicts = services.update_from_main(
            copy, request.user, serializer.validated_data.get("choices")
        )
        if conflicts:
            return Response(
                {
                    "detail": "Some paragraphs were changed in both versions. Choose which text to keep.",
                    "code": "conflict",
                    "errors": {},
                    "conflicts": conflicts,
                },
                status=status.HTTP_409_CONFLICT,
            )
        copy.refresh_from_db()
        return Response({"updated": commit is not None, "copy": WorkingCopySerializer(copy).data})


class CopySubmitView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=None, responses={201: ReviewListSerializer})
    def post(self, request, public_id):
        copy = get_copy(request.membership, public_id)
        note = str(request.data.get("note", ""))[:2000]
        review = services.submit_copy(request, copy, note)
        return Response(ReviewListSerializer(review).data, status=status.HTTP_201_CREATED)


class CopyAutosaveView(APIView):
    """Keep unsaved editor state (not a version). Only the copy's owner."""

    permission_classes = MEMBER

    @extend_schema(request=None, responses={200: None})
    def put(self, request, public_id):
        copy = get_copy(request.membership, public_id)
        content = services.clean_content(request.data.get("content"))
        copy = services.autosave_copy(copy, request.user, content)
        return Response({"autosaved_at": copy.autosaved_at})


class CopyPublishView(APIView):
    """Make my copy the official version without review (only members allowed to act directly)."""

    permission_classes = MEMBER

    @extend_schema(request=None, responses={201: CommitSerializer})
    def post(self, request, public_id):
        copy = get_copy(request.membership, public_id)
        commit = services.publish_copy(request, copy, str(request.data.get("message", ""))[:200])
        return Response(CommitSerializer(commit).data, status=status.HTTP_201_CREATED)


class RecordCompareView(APIView):
    """Compare any two saved versions of a record (side by side)."""

    permission_classes = MEMBER

    @extend_schema(
        parameters=[OpenApiParameter("from", str, required=True), OpenApiParameter("to", str, required=True)],
        responses={200: None},
    )
    def get(self, request, public_id):
        record = get_record(request.membership, public_id)
        qs = record.commits.all()
        if not can_review(request.membership):
            qs = qs.filter(Q(working_copy__isnull=True) | Q(working_copy__owner=request.membership))
        older = get_object_or_404(qs, public_id=request.query_params.get("from"))
        newer = get_object_or_404(qs, public_id=request.query_params.get("to"))
        return Response(
            {
                "from": CommitBriefSerializer(older).data,
                "to": CommitBriefSerializer(newer).data,
                "rows": diff.diff(older.content, newer.content),
            }
        )


class CopyDiffView(APIView):
    """What my copy changes compared with the version it started from."""

    permission_classes = MEMBER

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        copy = get_copy(request.membership, public_id)
        return Response({"rows": diff.diff(copy.base_commit.content, copy.head_commit.content)})


# --- reviews ------------------------------------------------------------------------------
class ReviewListView(APIView):
    permission_classes = MEMBER

    @extend_schema(
        parameters=[OpenApiParameter("status", str), OpenApiParameter("mine", bool)],
        responses=ReviewListSerializer(many=True),
    )
    def get(self, request):
        qs = visible_reviews(request.membership)
        if request.query_params.get("status"):
            qs = qs.filter(status__in=request.query_params["status"].split(","))
        if request.query_params.get("mine") == "true":
            qs = qs.filter(author=request.user)
        elif request.query_params.get("mine") == "false":
            qs = qs.exclude(author=request.user)
        return Response(ReviewListSerializer(qs.order_by("-created_at")[:200], many=True).data)


class ReviewDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=ReviewListSerializer)
    def get(self, request, public_id):
        membership = request.membership
        review = get_object_or_404(visible_reviews(membership), public_id=public_id)
        data = ReviewListSerializer(review).data
        data["decisions"] = ReviewDecisionSerializer(
            review.decisions.select_related("decided_by"), many=True
        ).data
        data["comments"] = ReviewCommentSerializer(review.comments.select_related("author"), many=True).data
        data["can_decide"] = review.status == "open" and services.may_decide(membership, review)
        data["is_author"] = review.author_id == request.user.id
        data["result"] = (
            review.result if review.author_id == request.user.id or can_review(membership) else {}
        )
        if review.kind == ReviewRequest.Kind.MERGE:
            copy = review.working_copy
            data["record"] = {"public_id": str(copy.record.public_id), "title": copy.record.title}
            data["copy"] = str(copy.public_id)
            data["is_behind"] = services.is_behind(copy)
            data["head"] = CommitSerializer(copy.head_commit).data
            data["commits"] = CommitBriefSerializer(
                copy.commits.select_related("author").order_by("created_at"), many=True
            ).data
            data["rows"] = diff.diff(copy.base_commit.content, copy.head_commit.content)
        return Response(data)


class ReviewDecideView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=DecisionSerializer, responses=ReviewListSerializer)
    def post(self, request, public_id):
        review = get_object_or_404(visible_reviews(request.membership), public_id=public_id)
        serializer = DecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = services.decide(
            request, review, serializer.validated_data["decision"], serializer.validated_data["reason"]
        )
        data = ReviewListSerializer(review).data
        data["result"] = review.result
        return Response(data)


class ReviewWithdrawView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=None, responses=ReviewListSerializer)
    def post(self, request, public_id):
        review = get_object_or_404(visible_reviews(request.membership), public_id=public_id)
        return Response(ReviewListSerializer(services.withdraw(request, review)).data)


class ReviewCommentsView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=ReviewCommentSerializer, responses={201: ReviewCommentSerializer})
    @transaction.atomic
    def post(self, request, public_id):
        review = get_object_or_404(visible_reviews(request.membership), public_id=public_id)
        serializer = ReviewCommentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        block_id = serializer.validated_data.get("block_id", "")
        commit = None
        if review.kind == ReviewRequest.Kind.MERGE:
            commit = review.working_copy.head_commit
            if block_id and block_id not in {b["id"] for b in commit.content["blocks"]} | {
                b["id"] for b in review.working_copy.base_commit.content["blocks"]
            }:
                raise ValidationError({"block_id": ["That paragraph is not in this version."]})
        elif block_id:
            raise ValidationError({"block_id": ["Paragraph comments are only for documents."]})
        comment = ReviewComment.objects.create(
            review=review, author=request.user, commit=commit, **serializer.validated_data
        )
        audit.record("review.comment", request=request, chamber=review.chamber, obj=review)
        return Response(ReviewCommentSerializer(comment).data, status=status.HTTP_201_CREATED)


class ReviewCommentResolveView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=None, responses=ReviewCommentSerializer)
    def post(self, request, public_id):
        comment = get_object_or_404(
            ReviewComment.objects.filter(review__in=visible_reviews(request.membership)), public_id=public_id
        )
        review = comment.review
        if request.user.id not in (comment.author_id, review.author_id) and not can_review(
            request.membership
        ):
            raise PermissionDenied("You cannot resolve this comment.")
        comment.resolved = bool(request.data.get("resolved", True))
        comment.save(update_fields=["resolved", "updated_at"])
        return Response(ReviewCommentSerializer(comment).data)


# --- approval rules -----------------------------------------------------------------------
class ApprovalRulesView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=ApprovalRuleSerializer(many=True))
    def get(self, request):
        return Response(rules_for(request.membership.chamber))

    @extend_schema(request=ApprovalRuleSerializer(many=True), responses=ApprovalRuleSerializer(many=True))
    @transaction.atomic
    def put(self, request):
        if not request.membership.is_owner:
            raise PermissionDenied("Only the senior advocate can change approval rules.", code="owner_only")
        serializer = ApprovalRuleSerializer(data=request.data, many=True)
        serializer.is_valid(raise_exception=True)
        chamber = request.membership.chamber
        for item in serializer.validated_data:
            rule, _ = ApprovalRule.objects.update_or_create(
                chamber=chamber,
                action=item["action"],
                defaults={"requires_approval": item["requires_approval"]},
            )
            members = list(
                Membership.objects.filter(chamber=chamber, public_id__in=item["exempt"]).exclude(
                    status=Membership.Status.REMOVED
                )
            )
            if len(members) != len(set(item["exempt"])):
                raise ValidationError({"exempt": ["Unknown member."]})
            rule.exempt_memberships.set(members)
        audit.record(
            "approval_rules.update",
            request=request,
            chamber=chamber,
            metadata={"rules": {i["action"]: i["requires_approval"] for i in serializer.validated_data}},
        )
        return Response(rules_for(chamber))
