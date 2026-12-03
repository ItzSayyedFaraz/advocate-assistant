"""Public directory (behind FEATURE_PUBLIC_DIRECTORY), triage and the client's saved problems."""

from __future__ import annotations

import datetime as dt

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import AccountType, AdvocateProfile, VerificationStatus
from apps.appointments import services as booking

from .models import ProblemDescription
from .ordering import neutral_order
from .triage import DISCLAIMER, triage

PAGE_SIZE = 20


class DirectoryOpen(BasePermission):
    """The public directory stays closed (404) until the legal review is done (A6, D-084)."""

    def has_permission(self, request, view) -> bool:
        if not settings.FEATURE_PUBLIC_DIRECTORY:
            raise NotFound("The advocate directory is not open yet.")
        return True


class SiteConfigView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response({"public_directory": bool(settings.FEATURE_PUBLIC_DIRECTORY)})


# --- serializers ----------------------------------------------------------------------------
class PublicAdvocateSerializer(serializers.ModelSerializer):
    """Factual fields only (A6.3). Phone, email and street address are not public (D-085)."""

    public_id = serializers.UUIDField(source="user.public_id")
    full_name = serializers.CharField(source="user.full_name")
    years_of_experience = serializers.SerializerMethodField()
    verified = serializers.SerializerMethodField()
    practice_areas = serializers.SerializerMethodField()
    courts = serializers.SerializerMethodField()

    class Meta:
        model = AdvocateProfile
        fields = [
            "public_id",
            "full_name",
            "enrolment_number",
            "enrolment_date",
            "years_of_experience",
            "verified",
            "state_bar_council",
            "bar_association",
            "qualifications",
            "practice_areas",
            "courts",
            "other_courts",
            "languages",
            "city",
            "district",
            "state",
            "consultation_modes",
            "consultation_fee",
        ]

    def get_years_of_experience(self, p) -> int | None:
        return p.years_of_experience()

    def get_verified(self, p) -> bool:
        return p.verification_status == VerificationStatus.VERIFIED

    def get_practice_areas(self, p) -> list[dict]:
        return [{"code": a.code, "name_en": a.name_en, "name_mr": a.name_mr} for a in p.practice_areas.all()]

    def get_courts(self, p) -> list[dict]:
        return [{"code": c.code, "name_en": c.name_en, "name_mr": c.name_mr} for c in p.courts.all()]


def listed():
    return (
        AdvocateProfile.objects.filter(
            listed_in_directory=True, user__is_active=True, enrolment_date__isnull=False
        )
        .select_related("user")
        .prefetch_related("practice_areas", "courts")
    )


def years_ago(today: dt.date, years: int) -> dt.date:
    try:
        return today.replace(year=today.year - years)
    except ValueError:  # 29 February
        return today.replace(year=today.year - years, day=28)


# --- directory ------------------------------------------------------------------------------
class AdvocateListView(APIView):
    permission_classes = [AllowAny, DirectoryOpen]

    @extend_schema(
        operation_id="directory_advocates_list",
        parameters=[
            OpenApiParameter(n, str)
            for n in ("district", "court", "practice_area", "language", "mode", "q", "near")
        ]
        + [
            OpenApiParameter("min_experience", int, description="Years since enrolment"),
            OpenApiParameter("verified", bool),
            OpenApiParameter("available_within", int, description="Has a free slot within N days (1-30)"),
            OpenApiParameter("page", int),
        ],
        responses={200: None},
    )
    def get(self, request):
        p = request.query_params
        qs = listed()
        if p.get("district"):
            qs = qs.filter(district__iexact=p["district"].strip())
        if p.get("court"):
            qs = qs.filter(courts__code=p["court"])
        if p.get("practice_area"):
            qs = qs.filter(practice_areas__code=p["practice_area"])
        if p.get("q"):
            qs = qs.filter(user__full_name__icontains=p["q"].strip()[:100])
        if p.get("verified") == "true":
            qs = qs.filter(verification_status=VerificationStatus.VERIFIED)
        if p.get("min_experience"):
            try:
                years = max(0, min(int(p["min_experience"]), 70))
            except ValueError as exc:
                raise ValidationError({"min_experience": ["Give a number of years."]}) from exc
            qs = qs.filter(enrolment_date__lte=years_ago(timezone.localdate(), years))
        profiles = list(qs.distinct()[:1000])
        # JSON list fields are filtered in Python (works the same on SQLite and Postgres)
        if p.get("language"):
            profiles = [x for x in profiles if p["language"] in (x.languages or [])]
        if p.get("mode"):
            profiles = [x for x in profiles if p["mode"] in (x.consultation_modes or [])]
        if p.get("available_within"):
            try:
                days = max(1, min(int(p["available_within"]), 30))
            except ValueError as exc:
                raise ValidationError({"available_within": ["Give a number of days."]}) from exc
            booking.expire_holds()
            today = timezone.localdate()
            profiles = [x for x in profiles if booking.slots(x.user, today, days)]
        ordered = neutral_order(profiles, near_district=p.get("near") or p.get("district") or "")
        try:
            page = max(1, int(p.get("page", 1)))
        except ValueError:
            page = 1
        chunk = ordered[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
        return Response(
            {
                "count": len(ordered),
                "page": page,
                "page_size": PAGE_SIZE,
                "results": PublicAdvocateSerializer(chunk, many=True).data,
                "order_note": (
                    "Neutral order: your district first, then a daily rotation. "
                    "Paid plans never change the order."
                ),
            }
        )


def public_profile(public_id) -> AdvocateProfile:
    return get_object_or_404(listed(), user__public_id=public_id)


class AdvocateDetailView(APIView):
    permission_classes = [AllowAny, DirectoryOpen]

    @extend_schema(responses=PublicAdvocateSerializer)
    def get(self, request, public_id):
        data = PublicAdvocateSerializer(public_profile(public_id)).data
        data["fee_note"] = "Payable directly to the advocate. No payment is made through this platform."
        return Response(data)


class AdvocateSlotsView(APIView):
    permission_classes = [AllowAny, DirectoryOpen]

    @extend_schema(
        parameters=[OpenApiParameter("from", str), OpenApiParameter("days", int)], responses={200: None}
    )
    def get(self, request, public_id):
        profile = public_profile(public_id)
        try:
            start = dt.date.fromisoformat(
                request.query_params.get("from") or timezone.localdate().isoformat()
            )
            days = int(request.query_params.get("days", 14))
        except ValueError as exc:
            raise ValidationError({"from": ["Use a date like 2026-12-31."]}) from exc
        start = max(start, timezone.localdate())
        booking.expire_holds()
        free = booking.slots(profile.user, start, days)
        return Response(
            [
                {"start": s["start"].isoformat(), "end": s["end"].isoformat(), "modes": s["modes"]}
                for s in free[:300]
            ]
        )


# --- describe your problem --------------------------------------------------------------------
class TriageInput(serializers.Serializer):
    text = serializers.CharField(max_length=4000)
    language = serializers.ChoiceField(choices=["en", "mr", "hi"], default="en")


class TriageView(APIView):
    """Suggest practice areas / district for a problem text. Nothing is stored here."""

    permission_classes = [AllowAny, DirectoryOpen]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "triage"

    @extend_schema(request=TriageInput, responses={200: None})
    def post(self, request):
        s = TriageInput(data=request.data)
        s.is_valid(raise_exception=True)
        result = triage(s.validated_data["text"], s.validated_data["language"])
        return Response(
            {
                "practice_areas": result.practice_areas,
                "district": result.district,
                "follow_up": result.follow_up,
                "disclaimer": result.disclaimer,
                "source": result.source,
            }
        )


class ProblemSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProblemDescription
        fields = [
            "public_id",
            "text",
            "language",
            "suggested_practice_areas",
            "district",
            "answers",
            "source",
            "created_at",
        ]
        read_only_fields = ["public_id", "suggested_practice_areas", "source", "created_at"]

    def validate_answers(self, value):
        if not isinstance(value, dict) or len(value) > 6:
            raise serializers.ValidationError("Unexpected answers.")
        return {str(k)[:20]: str(v)[:200] for k, v in value.items()}


def require_client(user) -> None:
    if user.account_type != AccountType.CLIENT:
        raise PermissionDenied("This is for client accounts.", code="clients_only")


class ProblemsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ProblemSerializer(many=True))
    def get(self, request):
        return Response(ProblemSerializer(request.user.problems.all()[:50], many=True).data)

    @extend_schema(request=ProblemSerializer, responses={201: ProblemSerializer})
    def post(self, request):
        require_client(request.user)
        s = ProblemSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        result = triage(s.validated_data["text"], s.validated_data.get("language", "en"))
        problem = s.save(
            client=request.user,
            suggested_practice_areas=result.practice_areas,
            district=s.validated_data.get("district") or result.district,
            source=result.source,
        )
        data = ProblemSerializer(problem).data
        data["disclaimer"] = DISCLAIMER.get(problem.language, DISCLAIMER["en"])
        return Response(data, status=status.HTTP_201_CREATED)


class ProblemDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        problem = get_object_or_404(ProblemDescription, public_id=public_id, client=request.user)
        problem.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
