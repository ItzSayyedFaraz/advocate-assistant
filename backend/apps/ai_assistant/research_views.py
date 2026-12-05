"""AI legal assistant API.

Who: active chamber members whose account may use the library (advocate, junior, staff) and who
have the `ai.use` permission (owner always; juniors by default; staff only if allowed).
What they see: their own research sessions, plus sessions saved to a case they can see (read
only). Another chamber's session, or a case they cannot see, is a 404. Platform admins have no
chamber and so never see chamber research.
"""

from __future__ import annotations

from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.cases.access import get_visible_case, visible_cases
from apps.cases.timeline import add_event
from apps.chambers.permissions import active_membership_or_404, has_perm
from apps.library.views import IsResearcher
from apps.subscriptions import limits

from . import assistant, export, present, providers
from .models import AISettings, ResearchMessage, ResearchSession


class IsChamberResearcher(BasePermission):
    def has_permission(self, request, view):
        if not IsResearcher().has_permission(request, view):
            return False
        request.membership = active_membership_or_404(request.user)
        return True


def require_ai(request) -> None:
    if not has_perm(request.membership, "ai.use"):
        raise PermissionDenied(
            "You do not have permission to use the AI assistant.", code="permission_denied"
        )


def visible_sessions(request):
    m = request.membership
    return ResearchSession.objects.filter(chamber=m.chamber).filter(
        Q(user=request.user) | Q(saved_to_case_at__isnull=False, case__in=visible_cases(m))
    )


def get_session(request, public_id, *, own: bool = False) -> ResearchSession:
    s = get_object_or_404(visible_sessions(request).select_related("case", "user"), public_id=public_id)
    if own and s.user_id != request.user.pk:
        raise PermissionDenied("Only the person who started this research can change it.", code="not_owner")
    return s


def can_see_case(request, s: ResearchSession) -> bool:
    return bool(s.case_id) and visible_cases(request.membership).filter(pk=s.case_id).exists()


def status_json(request) -> dict:
    cfg = AISettings.current()
    return {
        "mode": "sources" if cfg.llm_provider == AISettings.LLM.NONE else "ai",
        "provider": cfg.llm_provider,
        "model": providers.model_label(cfg),
        "external": providers.is_external(cfg),
        "can_use": has_perm(request.membership, "ai.use"),
        "embedding_model": cfg.embedding_model_name(),
    }


class AssistantStatusView(APIView):
    permission_classes = [IsAuthenticated, IsChamberResearcher]

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(status_json(request))


class NewSessionSerializer(serializers.Serializer):
    facts = serializers.CharField(max_length=20_000, trim_whitespace=True)
    question = serializers.CharField(max_length=5000, required=False, allow_blank=True, default="")
    case = serializers.UUIDField(required=False, allow_null=True)
    case_documents = serializers.ListField(
        child=serializers.UUIDField(), required=False, max_length=50, default=list
    )
    court = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    state = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    incident_date = serializers.DateField(required=False, allow_null=True)
    language = serializers.ChoiceField(choices=["en", "mr", "hi"], default="en")


class FollowUpSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=5000, trim_whitespace=True)


class SessionPatchSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200, trim_whitespace=True)


class SaveToCaseSerializer(serializers.Serializer):
    case = serializers.UUIDField()


def _title(facts: str, question: str) -> str:
    text = " ".join((question or facts).split())
    return text[:117] + "…" if len(text) > 120 else text


class SessionListView(APIView):
    permission_classes = [IsAuthenticated, IsChamberResearcher]

    def get_throttles(self):
        if self.request.method == "POST":
            self.throttle_scope = "ai_ask"
            return [ScopedRateThrottle()]
        return []

    @extend_schema(
        operation_id="ai_sessions_list", parameters=[OpenApiParameter("case", str)], responses={200: None}
    )
    def get(self, request):
        if case_id := request.query_params.get("case"):
            case = get_visible_case(request.membership, case_id)
            qs = visible_sessions(request).filter(case=case, saved_to_case_at__isnull=False)
        else:
            qs = visible_sessions(request).filter(user=request.user)
        rows = qs.select_related("case", "user")[:100]
        return Response([present.session_summary(s, request.user) for s in rows])

    @extend_schema(request=NewSessionSerializer, responses={201: None})
    def post(self, request):
        require_ai(request)
        ser = NewSessionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        case = None
        docs: list[str] = []
        if d.get("case"):
            case = get_visible_case(request.membership, d["case"])
            if d["case_documents"]:
                from apps.documents.models import CaseDocument

                found = set(
                    CaseDocument.objects.filter(case=case, public_id__in=d["case_documents"]).values_list(
                        "public_id", flat=True
                    )
                )
                if len(found) != len(set(d["case_documents"])):
                    raise ValidationError({"case_documents": ["Choose documents of the linked case."]})
                docs = [str(x) for x in d["case_documents"]]
        elif d["case_documents"]:
            raise ValidationError({"case_documents": ["Link a case first."]})
        limits.consume(request.membership.chamber, "ai_queries_month")
        session = ResearchSession.objects.create(
            chamber=request.membership.chamber,
            user=request.user,
            case=case,
            case_documents=docs,
            title=_title(d["facts"], d["question"]),
            facts=d["facts"],
            court=d["court"],
            state=d["state"],
            incident_date=d.get("incident_date"),
            language=d["language"],
        )
        msg = ResearchMessage.objects.create(session=session, question=d["question"])
        assistant.start(msg)
        audit.record(
            "ai.session.create",
            request=request,
            chamber=request.membership.chamber,
            obj=session,
            metadata={"case_linked": case is not None, "documents": len(docs)},
        )
        session.refresh_from_db()
        return Response(
            present.session_json(session, request.user, can_see_case(request, session)),
            status=status.HTTP_201_CREATED,
        )


class SessionDetailView(APIView):
    permission_classes = [IsAuthenticated, IsChamberResearcher]

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        s = get_session(request, public_id)
        return Response(present.session_json(s, request.user, can_see_case(request, s)))

    @extend_schema(request=SessionPatchSerializer, responses={200: None})
    def patch(self, request, public_id):
        s = get_session(request, public_id, own=True)
        ser = SessionPatchSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        s.title = ser.validated_data["title"]
        s.save(update_fields=["title", "updated_at"])
        return Response(present.session_summary(s, request.user))

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        s = get_session(request, public_id, own=True)
        audit.record("ai.session.delete", request=request, chamber=s.chamber, obj=s)
        s.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class FollowUpView(APIView):
    permission_classes = [IsAuthenticated, IsChamberResearcher]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ai_ask"

    @extend_schema(request=FollowUpSerializer, responses={201: None})
    def post(self, request, public_id):
        require_ai(request)
        s = get_session(request, public_id, own=True)
        ser = FollowUpSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if s.messages.filter(
            status__in=[ResearchMessage.Status.PENDING, ResearchMessage.Status.RUNNING]
        ).exists():
            raise ValidationError({"question": ["Please wait for the current answer first."]}, code="busy")
        if s.messages.count() >= 30:
            raise ValidationError({"question": ["This research has many questions; please start a new one."]})
        limits.consume(request.membership.chamber, "ai_queries_month")
        msg = ResearchMessage.objects.create(session=s, question=ser.validated_data["question"])
        assistant.start(msg)
        s.refresh_from_db()
        return Response(
            present.session_json(s, request.user, can_see_case(request, s)), status=status.HTTP_201_CREATED
        )


class SaveToCaseView(APIView):
    permission_classes = [IsAuthenticated, IsChamberResearcher]

    @extend_schema(request=SaveToCaseSerializer, responses={200: None})
    def post(self, request, public_id):
        s = get_session(request, public_id, own=True)
        ser = SaveToCaseSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        case = get_visible_case(request.membership, ser.validated_data["case"])
        if s.case_id and s.case_id != case.pk:
            raise ValidationError(
                {"case": ["This research already belongs to another case."]}, code="other_case"
            )
        first = s.saved_to_case_at is None
        s.case = case
        s.saved_to_case_at = s.saved_to_case_at or timezone.now()
        s.saved_by = request.user
        s.save(update_fields=["case", "saved_to_case_at", "saved_by", "updated_at"])
        if first:
            add_event(case, "research_saved", actor=request.user, title=s.title[:120])
            audit.record(
                "ai.session.save_to_case",
                request=request,
                chamber=s.chamber,
                obj=s,
                metadata={"case": str(case.public_id)},
            )
        return Response(present.session_json(s, request.user, True))

    @extend_schema(responses={200: None})
    def delete(self, request, public_id):
        s = get_session(request, public_id, own=True)
        s.saved_to_case_at = None
        s.save(update_fields=["saved_to_case_at", "updated_at"])
        audit.record("ai.session.remove_from_case", request=request, chamber=s.chamber, obj=s)
        return Response(present.session_json(s, request.user, can_see_case(request, s)))


class ExportView(APIView):
    permission_classes = [IsAuthenticated, IsChamberResearcher]

    @extend_schema(
        parameters=[
            OpenApiParameter("as", str, enum=["pdf", "docx"]),
            OpenApiParameter("lang", str, enum=["en", "mr"]),
        ],
        responses={200: None},
    )
    def get(self, request, public_id):
        s = get_session(request, public_id)
        fmt = request.query_params.get("as", "pdf")  # ("format" is taken by the API framework)
        lang = request.query_params.get("lang", s.language if s.language in ("en", "mr") else "en")
        if fmt not in ("pdf", "docx") or lang not in ("en", "mr"):
            raise ValidationError({"as": ["Choose pdf or docx, and en or mr."]})
        data = present.session_json(s, request.user, can_see_case(request, s))
        if fmt == "pdf":
            body, mime = export.to_pdf(data, lang), "application/pdf"
        else:
            body, mime = (
                export.to_docx(data, lang),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        audit.record("ai.session.export", request=request, chamber=s.chamber, obj=s, metadata={"format": fmt})
        resp = HttpResponse(body, content_type=mime)
        resp["Content-Disposition"] = f'attachment; filename="research-{str(s.public_id)[:8]}.{fmt}"'
        resp["Cache-Control"] = "no-store"
        return resp
