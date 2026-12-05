"""Admin console API (B9). Platform admins only (access.IsPlatformAdmin) - every view checks on
the server. Admins see accounts, chambers, plans and platform jobs, but **no case files**: a
chamber's cases can be read only through a support-access grant the owner gave (support.py).
Every change is written to the audit log."""

from __future__ import annotations

import datetime as dt

from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User, VerificationRequest
from apps.accounts.verification import decide_verification
from apps.audit import service as audit
from apps.audit.models import AuditEvent
from apps.chambers.models import Chamber, Membership
from apps.core.adapters import email as email_adapter
from apps.notifications.models import DeliveryLog, EmailTemplate
from apps.notifications.service import notify
from apps.subscriptions import limits
from apps.subscriptions.models import LIMIT_KEYS, BillingSettings, PaymentEvent, Plan, Subscription
from apps.subscriptions.views import plan_json, sub_json

from .access import IsPlatformAdmin
from .models import SupportAccessGrant, SupportTicket, TicketMessage

ADMIN = [IsAuthenticated, IsPlatformAdmin]
JSON_BODY = {"application/json": {"type": "object"}}


class Pages(PageNumberPagination):
    page_size = 25


def _reason(data, field="reason", lo=5) -> str:
    value = str(data.get(field) or "").strip()
    if len(value) < lo:
        raise ValidationError({field: [f"Write a reason (at least {lo} characters)."]})
    return value[:500]


def person(u: User | None) -> dict | None:
    if u is None:
        return None
    return {
        "public_id": str(u.public_id),
        "full_name": u.full_name,
        "email": u.email,
        "account_type": u.account_type,
    }


def _date(value) -> str | None:
    return value.isoformat() if value else None


# ------------------------------------------------------------------------------------ overview


class OverviewView(APIView):
    permission_classes = ADMIN

    @extend_schema(operation_id="admin_overview", responses={200: None})
    def get(self, request):
        from apps.forum.models import Report

        since = timezone.now() - dt.timedelta(days=1)
        users = dict(User.objects.filter(is_active=True).values_list("account_type").annotate(n=Count("id")))
        subs = dict(
            Subscription.objects.filter(status__in=Subscription.LIVE)
            .values_list("plan__code")
            .annotate(n=Count("id"))
        )
        return Response({
            "users": users, "chambers": Chamber.objects.count(), "live_subscriptions": subs,
            "pending_verifications": VerificationRequest.objects.filter(status="pending").count(),
            "open_tickets": SupportTicket.objects.exclude(status=SupportTicket.Status.CLOSED).count(),
            "open_reports": Report.objects.filter(state="open").count(),
            "active_support_grants": SupportAccessGrant.objects.filter(
                revoked_at__isnull=True, expires_at__gt=timezone.now()).count(),
            "payment_errors_24h": PaymentEvent.objects.filter(
                received_at__gte=since, result__in=["error", "rejected"]).count(),
            "shared_feedback_new": _feedback_qs().filter(review="new").count(),
        })  # fmt: skip


# -------------------------------------------------------------------------------- verification


def verification_json(v: VerificationRequest) -> dict:
    p = v.profile
    return {
        "public_id": str(v.public_id), "status": v.status, "created_at": v.created_at.isoformat(),
        "advocate": person(p.user), "enrolment_number": v.enrolment_number,
        "enrolment_date": _date(v.enrolment_date), "state_bar_council": p.state_bar_council,
        "profile_matches": (p.enrolment_number, p.enrolment_date) == (v.enrolment_number, v.enrolment_date),
        "certificate_url": f"/api/v1/advocate-profile/verification/{v.public_id}/certificate/",
        "certificate_mime": v.certificate_mime, "reviewed_by": person(v.reviewed_by),
        "reviewed_at": _date(v.reviewed_at), "reason": v.reason,
    }  # fmt: skip


class VerificationListView(APIView):
    permission_classes = ADMIN

    @extend_schema(operation_id="admin_verifications", parameters=[OpenApiParameter("status", str)],
                   responses={200: None})  # fmt: skip
    def get(self, request):
        qs = VerificationRequest.objects.select_related("profile__user", "reviewed_by")
        st = request.query_params.get("status", "pending")
        if st != "all":
            qs = qs.filter(status=st)
        pager = Pages()
        page = pager.paginate_queryset(
            qs.order_by("created_at" if st == "pending" else "-created_at"), request, self
        )
        return pager.get_paginated_response([verification_json(v) for v in page])


class VerificationDecideView(APIView):
    permission_classes = ADMIN

    @extend_schema(request=JSON_BODY, responses={200: None})
    @transaction.atomic
    def post(self, request, public_id):
        vr = get_object_or_404(
            VerificationRequest.objects.select_for_update().select_related("profile__user"),
            public_id=public_id,
        )
        if vr.status != VerificationRequest.Status.PENDING:
            raise ValidationError({"non_field_errors": ["This request was already decided."]}, code="decided")
        decision = request.data.get("decision")
        if decision not in ("approve", "reject"):
            raise ValidationError({"decision": ["Choose approve or reject."]})
        approve = decision == "approve"
        reason = str(request.data.get("reason") or "").strip()[:500]
        if not approve and len(reason) < 5:
            raise ValidationError(
                {"reason": ["Write the reason the advocate will see (at least 5 characters)."]}
            )
        decide_verification(vr, approve=approve, reviewer=request.user, reason=reason, request=request)
        vr.refresh_from_db()
        verified = vr.profile.verification_status == "verified"
        notify(
            user=vr.profile.user, chamber=None, kind="verification.decided",
            title="Your advocate verification was approved" if verified else "Your advocate verification was not approved",
            body=reason or ("Your profile now shows 'Verified by platform'." if verified else
                            "The enrolment details changed after you applied; please apply again."),
            link="/app/advocate-profile", dedupe_key=f"verification:{vr.pk}:{vr.status}", email=True,
        )  # fmt: skip
        return Response(verification_json(vr))


# ------------------------------------------------------------------------------------ users


def user_json(u: User, detail: bool = False) -> dict:
    data = {
        **person(u), "is_active": u.is_active, "date_joined": u.date_joined.isoformat(),
        "last_login": _date(u.last_login), "email_verified": u.is_email_verified, "totp_enabled": u.totp_enabled,
    }  # fmt: skip
    if detail:
        m = Membership.objects.select_related("chamber").filter(user=u).exclude(status="removed").first()
        p = getattr(u, "advocate_profile", None)
        data["membership"] = (
            {"chamber": {"public_id": str(m.chamber.public_id), "name": m.chamber.name}, "role": m.role, "status": m.status}
            if m else None
        )  # fmt: skip
        data["verification_status"] = p.verification_status if p else None
        data["is_superuser"] = u.is_superuser
    return data


class UserListView(APIView):
    permission_classes = ADMIN

    @extend_schema(operation_id="admin_users", parameters=[OpenApiParameter(p, str) for p in ("q", "type", "active")],
                   responses={200: None})  # fmt: skip
    def get(self, request):
        p, qs = request.query_params, User.objects.all().order_by("-date_joined")
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(email__icontains=q) | Q(full_name__icontains=q))
        if p.get("type"):
            qs = qs.filter(account_type=p["type"])
        if p.get("active") in ("true", "false"):
            qs = qs.filter(is_active=p["active"] == "true")
        pager = Pages()
        page = pager.paginate_queryset(qs, request, self)
        return pager.get_paginated_response([user_json(u) for u in page])


class UserDetailView(APIView):
    permission_classes = ADMIN

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        return Response(user_json(get_object_or_404(User, public_id=public_id), detail=True))


class UserActiveView(APIView):
    """Deactivate (cannot log in; all sessions end) or reactivate an account, with a reason."""

    permission_classes = ADMIN

    @extend_schema(request=JSON_BODY, responses={200: None})
    def post(self, request, public_id):
        u = get_object_or_404(User, public_id=public_id)
        if u.pk == request.user.pk:
            raise ValidationError(
                {"non_field_errors": ["You cannot change your own account here."]}, code="self"
            )
        active = bool(request.data.get("active"))
        reason = _reason(request.data)
        if u.is_active != active:
            u.is_active = active
            if not active:
                u.session_epoch += 1  # logs the person out everywhere
            u.save(update_fields=["is_active", "session_epoch"])
            audit.record(
                "admin.user_active", request=request, obj=u, metadata={"active": active, "reason": reason}
            )
        return Response(user_json(u, detail=True))


# ------------------------------------------------------------------------------------ chambers


class ChamberListView(APIView):
    permission_classes = ADMIN

    @extend_schema(
        operation_id="admin_chambers", parameters=[OpenApiParameter("q", str)], responses={200: None}
    )
    def get(self, request):
        qs = (
            Chamber.objects.select_related("owner")
            .annotate(members=Count("memberships", filter=~Q(memberships__status="removed")))
            .order_by("-created_at")
        )
        if q := request.query_params.get("q", "").strip():
            qs = qs.filter(Q(name__icontains=q) | Q(owner__email__icontains=q))
        pager = Pages()
        page = pager.paginate_queryset(qs, request, self)
        rows = []
        for c in page:
            base = limits.live(c, Plan.Kind.BASE)
            rows.append({"public_id": str(c.public_id), "name": c.name, "owner": person(c.owner), "members": c.members,
                         "plan": base.plan.name_en if base else "Free", "created_at": c.created_at.isoformat()})  # fmt: skip
        return pager.get_paginated_response(rows)


class ChamberDetailView(APIView):
    """Account-level facts only: members, plan, usage numbers, support grants. No case data."""

    permission_classes = ADMIN

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        c = get_object_or_404(Chamber.objects.select_related("owner"), public_id=public_id)
        members = Membership.objects.select_related("user").filter(chamber=c).exclude(status="removed")
        return Response({
            "public_id": str(c.public_id), "name": c.name, "city": c.city, "owner": person(c.owner),
            "created_at": c.created_at.isoformat(),
            "members": [{"user": person(m.user), "role": m.role, "status": m.status} for m in members],
            "subscriptions": [sub_json(s) for s in Subscription.objects.select_related("plan").filter(chamber=c)[:20]],
            "limits": limits.limits_for(c), "usage": limits.usage_for(c),
            "support_grants": [grant_json(g) for g in c.support_grants.select_related("granted_by")[:20]],
        })  # fmt: skip


# ------------------------------------------------------------------------------------ plans & billing


class PlanSerializer(serializers.Serializer):
    code = serializers.SlugField(max_length=30, required=False)
    kind = serializers.ChoiceField(choices=Plan.Kind.values, required=False)
    name_en = serializers.CharField(max_length=80, required=False)
    name_mr = serializers.CharField(max_length=80, required=False)
    description_en = serializers.CharField(max_length=300, required=False, allow_blank=True)
    description_mr = serializers.CharField(max_length=300, required=False, allow_blank=True)
    price_monthly = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False)
    price_yearly = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False)
    gst_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=28, required=False
    )
    limits = serializers.DictField(required=False)
    is_active = serializers.BooleanField(required=False)
    sort_order = serializers.IntegerField(min_value=0, max_value=1000, required=False)
    provider_plan_monthly = serializers.CharField(max_length=60, required=False, allow_blank=True)
    provider_plan_yearly = serializers.CharField(max_length=60, required=False, allow_blank=True)

    def validate_limits(self, value: dict) -> dict:
        out = {}
        for k, v in value.items():
            if k not in LIMIT_KEYS:
                raise serializers.ValidationError(f"Unknown limit {k}.")
            if v in (None, ""):
                out[k] = None
                continue
            try:
                n = int(v)
            except (TypeError, ValueError) as exc:
                raise serializers.ValidationError(f"{k} must be a whole number or empty (no limit).") from exc
            if n < 0:
                raise serializers.ValidationError(f"{k} cannot be negative.")
            out[k] = n
        return out


def admin_plan_json(p: Plan) -> dict:
    return {**plan_json(p), "is_active": p.is_active, "sort_order": p.sort_order,
            "provider_plan_monthly": p.provider_plan_monthly, "provider_plan_yearly": p.provider_plan_yearly,
            "subscribers": p.subscriptions.filter(status__in=Subscription.LIVE).count()}  # fmt: skip


class PlanListView(APIView):
    permission_classes = ADMIN

    @extend_schema(operation_id="admin_plans", responses={200: None})
    def get(self, request):
        return Response([admin_plan_json(p) for p in Plan.objects.all()])

    @extend_schema(request=PlanSerializer, responses={201: None})
    def post(self, request):
        ser = PlanSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = dict(ser.validated_data)
        for f in ("code", "name_en", "name_mr"):
            if not d.get(f):
                raise ValidationError({f: ["Required."]})
        if Plan.objects.filter(code=d["code"]).exists():
            raise ValidationError({"code": ["A plan with this code exists."]})
        p = Plan.objects.create(**d, updated_by=request.user)
        audit.record("admin.plan_create", request=request, obj=p, metadata={"code": p.code})
        return Response(admin_plan_json(p), status=status.HTTP_201_CREATED)


class PlanDetailView(APIView):
    permission_classes = ADMIN

    @extend_schema(request=PlanSerializer, responses={200: None})
    def patch(self, request, code):
        p = get_object_or_404(Plan, code=code)
        ser = PlanSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        d = dict(ser.validated_data)
        d.pop("code", None)
        d.pop("kind", None)  # the kind decides how limits combine; fixed once created
        if p.code == "free":
            if d.get("is_active") is False:
                raise ValidationError({"is_active": ["The Free plan is always available."]})
            if d.get("price_monthly") or d.get("price_yearly"):
                raise ValidationError({"price_monthly": ["The Free plan has no price."]})
        before = {k: str(getattr(p, k)) for k in d}
        for k, v in d.items():
            setattr(p, k, v)
        p.updated_by = request.user
        p.save()
        audit.record("admin.plan_update", request=request, obj=p,
                     metadata={"code": p.code, "fields": sorted(d), "before": before})  # fmt: skip
        return Response(admin_plan_json(p))


class BillingSettingsSerializer(serializers.Serializer):
    legal_name = serializers.CharField(max_length=200, allow_blank=True)
    gstin = serializers.CharField(max_length=15, allow_blank=True)
    address = serializers.CharField(max_length=500, allow_blank=True)
    state = serializers.CharField(max_length=60)
    sac_code = serializers.CharField(max_length=10, allow_blank=True)
    invoice_prefix = serializers.RegexField(r"^[A-Z0-9]{1,10}$")

    def validate_gstin(self, value):
        from apps.subscriptions.models import gstin_validator

        value = value.strip().upper()
        if value:
            try:
                gstin_validator(value)
            except Exception as exc:
                raise serializers.ValidationError("Enter a valid 15-character GSTIN.") from exc
        return value


def billing_settings_json(b: BillingSettings) -> dict:
    return {"legal_name": b.legal_name, "gstin": b.gstin, "address": b.address, "state": b.state,
            "sac_code": b.sac_code, "invoice_prefix": b.invoice_prefix, "tax_invoice_ready": b.is_tax_invoice_ready}  # fmt: skip


class BillingSettingsView(APIView):
    permission_classes = ADMIN

    @extend_schema(responses={200: None})
    def get(self, request):
        from django.conf import settings

        from apps.subscriptions import providers

        data = billing_settings_json(BillingSettings.current())
        data["provider"] = providers.name()
        data["provider_keys_set"] = bool(settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET)
        data["webhook_secret_set"] = bool(settings.RAZORPAY_WEBHOOK_SECRET)
        data["test_keys"] = (
            settings.RAZORPAY_KEY_ID.startswith("rzp_test_") if settings.RAZORPAY_KEY_ID else None
        )
        return Response(data)

    @extend_schema(request=BillingSettingsSerializer, responses={200: None})
    def put(self, request):
        ser = BillingSettingsSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        b = BillingSettings.current()
        for k, v in ser.validated_data.items():
            setattr(b, k, v)
        b.updated_by = request.user
        b.save()
        audit.record(
            "admin.billing_settings", request=request, metadata={"fields": sorted(ser.validated_data)}
        )
        return Response(billing_settings_json(b))


class PaymentEventsView(APIView):
    permission_classes = ADMIN

    @extend_schema(operation_id="admin_payment_events", responses={200: None})
    def get(self, request):
        qs = PaymentEvent.objects.select_related("subscription__chamber", "subscription__plan")
        if r := request.query_params.get("result"):
            qs = qs.filter(result=r)
        pager = Pages()
        page = pager.paginate_queryset(qs, request, self)
        return pager.get_paginated_response([{
            "event_id": e.event_id, "event_type": e.event_type, "result": e.result, "message": e.message,
            "signature_valid": e.signature_valid, "received_at": e.received_at.isoformat(),
            "chamber": e.subscription.chamber.name if e.subscription_id else None,
            "plan": e.subscription.plan.code if e.subscription_id else None,
        } for e in page])  # fmt: skip


# ------------------------------------------------------------------------------------ tickets


def ticket_json(t: SupportTicket, detail: bool = False) -> dict:
    data = {
        "public_id": str(t.public_id), "subject": t.subject, "category": t.category, "status": t.status,
        "user": person(t.user), "chamber": t.chamber.name if t.chamber_id else None,
        "assignee": person(t.assignee), "created_at": t.created_at.isoformat(),
        "last_activity_at": t.last_activity_at.isoformat(),
    }  # fmt: skip
    if detail:
        data["messages"] = [
            {"author": m.author.full_name, "from_support": m.from_support, "body": m.body,
             "created_at": m.created_at.isoformat()}
            for m in t.messages.select_related("author")
        ]  # fmt: skip
        data["grants"] = [grant_json(g) for g in t.grants.all()]
    return data


class TicketListView(APIView):
    permission_classes = ADMIN

    @extend_schema(operation_id="admin_tickets", parameters=[OpenApiParameter("status", str), OpenApiParameter("mine", str)],
                   responses={200: None})  # fmt: skip
    def get(self, request):
        qs = SupportTicket.objects.select_related("user", "chamber", "assignee")
        st = request.query_params.get("status", "open")
        if st == "open":
            qs = qs.exclude(status=SupportTicket.Status.CLOSED)
        elif st != "all":
            qs = qs.filter(status=st)
        if request.query_params.get("mine") == "1":
            qs = qs.filter(assignee=request.user)
        pager = Pages()
        page = pager.paginate_queryset(qs, request, self)
        return pager.get_paginated_response([ticket_json(t) for t in page])


class TicketDetailView(APIView):
    permission_classes = ADMIN

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        return Response(ticket_json(get_object_or_404(SupportTicket, public_id=public_id), detail=True))

    @extend_schema(request=JSON_BODY, responses={200: None})
    @transaction.atomic
    def post(self, request, public_id):
        """Reply and/or change status / assignee."""
        t = get_object_or_404(SupportTicket.objects.select_for_update(), public_id=public_id)
        body = str(request.data.get("body") or "").strip()
        new_status = request.data.get("status")
        if new_status and new_status not in SupportTicket.Status.values:
            raise ValidationError({"status": ["Unknown status."]})
        if request.data.get("assign_to_me"):
            t.assignee = request.user
        if body:
            TicketMessage.objects.create(ticket=t, author=request.user, from_support=True, body=body[:5000])
            t.status = new_status or SupportTicket.Status.WAITING
            notify(
                user=t.user, chamber=None, kind="support.reply", title=f"Support replied: {t.subject[:120]}",
                body="Open the ticket to read the reply.", link=f"/app/support/{t.public_id}",
                dedupe_key=f"ticket:{t.pk}:reply:{t.messages.count()}", email=True,
            )  # fmt: skip
        elif new_status:
            t.status = new_status
        t.last_activity_at = timezone.now()
        t.save()
        audit.record("admin.ticket_update", request=request, obj=t,
                     metadata={"status": t.status, "replied": bool(body)})  # fmt: skip
        return Response(ticket_json(t, detail=True))


# ------------------------------------------------------------------------------------ templates


class TemplateReviewListView(APIView):
    """Built-in drafting templates (the platform's library), for platform review."""

    permission_classes = ADMIN

    @extend_schema(operation_id="admin_templates", responses={200: None})
    def get(self, request):
        from apps.drafting.models import Template

        rows = Template.objects.filter(chamber__isnull=True).select_related("platform_reviewed_by")
        return Response([{
            "public_id": str(t.public_id), "code": t.code, "title": t.title, "category": t.category,
            "language": t.language, "is_active": t.is_active, "platform_review": t.platform_review,
            "platform_review_note": t.platform_review_note, "platform_reviewed_at": _date(t.platform_reviewed_at),
            "platform_reviewed_by": t.platform_reviewed_by.full_name if t.platform_reviewed_by_id else "",
            "body": t.body,
        } for t in rows])  # fmt: skip


class TemplateReviewView(APIView):
    permission_classes = ADMIN

    @extend_schema(request=JSON_BODY, responses={200: None})
    def post(self, request, public_id):
        from apps.drafting.models import Template

        t = get_object_or_404(Template, public_id=public_id, chamber__isnull=True)
        review = request.data.get("review")
        if review not in ("reviewed", "needs_changes"):
            raise ValidationError({"review": ["Choose reviewed or needs changes."]})
        note = str(request.data.get("note") or "").strip()[:500]
        if review == "needs_changes" and len(note) < 5:
            raise ValidationError({"note": ["Say what needs to change."]})
        t.platform_review, t.platform_review_note = review, note
        t.platform_reviewed_by, t.platform_reviewed_at = request.user, timezone.now()
        if "is_active" in request.data:
            t.is_active = bool(request.data["is_active"])
        t.save()
        audit.record("admin.template_review", request=request, obj=t,
                     metadata={"review": review, "active": t.is_active})  # fmt: skip
        return Response(
            {"public_id": str(t.public_id), "platform_review": t.platform_review, "is_active": t.is_active}
        )


class EmailTemplateListView(APIView):
    permission_classes = ADMIN

    @extend_schema(operation_id="admin_email_templates", responses={200: None})
    def get(self, request):
        overrides = {(o.key, o.language): o for o in EmailTemplate.objects.all()}
        rows = []
        for key, variants in email_adapter.TEMPLATES.items():
            for lang, (subject, body) in variants.items():
                o = overrides.get((key, lang))
                rows.append({
                    "key": key, "language": lang, "placeholders": sorted(email_adapter.placeholders(key)),
                    "default_subject": subject, "default_body": body, "custom": o is not None,
                    "subject": o.subject if o else subject, "body": o.body if o else body,
                    "updated_at": _date(o.updated_at) if o else None,
                })  # fmt: skip
        return Response(rows)


class EmailTemplateDetailView(APIView):
    permission_classes = ADMIN

    def _key(self, key, language):
        if key not in email_adapter.TEMPLATES or language not in email_adapter.TEMPLATES[key]:
            raise ValidationError({"key": ["Unknown email."]})

    @extend_schema(request=JSON_BODY, responses={200: None})
    def put(self, request, key, language):
        self._key(key, language)
        subject = str(request.data.get("subject") or "").strip()
        body = str(request.data.get("body") or "").strip()
        if not subject or not body:
            raise ValidationError({"body": ["Subject and text are required."]})
        if len(subject) > 200 or len(body) > 5000:
            raise ValidationError({"body": ["Too long."]})
        problems = email_adapter.check_override(key, subject, body)
        if problems:
            raise ValidationError({"body": problems}, code="bad_placeholder")
        used = _fields(subject) | _fields(body)
        if "link" in email_adapter.placeholders(key) and "link" not in used:
            raise ValidationError({"body": ["Keep {link} in the text: the email is useless without it."]})
        EmailTemplate.objects.update_or_create(
            key=key,
            language=language,
            defaults={"subject": subject, "body": body, "updated_by": request.user},
        )
        audit.record("admin.email_template", request=request, metadata={"key": key, "language": language})
        return Response({"key": key, "language": language, "custom": True})

    @extend_schema(responses={204: None})
    def delete(self, request, key, language):
        self._key(key, language)
        EmailTemplate.objects.filter(key=key, language=language).delete()
        audit.record(
            "admin.email_template_reset", request=request, metadata={"key": key, "language": language}
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


def _fields(text: str) -> set[str]:
    import string

    try:
        return {f for _, f, _, _ in string.Formatter().parse(text) if f}
    except ValueError:
        return set()


# ------------------------------------------------------------------------------------ jobs


class JobsView(APIView):
    """Background work across the platform: counts and failures only - no file names or contents."""

    permission_classes = ADMIN

    @extend_schema(operation_id="admin_jobs", responses={200: None})
    def get(self, request):
        from apps.ai_assistant.models import EvalRun, ResearchMessage
        from apps.library.models import IngestRun
        from apps.utilities.models import ToolJob

        now = timezone.now()
        since = now - dt.timedelta(days=1)
        stuck = now - dt.timedelta(minutes=30)

        def by_status(qs, field="status"):
            return dict(qs.values_list(field).annotate(n=Count("id")))

        return Response({
            "tool_jobs": {
                "last_24h": by_status(ToolJob.objects.filter(created_at__gte=since)),
                "stuck": ToolJob.objects.filter(status__in=["queued", "running"], created_at__lt=stuck).count(),
                "recent_failures": [
                    {"tool": j.tool, "error_code": j.error_code, "at": j.created_at.isoformat()}
                    for j in ToolJob.objects.filter(status="failed").order_by("-created_at")[:10]
                ],
            },
            "ai_answers": {
                "last_24h": by_status(ResearchMessage.objects.filter(created_at__gte=since)),
                "stuck": ResearchMessage.objects.filter(status__in=["pending", "running"], created_at__lt=stuck).count(),
            },
            "library_imports": [
                {"public_id": str(r.public_id), "kind": r.kind, "status": r.status, "added": r.added,
                 "failed": r.failed, "message": r.message[:200], "trigger": r.trigger,
                 "created_at": r.created_at.isoformat(), "finished_at": _date(r.finished_at)}
                for r in IngestRun.objects.order_by("-created_at")[:10]
            ],
            "evaluations": [
                {"public_id": str(r.public_id), "status": r.status, "mode": r.mode, "model": r.model,
                 "metrics": r.metrics, "created_at": r.created_at.isoformat()}
                for r in EvalRun.objects.order_by("-created_at")[:5]
            ],
            "emails_24h": by_status(DeliveryLog.objects.filter(attempted_at__gte=since)),
            "payments_24h": by_status(PaymentEvent.objects.filter(received_at__gte=since), "result"),
            "subscriptions_due": Subscription.objects.filter(
                status__in=Subscription.LIVE, current_period_end__lt=now).count(),
        })  # fmt: skip


# ------------------------------------------------------------------------------------ audit


class AuditSearchView(APIView):
    permission_classes = ADMIN

    @extend_schema(
        operation_id="admin_audit",
        parameters=[
            OpenApiParameter(p, str) for p in ("action", "actor", "chamber", "object_id", "from", "to")
        ],
        responses={200: None},
    )
    def get(self, request):
        p, qs = request.query_params, AuditEvent.objects.select_related("actor", "chamber")
        if a := p.get("action", "").strip():
            qs = qs.filter(action__startswith=a)
        if actor := p.get("actor", "").strip():
            qs = qs.filter(actor__email__icontains=actor)
        if ch := p.get("chamber", "").strip():
            qs = qs.filter(chamber__public_id=ch) if len(ch) == 36 else qs.filter(chamber__name__icontains=ch)
        if oid := p.get("object_id", "").strip():
            qs = qs.filter(object_id=oid)
        if (d := parse_date(p.get("from", "") or "")) is not None:
            qs = qs.filter(created_at__date__gte=d)
        if (d := parse_date(p.get("to", "") or "")) is not None:
            qs = qs.filter(created_at__date__lte=d)
        pager = Pages()
        page = pager.paginate_queryset(qs, request, self)
        return pager.get_paginated_response([{
            "created_at": e.created_at.isoformat(), "action": e.action, "actor": e.actor.email if e.actor_id else None,
            "chamber": e.chamber.name if e.chamber_id else None, "object_type": e.object_type,
            "object_id": e.object_id, "ip_address": e.ip_address, "metadata": e.metadata,
        } for e in page])  # fmt: skip


# ------------------------------------------------------------------------------------ support grants


def grant_json(g: SupportAccessGrant) -> dict:
    return {
        "public_id": str(g.public_id), "chamber": {"public_id": str(g.chamber.public_id), "name": g.chamber.name},
        "granted_by": g.granted_by.full_name, "scope": g.scope, "reason": g.reason,
        "ticket": str(g.ticket.public_id) if g.ticket_id else None, "created_at": g.created_at.isoformat(),
        "expires_at": g.expires_at.isoformat(), "revoked_at": _date(g.revoked_at), "active": g.is_active(),
        "uses": g.uses, "first_used_at": _date(g.first_used_at),
    }  # fmt: skip


class SupportGrantListView(APIView):
    permission_classes = ADMIN

    @extend_schema(operation_id="admin_support_grants", responses={200: None})
    def get(self, request):
        qs = SupportAccessGrant.objects.select_related("chamber", "granted_by", "ticket").filter(
            revoked_at__isnull=True, expires_at__gt=timezone.now()
        )
        return Response([grant_json(g) for g in qs])


# ------------------------------------------------------------------------------------ AI feedback


def _feedback_qs():
    from apps.ai_assistant.models import AnswerFeedback

    return AnswerFeedback.objects.filter(shared=True)


def feedback_review_json(f) -> dict:
    """The structured signal only: never the question, facts, answer text, note or chamber."""
    return {
        "public_id": str(f.public_id), "kind": f.kind, "sources": f.sources, "missing_act": f.missing_act,
        "missing_section": f.missing_section, "language": f.language, "mode": f.mode, "model": f.model_name,
        "created_at": f.created_at.isoformat(), "review": f.review, "review_note": f.review_note,
        "reviewed_at": _date(f.reviewed_at), "eval_case": f.eval_case.code if f.eval_case_id else None,
    }  # fmt: skip


class FeedbackQueueView(APIView):
    permission_classes = ADMIN

    @extend_schema(
        operation_id="admin_feedback", parameters=[OpenApiParameter("review", str)], responses={200: None}
    )
    def get(self, request):
        qs = _feedback_qs().select_related("eval_case")
        r = request.query_params.get("review", "new")
        if r != "all":
            qs = qs.filter(review=r)
        pager = Pages()
        page = pager.paginate_queryset(qs, request, self)
        resp = pager.get_paginated_response([feedback_review_json(f) for f in page])
        resp.data["summary"] = dict(
            _feedback_qs().filter(review="new").values_list("kind").annotate(n=Count("id"))
        )
        return resp


class FeedbackReviewView(APIView):
    """Record what was done with a signal. An evaluation question must be written fresh with
    synthetic facts (never copied from a chamber's research)."""

    permission_classes = ADMIN

    @extend_schema(request=JSON_BODY, responses={200: None})
    @transaction.atomic
    def post(self, request, public_id):
        from apps.ai_assistant.models import AnswerFeedback, EvalCase

        f = get_object_or_404(_feedback_qs(), public_id=public_id)
        review = request.data.get("review")
        if review not in AnswerFeedback.Review.values or review == "new":
            raise ValidationError({"review": ["Choose what was done."]})
        note = str(request.data.get("note") or "").strip()[:500]
        if review == AnswerFeedback.Review.EVAL_CASE:
            ev = request.data.get("eval") or {}
            code = str(ev.get("code") or "").strip()
            question = str(ev.get("question") or "").strip()
            expected = [x.strip() for x in str(ev.get("expected_sections") or "").split(",") if x.strip()]
            if not code or len(question) < 10:
                raise ValidationError(
                    {"eval": ["Give a short code and a synthetic question (at least 10 characters)."]}
                )
            if EvalCase.objects.filter(code=code).exists():
                raise ValidationError({"eval": ["An evaluation question with this code exists."]})
            bad = [x for x in expected if x.count(":") != 1]
            if bad:
                raise ValidationError({"eval": ["Expected sections look like bns:103, separated by commas."]})
            f.eval_case = EvalCase.objects.create(
                code=code[:40], question=question[:2000], language=f.language or "en",
                kind="no_source" if not expected else "normal", expected=[{"section": x} for x in expected],
            )  # fmt: skip
        f.review, f.review_note, f.reviewed_by, f.reviewed_at = review, note, request.user, timezone.now()
        f.save()
        audit.record("admin.feedback_review", request=request, metadata={"review": review, "kind": f.kind})
        return Response(feedback_review_json(f))
