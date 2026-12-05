"""Cases, case types/stages, tags, notes, timeline, saved filters, dashboard."""

import datetime as dt

from django.db import transaction
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.chambers.models import Membership
from apps.chambers.permissions import IsActiveChamberMember, IsChamberOwner, has_perm
from apps.clients.models import Client
from apps.reviews.actions import run
from apps.subscriptions import limits

from . import dashboard
from . import serializers as s
from .access import get_visible_case, require, sees_all_cases, visible_cases
from .models import Case, CaseClient, CaseNote, CaseType, SavedFilter, Stage, Tag
from .timeline import add_event

MEMBER = [IsAuthenticated, IsActiveChamberMember]

CASE_FILTERS = [
    OpenApiParameter("q", str, description="Search number, CNR, title, client, opposite party"),
    OpenApiParameter("status", str),
    OpenApiParameter("court", str),
    OpenApiParameter("case_type", int),
    OpenApiParameter("tag", str),
    OpenApiParameter("source", str),
    OpenApiParameter("stage", int),
    OpenApiParameter("member", str, description="Assigned member public_id"),
    OpenApiParameter("client", str),
    OpenApiParameter("priority", str),
    OpenApiParameter("next_from", str, description="YYYY-MM-DD"),
    OpenApiParameter("next_to", str),
    OpenApiParameter(
        "ordering", str, description="next_hearing_date, -next_hearing_date, title, -created_at"
    ),
]
ORDERINGS = {
    "next_hearing_date",
    "-next_hearing_date",
    "title",
    "-title",
    "-created_at",
    "created_at",
    "priority",
}


def _date(value: str, name: str) -> dt.date:
    try:
        return dt.date.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError({name: ["Use the date format YYYY-MM-DD."]}) from exc


def filter_cases(qs, params):
    q = params.get("q", "").strip()
    if q:
        qs = qs.filter(
            Q(title__icontains=q)
            | Q(court_case_number__icontains=q)
            | Q(cnr__icontains=q)
            | Q(internal_ref__icontains=q)
            | Q(clients__name__icontains=q)
            | Q(opposite_party__icontains=q)
        )
    simple = {
        "status": "status",
        "court": "court__code",
        "case_type": "case_type_id",
        "tag": "tags__name",
        "source": "source",
        "stage": "stage_id",
        "member": "assigned_members__public_id",
        "client": "clients__public_id",
        "priority": "priority",
    }
    for param, lookup in simple.items():
        value = params.get(param, "").strip()
        if value:
            qs = qs.filter(**{lookup: value})
    if params.get("next_from"):
        qs = qs.filter(next_hearing_date__gte=_date(params["next_from"], "next_from"))
    if params.get("next_to"):
        qs = qs.filter(next_hearing_date__lte=_date(params["next_to"], "next_to"))
    ordering = params.get("ordering", "")
    if ordering in ORDERINGS:
        qs = qs.order_by(ordering, "-created_at")
    return qs.distinct()


def _next_internal_ref(chamber) -> str:
    from apps.chambers.models import Chamber

    Chamber.objects.select_for_update().filter(pk=chamber.pk).first()
    year = timezone.localdate().year
    prefix = f"C-{year}-"
    last = (
        Case.objects.filter(chamber=chamber, internal_ref__startswith=prefix)
        .order_by("-internal_ref")
        .values_list("internal_ref", flat=True)
        .first()
    )
    number = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{number:04d}"


def _apply_relations(case: Case, data: dict, membership: Membership) -> None:
    chamber = membership.chamber
    if "tags" in data:
        tags = [
            Tag.objects.get_or_create(chamber=chamber, name=name.strip())[0]
            for name in data["tags"]
            if name.strip()
        ]
        case.tags.set(tags)
    if "clients" in data:
        CaseClient.objects.filter(case=case).delete()
        clients = {
            c.public_id: c
            for c in Client.objects.filter(
                chamber=chamber, public_id__in=[x["client"] for x in data["clients"]]
            )
        }
        CaseClient.objects.bulk_create(
            CaseClient(case=case, client=clients[x["client"]], role=x.get("role", ""))
            for x in data["clients"]
        )
        if case.billing_client_id and case.billing_client.public_id not in clients:
            case.billing_client = None
            case.save(update_fields=["billing_client"])
    if "billing_client" in data:
        bc = data["billing_client"]
        case.billing_client = Client.objects.get(chamber=chamber, public_id=bc) if bc else None
        case.save(update_fields=["billing_client"])
    elif case.billing_client_id is None and "clients" in data and data["clients"]:
        case.billing_client = Client.objects.get(chamber=chamber, public_id=data["clients"][0]["client"])
        case.save(update_fields=["billing_client"])
    if "assigned_members" in data:
        case.assigned_members.set(data["assigned_members"])


RELATION_FIELDS = ("tags", "clients", "billing_client", "assigned_members")


class CaseListCreateView(APIView):
    permission_classes = MEMBER

    @extend_schema(parameters=CASE_FILTERS, responses=s.CaseListSerializer(many=True))
    def get(self, request):
        qs = filter_cases(visible_cases(request.membership), request.query_params)
        qs = qs.select_related("court", "case_type", "stage").prefetch_related(
            "tags",
            "clients",
            Prefetch("assigned_members", queryset=Membership.objects.select_related("user")),
        )
        paginator = generics.ListAPIView.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(s.CaseListSerializer(page, many=True).data)

    @extend_schema(request=s.CaseSerializer, responses={201: s.CaseSerializer})
    @transaction.atomic
    def post(self, request):
        membership = request.membership
        require(membership, "cases.create")
        serializer = s.CaseSerializer(data=request.data, context={"membership": membership})
        if request.data.get("status", Case.Status.ACTIVE) != Case.Status.DISPOSED:
            limits.check(membership.chamber, "active_cases")
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        relations = {k: data.pop(k) for k in RELATION_FIELDS if k in data}
        case = Case.objects.create(
            chamber=membership.chamber,
            internal_ref=_next_internal_ref(membership.chamber),
            created_by=request.user,
            **data,
        )
        if case.stage_id is None:
            case.stage = case.case_type.stages.order_by("order").first()
            case.save(update_fields=["stage"])
        _apply_relations(case, relations, membership)
        if not sees_all_cases(membership):
            case.assigned_members.add(membership)  # creator must be able to see their own case
        add_event(case, "case_created", actor=request.user, title=case.title)
        audit.record("case.create", request=request, chamber=membership.chamber, obj=case)
        return Response(
            s.CaseSerializer(case, context={"membership": membership}).data, status=status.HTTP_201_CREATED
        )


class CaseDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=s.CaseSerializer)
    def get(self, request, public_id):
        case = get_visible_case(request.membership, public_id)
        data = s.CaseSerializer(case, context={"membership": request.membership}).data
        if has_perm(request.membership, "fees.view"):
            from apps.clients.ledger import case_balance

            data["balance"] = {k: str(v) for k, v in case_balance(case).items()}
        return Response(data)

    @extend_schema(request=s.CaseSerializer, responses=s.CaseSerializer)
    @transaction.atomic
    def patch(self, request, public_id):
        membership = request.membership
        case = get_visible_case(membership, public_id)
        require(membership, "cases.edit")
        before = {"status": case.status, "stage_id": case.stage_id, "outcome": case.outcome}
        serializer = s.CaseSerializer(
            case, data=request.data, partial=True, context={"membership": membership}
        )
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        relations = {k: data.pop(k) for k in RELATION_FIELDS if k in data}
        if (
            before["status"] == Case.Status.DISPOSED
            and data.get("status", before["status"]) != Case.Status.DISPOSED
        ):
            limits.check(membership.chamber, "active_cases")  # re-opening counts as an open case
        for key, value in data.items():
            setattr(case, key, value)
        case.save()
        _apply_relations(case, relations, membership)
        if case.status != before["status"]:
            add_event(
                case,
                "status_changed",
                actor=request.user,
                old=before["status"],
                new=case.status,
                outcome=case.outcome,
                occurred_on=case.disposal_date if case.status == Case.Status.DISPOSED else None,
            )
        if case.stage_id != before["stage_id"] and case.stage_id:
            add_event(
                case,
                "stage_changed",
                actor=request.user,
                stage_en=case.stage.name_en,
                stage_mr=case.stage.name_mr,
            )
        changed = sorted(set(request.data.keys()) & set(s.CaseSerializer.Meta.fields))
        audit.record(
            "case.update", request=request, chamber=membership.chamber, obj=case, metadata={"fields": changed}
        )
        return Response(s.CaseSerializer(case, context={"membership": membership}).data)


class CaseTimelineView(generics.ListAPIView):
    permission_classes = MEMBER
    serializer_class = s.TimelineEventSerializer

    def get_queryset(self):
        case = get_visible_case(self.request.membership, self.kwargs["public_id"])
        qs = case.timeline.select_related("actor")
        if not has_perm(self.request.membership, "fees.view"):
            qs = qs.exclude(
                kind__in=[
                    "payment_recorded",
                    "payment_voided",
                    "expense_recorded",
                    "expense_voided",
                    "payment_reminder_sent",
                ]
            )
        return qs


class CaseNoteListCreateView(generics.ListCreateAPIView):
    permission_classes = MEMBER
    serializer_class = s.CaseNoteSerializer
    pagination_class = None

    def get_case(self):
        return get_visible_case(self.request.membership, self.kwargs["public_id"])

    def get_queryset(self):
        return self.get_case().notes.select_related("author", "hearing")

    @extend_schema(request=s.CaseNoteSerializer, responses={201: s.CaseNoteSerializer, 202: None})
    def post(self, request, public_id):
        return run(request, "note.create", public_id, request.data)


class CaseNoteDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=s.CaseNoteSerializer, responses=s.CaseNoteSerializer)
    def patch(self, request, public_id):
        note = get_object_or_404(
            CaseNote.objects.filter(case__in=visible_cases(request.membership)), public_id=public_id
        )
        if note.author_id != request.user.id:
            raise PermissionDenied("Only the author can edit a note.", code="not_author")
        serializer = s.CaseNoteSerializer(note, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        audit.record("case_note.update", request=request, chamber=note.chamber, obj=note)
        return Response(serializer.data)


class CaseTypeListCreateView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=s.CaseTypeSerializer(many=True))
    def get(self, request):
        return Response(s.CaseTypeSerializer(s.case_types_for(request.membership.chamber), many=True).data)

    @extend_schema(request=s.CaseTypeSerializer, responses={201: s.CaseTypeSerializer})
    @transaction.atomic
    def post(self, request):
        if not request.membership.is_owner:
            raise PermissionDenied("Only the senior advocate can configure case types.")
        serializer = s.CaseTypeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        from django.utils.text import slugify

        base = slugify(data["name_en"])[:50] or "type"
        code, n = base, 1
        while CaseType.objects.filter(chamber=request.membership.chamber, code=code).exists():
            n += 1
            code = f"{base}-{n}"
        ct = CaseType.objects.create(
            chamber=request.membership.chamber,
            code=code,
            name_en=data["name_en"],
            name_mr=data["name_mr"],
            category=data["category"],
        )
        Stage.objects.bulk_create(
            Stage(case_type=ct, order=i, name_en=st["name_en"].strip(), name_mr=st["name_mr"].strip())
            for i, st in enumerate(data["stages"], 1)
        )
        audit.record("case_type.create", request=request, chamber=request.membership.chamber, obj=ct)
        return Response(s.CaseTypeSerializer(ct).data, status=status.HTTP_201_CREATED)


class CaseTypeDetailView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(request=s.CaseTypeSerializer, responses=s.CaseTypeSerializer)
    @transaction.atomic
    def patch(self, request, pk):
        ct = get_object_or_404(
            CaseType, pk=pk, chamber=request.membership.chamber
        )  # system types are read-only
        serializer = s.CaseTypeSerializer(ct, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        for field in ("name_en", "name_mr", "category", "is_active"):
            if field in data:
                setattr(ct, field, data[field])
        ct.save()
        if "stages" in data:
            existing = {st.id: st for st in ct.stages.all()}
            keep = []
            for order, item in enumerate(data["stages"], 1):
                stage = existing.get(item.get("id")) if item.get("id") else None
                if stage is None:
                    stage = Stage(case_type=ct)
                stage.order, stage.name_en, stage.name_mr = (
                    order,
                    item["name_en"].strip(),
                    item["name_mr"].strip(),
                )
                stage.save()
                keep.append(stage.id)
            removed = [st for sid, st in existing.items() if sid not in keep]
            for st in removed:
                if Case.objects.filter(stage=st).exists() or st.hearing_set.exists():
                    raise ValidationError(
                        {"stages": [f'"{st.name_en}" is used by cases and cannot be removed.']},
                        code="stage_in_use",
                    )
                st.delete()
        audit.record("case_type.update", request=request, chamber=request.membership.chamber, obj=ct)
        return Response(s.CaseTypeSerializer(ct).data)


class TagListView(generics.ListAPIView):
    permission_classes = MEMBER
    serializer_class = s.TagSerializer
    pagination_class = None

    def get_queryset(self):
        return Tag.objects.filter(chamber=self.request.membership.chamber)


class SavedFilterListCreateView(generics.ListCreateAPIView):
    permission_classes = MEMBER
    serializer_class = s.SavedFilterSerializer
    pagination_class = None

    def get_queryset(self):
        return SavedFilter.objects.filter(chamber=self.request.membership.chamber, user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(chamber=self.request.membership.chamber, user=self.request.user)


class SavedFilterDeleteView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        get_object_or_404(
            SavedFilter, public_id=public_id, user=request.user, chamber=request.membership.chamber
        ).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DashboardView(APIView):
    permission_classes = MEMBER

    @extend_schema(
        parameters=[
            OpenApiParameter("from", str),
            OpenApiParameter("to", str),
            OpenApiParameter("court", str),
            OpenApiParameter("case_type", int),
            OpenApiParameter("member", str),
        ],
        responses={200: None},
    )
    def get(self, request):
        params = request.query_params
        today = timezone.localdate()
        start = _date(params["from"], "from") if params.get("from") else today.replace(day=1)
        end = _date(params["to"], "to") if params.get("to") else today
        if end < start:
            raise ValidationError({"to": ["The end date is before the start date."]})
        cases = visible_cases(request.membership)
        if params.get("court"):
            cases = cases.filter(court__code=params["court"])
        if params.get("case_type"):
            cases = cases.filter(case_type_id=params["case_type"])
        if params.get("member"):
            cases = cases.filter(assigned_members__public_id=params["member"])
        return Response(
            dashboard.build(
                request.membership, cases.distinct(), start, end, today, member=params.get("member")
            )
        )
