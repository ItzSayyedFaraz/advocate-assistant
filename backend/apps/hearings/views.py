"""Hearing diary, versions, order copies, client date reminders and the calendar."""

import datetime as dt

from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.cases.access import get_visible_case, require, visible_cases
from apps.cases.timeline import add_event
from apps.chambers.permissions import IsActiveChamberMember, has_perm
from apps.core import files
from apps.reviews.actions import run

from .models import Hearing, HearingVersion
from .serializers import ClientMessageRequestSerializer, HearingSerializer, HearingVersionSerializer

MEMBER = [IsAuthenticated, IsActiveChamberMember]


def visible_hearing(membership, public_id) -> Hearing:
    return get_object_or_404(
        Hearing.objects.filter(case__in=visible_cases(membership)).select_related(
            "case", "case__chamber", "case__court", "stage"
        ),
        public_id=public_id,
    )


class CaseHearingsView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=HearingSerializer(many=True))
    def get(self, request, public_id):
        case = get_visible_case(request.membership, public_id)
        hearings = case.hearings.select_related("stage", "updated_by", "case")
        return Response(HearingSerializer(hearings, many=True, context={"case": case}).data)

    @extend_schema(request=HearingSerializer, responses={201: HearingSerializer, 202: None})
    def post(self, request, public_id):
        return run(request, "hearing.create", public_id, request.data)


class HearingDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=HearingSerializer, responses={200: HearingSerializer, 202: None})
    def patch(self, request, public_id):
        return run(request, "hearing.update", public_id, request.data)


class HearingVersionsView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=HearingVersionSerializer(many=True))
    def get(self, request, public_id):
        hearing = visible_hearing(request.membership, public_id)
        return Response(
            HearingVersionSerializer(hearing.versions.select_related("changed_by"), many=True).data
        )


class OrderCopyView(APIView):
    permission_classes = MEMBER
    parser_classes = [MultiPartParser]

    @extend_schema(responses={(200, "application/octet-stream"): bytes})
    def get(self, request, public_id):
        hearing = visible_hearing(request.membership, public_id)
        if not hearing.order_copy_key:
            raise NotFound()
        audit.record(
            "file.download",
            request=request,
            chamber=hearing.chamber,
            obj=hearing,
            metadata={"kind": "order_copy"},
        )
        ext = files.SIGNATURES[hearing.order_copy_mime][1]
        response = FileResponse(
            files.open_private(hearing.order_copy_key),
            as_attachment=True,
            filename=f"order-{hearing.hearing_date.strftime('%d-%m-%Y')}{ext}",
            content_type=hearing.order_copy_mime,
        )
        response["Cache-Control"] = "private, no-store"
        return response

    @extend_schema(
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {"file": {"type": "string", "format": "binary"}},
            }
        },
        responses=HearingSerializer,
    )
    @transaction.atomic
    def post(self, request, public_id):
        membership = request.membership
        hearing = visible_hearing(membership, public_id)
        require(membership, "hearings.record")
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": ["Choose a file."]})
        mime = files.validate_upload(upload, {"application/pdf", "image/jpeg", "image/png"})
        key = files.store_private(upload, mime, "order-copies")
        reason = "Order copy replaced" if hearing.order_copy_key else "Order copy uploaded"
        replaced = bool(hearing.order_copy_key)
        hearing = Hearing.objects.select_for_update().get(pk=hearing.pk)
        hearing.order_copy_key, hearing.order_copy_mime = key, mime
        hearing.version += 1
        hearing.updated_by = request.user
        hearing.save()
        HearingVersion.objects.create(
            hearing=hearing,
            version=hearing.version,
            snapshot=hearing.snapshot(),
            changed_by=request.user,
            change_reason=reason,
        )
        add_event(
            hearing.case,
            "order_copy_uploaded",
            actor=request.user,
            occurred_on=hearing.hearing_date,
            hearing=str(hearing.public_id),
            replaced=replaced,
        )
        audit.record("hearing.order_copy", request=request, chamber=hearing.chamber, obj=hearing)
        return Response(HearingSerializer(hearing, context={"case": hearing.case}).data)


def _advocate_name(chamber) -> str:
    return f"Adv. {chamber.owner.full_name}"


class HearingClientMessageView(APIView):
    """Prepare a date reminder for a client: text + WhatsApp/SMS link. Logged in the case timeline."""

    permission_classes = MEMBER

    @extend_schema(request=ClientMessageRequestSerializer, responses={200: None, 202: None})
    def post(self, request, public_id):
        return run(request, "message.hearing", public_id, request.data)


class CalendarView(APIView):
    """Hearings and task deadlines in a date range (appointments: Phase 6)."""

    permission_classes = MEMBER

    @extend_schema(
        parameters=[
            OpenApiParameter("start", str, required=True),
            OpenApiParameter("end", str, required=True),
        ],
        responses={200: None},
    )
    def get(self, request):
        try:
            start = dt.date.fromisoformat(request.query_params.get("start", "")[:10])
            end = dt.date.fromisoformat(request.query_params.get("end", "")[:10])
        except ValueError as exc:
            raise ValidationError({"start": ["Give start and end dates as YYYY-MM-DD."]}) from exc
        if (end - start).days > 120 or end < start:
            raise ValidationError({"end": ["Choose a range of at most 120 days."]})
        hearings = (
            Hearing.objects.filter(
                case__in=visible_cases(request.membership), hearing_date__gte=start, hearing_date__lte=end
            )
            .select_related("case", "case__court")
            .order_by("hearing_date")
        )
        events = [
            {
                "id": f"hearing-{h.public_id}",
                "type": "hearing",
                "date": h.hearing_date.isoformat(),
                "title": h.case.title,
                "purpose": h.purpose,
                "is_recorded": h.is_recorded,
                "case": str(h.case.public_id),
                "court_name_en": h.case.court.name_en if h.case.court else h.case.court_other,
                "court_name_mr": h.case.court.name_mr if h.case.court else h.case.court_other,
            }
            for h in hearings
        ]
        from apps.tasks.models import BoardStatus
        from apps.tasks.services import visible_tasks

        tasks = visible_tasks(request.membership).filter(deadline__gte=start, deadline__lte=end)
        if not has_perm(request.membership, "calendar.view_all"):
            tasks = tasks.filter(assignee=request.membership)
        events += [
            {
                "id": f"task-{t.public_id}",
                "type": "task",
                "date": t.deadline.isoformat(),
                "title": t.title,
                "task": str(t.public_id),
                "status": t.status,
                "priority": t.priority,
                "is_done": t.status == BoardStatus.DONE,
                "assignee_name": t.assignee.user.full_name if t.assignee else "",
                "case": str(t.case.public_id) if t.case_id else None,
            }
            for t in tasks
        ]
        events.sort(key=lambda e: e["date"])
        return Response(
            {"events": events, "includes": ["hearings", "tasks"], "not_yet_available": ["appointments"]}
        )
