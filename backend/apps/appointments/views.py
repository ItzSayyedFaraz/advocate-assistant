"""Availability settings (advocate), booking and answering appointments."""

from __future__ import annotations

import datetime as dt

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import AccountType
from apps.audit import service as audit
from apps.directory.models import ProblemDescription
from apps.directory.views import DirectoryOpen, public_profile, require_client

from . import services
from .models import MODES, Appointment, AvailabilityException, AvailabilityRule

ADVOCATE_TYPES = (AccountType.ADVOCATE, AccountType.JUNIOR)


# --- availability -----------------------------------------------------------------------------
class RuleSerializer(serializers.ModelSerializer):
    modes = serializers.ListField(child=serializers.ChoiceField(choices=MODES), min_length=1, max_length=2)
    slot_minutes = serializers.IntegerField(min_value=15, max_value=180)
    weekday = serializers.IntegerField(min_value=0, max_value=6)

    class Meta:
        model = AvailabilityRule
        fields = ["weekday", "start_time", "end_time", "slot_minutes", "modes"]

    def validate(self, attrs):
        if attrs["end_time"] <= attrs["start_time"]:
            raise serializers.ValidationError({"end_time": ["End must be after start."]})
        return attrs


class DayOffSerializer(serializers.ModelSerializer):
    class Meta:
        model = AvailabilityException
        fields = ["date", "note"]


class AvailabilityView(APIView):
    permission_classes = [IsAuthenticated]

    def _check(self, request):
        if request.user.account_type not in ADVOCATE_TYPES:
            raise PermissionDenied("Only advocates set consultation hours.", code="advocates_only")

    @extend_schema(responses={200: None})
    def get(self, request):
        self._check(request)
        return Response(
            {
                "rules": RuleSerializer(request.user.availability_rules.all(), many=True).data,
                "days_off": DayOffSerializer(
                    request.user.availability_exceptions.filter(date__gte=timezone.localdate()), many=True
                ).data,
            }
        )

    @extend_schema(request=None, responses={200: None})
    @transaction.atomic
    def put(self, request):
        self._check(request)
        rules = RuleSerializer(data=request.data.get("rules", []), many=True)
        days = DayOffSerializer(data=request.data.get("days_off", []), many=True)
        rules.is_valid(raise_exception=True)
        days.is_valid(raise_exception=True)
        if len(rules.validated_data) > 50 or len(days.validated_data) > 200:
            raise ValidationError({"rules": ["Too many entries."]})
        by_day: dict[int, list] = {}
        for r in rules.validated_data:
            for other in by_day.get(r["weekday"], []):
                if r["start_time"] < other["end_time"] and other["start_time"] < r["end_time"]:
                    raise ValidationError(
                        {"rules": ["Two time ranges on the same day overlap."]}, code="overlap"
                    )
            by_day.setdefault(r["weekday"], []).append(r)
        dates = [d["date"] for d in days.validated_data]
        if len(set(dates)) != len(dates):
            raise ValidationError({"days_off": ["A day is listed twice."]})
        request.user.availability_rules.all().delete()
        AvailabilityRule.objects.bulk_create(
            AvailabilityRule(advocate=request.user, **r) for r in rules.validated_data
        )
        request.user.availability_exceptions.filter(date__gte=timezone.localdate()).delete()
        AvailabilityException.objects.bulk_create(
            AvailabilityException(advocate=request.user, **d) for d in days.validated_data
        )
        audit.record("availability.update", request=request, metadata={"rules": len(rules.validated_data)})
        return self.get(request)


# --- appointments -------------------------------------------------------------------------------
class AppointmentSerializer(serializers.ModelSerializer):
    advocate = serializers.SerializerMethodField()
    client = serializers.SerializerMethodField()
    thread = serializers.SerializerMethodField()
    my_role = serializers.SerializerMethodField()

    class Meta:
        model = Appointment
        fields = [
            "public_id",
            "advocate",
            "client",
            "my_role",
            "start",
            "end",
            "mode",
            "status",
            "hold_expires_at",
            "original_start",
            "proposed_by_advocate_note",
            "decline_reason",
            "fee_display",
            "thread",
            "created_at",
        ]

    def _me(self):
        return self.context["request"].user

    def get_my_role(self, a) -> str:
        return "advocate" if a.advocate_id == self._me().pk else "client"

    def get_advocate(self, a) -> dict:
        out = {"public_id": str(a.advocate.public_id), "full_name": a.advocate.full_name}
        profile = getattr(a.advocate, "advocate_profile", None)
        if profile is not None:
            out.update(city=profile.city, district=profile.district)
            if a.status == Appointment.Status.ACCEPTED:  # contact shared once accepted (D-085)
                out.update(
                    phone=profile.contact_phone,
                    email=profile.contact_email or a.advocate.email,
                    office_address=profile.office_address if a.mode == Appointment.Mode.IN_PERSON else "",
                )
        return out

    def get_client(self, a) -> dict:
        out = {"public_id": str(a.client.public_id), "full_name": a.client.full_name}
        if self.get_my_role(a) == "advocate" and a.status != Appointment.Status.HELD:
            out["email"] = a.client.email
        return out

    def get_thread(self, a) -> str | None:
        thread = getattr(a, "thread", None)
        return str(thread.public_id) if thread else None


class AppointmentDetailSerializer(AppointmentSerializer):
    note = serializers.SerializerMethodField()
    problem = serializers.SerializerMethodField()
    meeting_url = serializers.SerializerMethodField()

    class Meta(AppointmentSerializer.Meta):
        fields = [*AppointmentSerializer.Meta.fields, "note", "problem", "meeting_url"]

    def get_note(self, a) -> str:
        return a.note

    def get_problem(self, a) -> dict | None:
        if not a.problem_id:
            return None
        p = a.problem
        return {"text": p.text, "language": p.language, "practice_areas": p.suggested_practice_areas,
                "district": p.district, "answers": p.answers}  # fmt: skip

    def get_meeting_url(self, a) -> str:
        return a.meeting_url if a.status == Appointment.Status.ACCEPTED else ""


def mine(user):
    return Appointment.objects.filter(Q(advocate=user) | Q(client=user)).select_related(
        "advocate", "advocate__advocate_profile", "client", "problem", "thread"
    )


def get_mine(request, public_id) -> Appointment:
    return get_object_or_404(mine(request.user), public_id=public_id)


class HoldInput(serializers.Serializer):
    advocate = serializers.UUIDField()
    start = serializers.DateTimeField()
    mode = serializers.ChoiceField(choices=MODES)


class HoldView(APIView):
    """Keep a free slot for a few minutes while the client writes the request."""

    permission_classes = [IsAuthenticated, DirectoryOpen]

    @extend_schema(request=HoldInput, responses={201: AppointmentSerializer})
    def post(self, request):
        require_client(request.user)
        s = HoldInput(data=request.data)
        s.is_valid(raise_exception=True)
        profile = public_profile(s.validated_data["advocate"])
        appt = services.hold(profile.user, request.user, s.validated_data["start"], s.validated_data["mode"])
        return Response(
            AppointmentSerializer(appt, context={"request": request}).data, status=status.HTTP_201_CREATED
        )


class AppointmentListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        parameters=[
            OpenApiParameter("as", str, enum=["client", "advocate"]),
            OpenApiParameter("when", str, enum=["upcoming", "past"]),
        ],
        responses=AppointmentSerializer(many=True),
    )
    def get(self, request):
        services.expire_holds()
        qs = mine(request.user).exclude(status=Appointment.Status.HELD)
        role = request.query_params.get("as")
        if role == "client":
            qs = qs.filter(client=request.user)
        elif role == "advocate":
            qs = qs.filter(advocate=request.user)
        now = timezone.now()
        if request.query_params.get("when") == "past":
            qs = qs.filter(Q(end__lt=now) | Q(status__in=["declined", "cancelled", "expired"])).order_by(
                "-start"
            )
        else:
            qs = qs.filter(end__gte=now, status__in=["requested", "proposed", "accepted"]).order_by("start")
        return Response(AppointmentSerializer(qs[:100], many=True, context={"request": request}).data)


class AppointmentDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=AppointmentDetailSerializer)
    def get(self, request, public_id):
        services.expire_holds()
        return Response(
            AppointmentDetailSerializer(get_mine(request, public_id), context={"request": request}).data
        )


class ActionView(APIView):
    """POST /appointments/<id>/<action>/ : request | accept | decline | propose | respond | cancel."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses=AppointmentDetailSerializer)
    @transaction.atomic
    def post(self, request, public_id, action):
        appt = get_mine(request, public_id)
        me = request.user
        is_advocate, is_client = appt.advocate_id == me.pk, appt.client_id == me.pk
        data = request.data
        if action == "request" and is_client:
            problem = None
            if data.get("problem"):
                problem = get_object_or_404(ProblemDescription, public_id=data["problem"], client=me)
            services.request(appt, str(data.get("note", "")), problem)
        elif action == "accept" and is_advocate:
            services.accept(appt)
        elif action == "decline" and is_advocate:
            services.decline(appt, str(data.get("reason", "")))
        elif action == "propose" and is_advocate:
            try:
                start = dt.datetime.fromisoformat(str(data.get("start")))
            except ValueError as exc:
                raise ValidationError({"start": ["Choose a free slot."]}) from exc
            if timezone.is_naive(start):
                start = timezone.make_aware(start, services.IST)
            services.propose(appt, start, str(data.get("note", "")))
        elif action == "respond" and is_client:
            services.answer_proposal(appt, bool(data.get("agree")))
        elif action == "cancel" and (is_client or is_advocate):
            services.cancel(appt, me)
        else:
            raise PermissionDenied("You cannot do this for this appointment.", code="not_allowed")
        audit.record(f"appointment.{action}", request=request, obj=appt, metadata={"status": appt.status})
        appt.refresh_from_db()
        return Response(AppointmentDetailSerializer(appt, context={"request": request}).data)
