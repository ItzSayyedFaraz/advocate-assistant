"""Advocates' marks on AI answers, and the chamber owner's sharing choice (D-120 option 2b, D-134).

* A mark is private to the chamber. It records the kind (useful source / wrong source / wrong
  statement / law missing), which statement (part + position) and that statement's **library**
  sources; case-file sources are never recorded.
* ``shared`` is fixed when the mark is given: true only if the owner had agreed to sharing at that
  moment. Platform admins see only shared marks, and only the structured signal - never the
  question, facts, answer text, private note or anything from case files.
"""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.chambers.permissions import IsChamberOwner

from .models import AnswerClaim, AnswerFeedback, FeedbackSharing, ResearchMessage
from .present import feedback_json
from .research_views import IsChamberResearcher, require_ai, visible_sessions

K = AnswerFeedback.Kind
STATEMENT_KINDS = {K.USEFUL_SOURCE, K.WRONG_SOURCE, K.WRONG_STATEMENT}
MAX_MISSING_PER_MESSAGE = 5


def sharing_for(chamber) -> FeedbackSharing:
    obj, _ = FeedbackSharing.objects.get_or_create(chamber=chamber)
    return obj


def library_refs(claims) -> list[str]:
    refs = []
    for c in claims:
        if c.section_id:
            refs.append(f"section:{c.section.act.code}:{c.section.number}")
        elif c.judgment_paragraph_id:
            p = c.judgment_paragraph
            refs.append(f"judgment:{p.judgment.public_id}#{p.number}")
        elif c.document_paragraph_id:
            p = c.document_paragraph
            refs.append(f"document:{p.document.public_id}#{p.number}")
        # case-file sources are confidential: never recorded here
    return refs


class FeedbackSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=K.values)
    part = serializers.CharField(max_length=20, required=False, allow_blank=True)
    position = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    missing_act = serializers.CharField(max_length=120, required=False, allow_blank=True)
    missing_section = serializers.CharField(max_length=40, required=False, allow_blank=True)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)


class MessageFeedbackView(APIView):
    permission_classes = [IsAuthenticated, IsChamberResearcher]

    @extend_schema(request=FeedbackSerializer, responses={201: None})
    def post(self, request, public_id):
        require_ai(request)
        msg = get_object_or_404(
            ResearchMessage.objects.select_related("session"),
            public_id=public_id,
            session__in=visible_sessions(request),
        )
        if msg.status != ResearchMessage.Status.DONE:
            raise ValidationError({"non_field_errors": ["Wait for the answer first."]}, code="not_done")
        ser = FeedbackSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        chamber = request.membership.chamber
        fields = {
            "chamber": chamber, "kind": d["kind"], "note": d.get("note", "").strip(),
            "shared": sharing_for(chamber).enabled, "language": msg.session.language, "mode": msg.mode,
            "model_name": msg.model,
        }  # fmt: skip
        if d["kind"] == K.MISSING_LAW:
            act = d.get("missing_act", "").strip()
            if len(act) < 2:
                raise ValidationError({"missing_act": ["Name the Act (no client details)."]})
            if msg.feedback.filter(user=request.user, kind=K.MISSING_LAW).count() >= MAX_MISSING_PER_MESSAGE:
                raise ValidationError(
                    {"missing_act": ["You have already added 5 missing laws to this answer."]}
                )
            fb = AnswerFeedback.objects.create(
                message=msg, user=request.user, missing_act=act,
                missing_section=d.get("missing_section", "").strip(), **fields,
            )  # fmt: skip
        else:
            part, position = d.get("part", ""), d.get("position")
            claims = list(
                AnswerClaim.objects.filter(message=msg, part=part, position=position)
                .exclude(label=AnswerClaim.Label.REMOVED)
                .select_related(
                    "section__act", "judgment_paragraph__judgment", "document_paragraph__document"
                )
            )
            if not part or position is None or not claims:
                raise ValidationError({"position": ["Choose a statement of this answer."]})
            try:
                with transaction.atomic():
                    fb, _ = AnswerFeedback.objects.update_or_create(
                        message=msg, user=request.user, part=part, position=position,
                        defaults={**fields, "sources": library_refs(claims), "review": AnswerFeedback.Review.NEW},
                    )  # fmt: skip
            except IntegrityError as exc:  # two clicks at once
                raise ValidationError({"non_field_errors": ["Please try again."]}) from exc
        audit.record(
            "ai.feedback", request=request, chamber=chamber, obj=msg.session,
            metadata={"kind": fb.kind, "shared": fb.shared},
        )  # fmt: skip
        return Response(feedback_json(fb), status=status.HTTP_201_CREATED)


class FeedbackDetailView(APIView):
    permission_classes = [IsAuthenticated, IsChamberResearcher]

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        fb = get_object_or_404(AnswerFeedback, public_id=public_id, chamber=request.membership.chamber)
        if fb.user_id != request.user.pk:
            raise PermissionDenied("Only the person who gave this mark can remove it.", code="not_owner")
        fb.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def sharing_json(s: FeedbackSharing) -> dict:
    return {
        "enabled": s.enabled,
        "agreed_at": s.agreed_at.isoformat() if s.agreed_at else None,
        "agreed_by": s.agreed_by.full_name if s.agreed_by_id else "",
        "stopped_at": s.stopped_at.isoformat() if s.stopped_at else None,
    }


class SharingSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()


class FeedbackSharingView(APIView):
    """Only the chamber owner decides (owner decision D-120: off until agreed, can be stopped)."""

    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(sharing_json(sharing_for(request.membership.chamber)))

    @extend_schema(request=SharingSerializer, responses={200: None})
    def put(self, request):
        ser = SharingSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        s = sharing_for(request.membership.chamber)
        on = ser.validated_data["enabled"]
        if on != s.enabled:
            now = timezone.now()
            if on:
                s.enabled, s.agreed_at, s.agreed_by, s.stopped_at = True, now, request.user, None
            else:
                s.enabled, s.stopped_at = False, now
            s.save()
            audit.record(
                "ai.feedback_sharing", request=request, chamber=request.membership.chamber,
                obj=request.membership.chamber, metadata={"enabled": on},
            )  # fmt: skip
        return Response(sharing_json(s))
