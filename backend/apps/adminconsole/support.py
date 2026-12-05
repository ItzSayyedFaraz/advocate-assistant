"""Support: tickets (any signed-in user), support-access grants (chamber owner) and the read-only
view of a chamber's cases that a grant opens for platform admins (D-133).

A grant lets platform admins see the chamber's **case list and case details** (title, numbers,
court, type, stage, status, hearing dates) for a limited time - never documents, notes, client
contact details, fees or chat. Every look is written to the chamber's own audit log (the owner
sees it on the Audit page) and the owner is told when support first uses the grant.
"""

from __future__ import annotations

import datetime as dt

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import AccountType, User
from apps.audit import service as audit
from apps.chambers.permissions import IsChamberOwner, current_membership
from apps.notifications.service import notify

from .access import IsPlatformAdmin
from .models import SupportAccessGrant, SupportTicket, TicketMessage
from .views import grant_json, ticket_json

ADMIN = [IsAuthenticated, IsPlatformAdmin]


# ------------------------------------------------------------------------------- tickets (user)


class TicketCreateSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=SupportTicket.Category.values)
    subject = serializers.CharField(min_length=5, max_length=200)
    body = serializers.CharField(min_length=10, max_length=5000)


def _admins():
    return User.objects.filter(account_type=AccountType.ADMIN, is_staff=True, is_active=True)


class MyTicketsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(operation_id="support_tickets", responses={200: None})
    def get(self, request):
        qs = SupportTicket.objects.filter(user=request.user).select_related("user", "chamber", "assignee")[
            :100
        ]
        return Response([ticket_json(t) for t in qs])

    @extend_schema(request=TicketCreateSerializer, responses={201: None})
    @transaction.atomic
    def post(self, request):
        ser = TicketCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        if (
            SupportTicket.objects.filter(
                user=request.user, created_at__gte=timezone.now() - dt.timedelta(hours=1)
            ).count()
            >= 5
        ):
            raise ValidationError(
                {"non_field_errors": ["Please wait before opening more tickets."]}, code="too_many"
            )
        m = current_membership(request.user)
        t = SupportTicket.objects.create(
            user=request.user,
            chamber=m.chamber if m else None,
            category=d["category"],
            subject=d["subject"].strip(),
        )
        TicketMessage.objects.create(ticket=t, author=request.user, body=d["body"].strip())
        for admin in _admins():
            notify(user=admin, chamber=None, kind="support.new_ticket", title=f"New support ticket: {t.subject[:120]}",
                   body="", link=f"/app/admin/tickets/{t.public_id}", dedupe_key=f"ticket:{t.pk}:new:{admin.pk}")  # fmt: skip
        audit.record("support.ticket_create", request=request, obj=t, metadata={"category": t.category})
        return Response(ticket_json(t, detail=True), status=status.HTTP_201_CREATED)


class MyTicketDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get(self, request, public_id):
        return get_object_or_404(SupportTicket, public_id=public_id, user=request.user)

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        return Response(ticket_json(self._get(request, public_id), detail=True))

    @extend_schema(request=None, responses={200: None})
    @transaction.atomic
    def post(self, request, public_id):
        """Reply (re-opens a closed ticket) or close it."""
        t = self._get(request, public_id)
        if request.data.get("close"):
            t.status = SupportTicket.Status.CLOSED
        else:
            body = str(request.data.get("body") or "").strip()
            if len(body) < 2:
                raise ValidationError({"body": ["Write your reply."]})
            TicketMessage.objects.create(ticket=t, author=request.user, body=body[:5000])
            t.status = SupportTicket.Status.OPEN
            if t.assignee_id:
                notify(user=t.assignee, chamber=None, kind="support.user_reply", title=f"Reply on ticket: {t.subject[:120]}",
                       body="", link=f"/app/admin/tickets/{t.public_id}",
                       dedupe_key=f"ticket:{t.pk}:user:{t.messages.count()}")  # fmt: skip
        t.last_activity_at = timezone.now()
        t.save()
        return Response(ticket_json(t, detail=True))


# ------------------------------------------------------------------------------- grants (owner)


class GrantSerializer(serializers.Serializer):
    hours = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True)
    ticket = serializers.UUIDField(required=False, allow_null=True)


class ChamberGrantsView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(operation_id="chamber_support_access", responses={200: None})
    def get(self, request):
        chamber = request.membership.chamber
        qs = SupportAccessGrant.objects.filter(chamber=chamber).select_related(
            "chamber", "granted_by", "ticket"
        )[:50]
        return Response(
            {"max_hours": settings.SUPPORT_ACCESS_MAX_HOURS, "grants": [grant_json(g) for g in qs]}
        )

    @extend_schema(request=GrantSerializer, responses={201: None})
    def post(self, request):
        ser = GrantSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        if d["hours"] > settings.SUPPORT_ACCESS_MAX_HOURS:
            raise ValidationError({"hours": [f"At most {settings.SUPPORT_ACCESS_MAX_HOURS} hours."]})
        chamber = request.membership.chamber
        ticket = None
        if d.get("ticket"):
            ticket = SupportTicket.objects.filter(public_id=d["ticket"], user=request.user).first()
            if ticket is None:
                raise ValidationError({"ticket": ["Choose one of your tickets."]})
        g = SupportAccessGrant.objects.create(
            chamber=chamber, granted_by=request.user, ticket=ticket, reason=d.get("reason", "").strip(),
            expires_at=timezone.now() + dt.timedelta(hours=d["hours"]),
        )  # fmt: skip
        audit.record("support.grant", request=request, chamber=chamber, obj=g, metadata={"hours": d["hours"]})
        for admin in _admins():
            notify(user=admin, chamber=None, kind="support.grant", title=f"Support access granted: {chamber.name}",
                   body=f"Until {timezone.localtime(g.expires_at):%d-%m-%Y %H:%M}.", link="/app/admin/support",
                   dedupe_key=f"grant:{g.pk}:{admin.pk}")  # fmt: skip
        return Response(grant_json(g), status=status.HTTP_201_CREATED)


class ChamberGrantRevokeView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(request=None, responses={200: None})
    def post(self, request, public_id):
        g = get_object_or_404(SupportAccessGrant, public_id=public_id, chamber=request.membership.chamber)
        if g.revoked_at is None:
            g.revoked_at, g.revoked_by = timezone.now(), request.user
            g.save(update_fields=["revoked_at", "revoked_by", "updated_at"])
            audit.record("support.revoke", request=request, chamber=g.chamber, obj=g)
        return Response(grant_json(g))


# ------------------------------------------------------------------------------- admin read-only view


def active_grant(request, public_id) -> SupportAccessGrant:
    g = SupportAccessGrant.objects.select_related("chamber__owner").filter(public_id=public_id).first()
    if g is None or not g.is_active():
        raise NotFound("This support access has ended or was revoked.", code="grant_inactive")
    return g


def _used(request, g: SupportAccessGrant, what: str, obj=None) -> None:
    """Every look is logged in the chamber's own audit log; the owner is told on first use."""
    SupportAccessGrant.objects.filter(pk=g.pk).update(uses=F("uses") + 1)
    if g.first_used_at is None:
        SupportAccessGrant.objects.filter(pk=g.pk, first_used_at__isnull=True).update(
            first_used_at=timezone.now()
        )
        notify(
            user=g.chamber.owner, chamber=g.chamber, kind="support.used",
            title="Platform support is looking at your cases",
            body=f"{request.user.full_name} opened your chamber with the support access you granted. "
                 "Every look is in your Audit page; you can revoke access in Settings.",
            link="/app/audit", dedupe_key=f"grant:{g.pk}:used", email=True,
        )  # fmt: skip
    audit.record(f"support.view_{what}", request=request, chamber=g.chamber, obj=obj or g,
                 metadata={"grant": str(g.public_id)})  # fmt: skip


def support_case_json(c, detail: bool = False) -> dict:
    data = {
        "public_id": str(c.public_id), "internal_ref": c.internal_ref, "title": c.title,
        "court_case_number": c.court_case_number, "cnr": c.cnr,
        "court": c.court.name_en if c.court_id else c.court_other, "case_type": c.case_type.name_en,
        "stage": c.stage.name_en if c.stage_id else "", "status": c.status, "priority": c.priority,
        "created_at": c.created_at.isoformat(),
    }  # fmt: skip
    if detail:
        data["hearings"] = [
            {"hearing_date": h.hearing_date.isoformat(), "purpose": h.purpose,
             "next_date": h.next_date.isoformat() if h.next_date else None}
            for h in c.hearings.order_by("-hearing_date")[:50]
        ]  # fmt: skip
        data["document_count"] = c.documents.count()
    return data


class SupportCasesView(APIView):
    permission_classes = ADMIN

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        from apps.cases.models import Case

        g = active_grant(request, public_id)
        _used(request, g, "cases")
        qs = (
            Case.objects.filter(chamber=g.chamber)
            .select_related("court", "case_type", "stage")
            .order_by("-created_at")
        )
        return Response({"grant": grant_json(g), "cases": [support_case_json(c) for c in qs[:200]]})


class SupportCaseDetailView(APIView):
    permission_classes = ADMIN

    @extend_schema(responses={200: None})
    def get(self, request, public_id, case_id):
        from apps.cases.models import Case

        g = active_grant(request, public_id)
        c = get_object_or_404(Case.objects.select_related("court", "case_type", "stage"), chamber=g.chamber,
                              public_id=case_id)  # fmt: skip
        _used(request, g, "case", c)
        return Response({"grant": grant_json(g), "case": support_case_json(c, detail=True)})
