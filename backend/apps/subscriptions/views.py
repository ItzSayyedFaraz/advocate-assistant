"""Subscription API. Members see the plan and usage; only the chamber owner subscribes, changes,
cancels, edits billing details and sees invoices. The webhook endpoint is public but accepts
only correctly signed events."""

from __future__ import annotations

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.chambers.permissions import IsActiveChamberMember, IsChamberOwner

from . import billing, invoice_pdf, limits, providers
from .models import BillingProfile, Invoice, PaymentEvent, Plan, Subscription

INDIAN_STATES = [
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
    "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
    "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal",
]  # fmt: skip


def plan_json(p: Plan) -> dict:
    return {
        "code": p.code, "kind": p.kind, "name_en": p.name_en, "name_mr": p.name_mr,
        "description_en": p.description_en, "description_mr": p.description_mr,
        "price_monthly": str(p.price_monthly), "price_yearly": str(p.price_yearly), "gst_rate": str(p.gst_rate),
        "limits": {k: p.limits.get(k) for k in p.limits}, "is_free": p.is_free,
    }  # fmt: skip


def sub_json(s: Subscription | None) -> dict | None:
    if s is None:
        return None
    return {
        "public_id": str(s.public_id), "plan": plan_json(s.plan), "kind": s.kind, "period": s.period,
        "status": s.status, "provider": s.provider, "provider_subscription_id": s.provider_subscription_id,
        "checkout_url": s.checkout_url, "starts_at": s.starts_at.isoformat() if s.starts_at else None,
        "current_period_start": s.current_period_start.isoformat() if s.current_period_start else None,
        "current_period_end": s.current_period_end.isoformat() if s.current_period_end else None,
        "cancel_at_period_end": s.cancel_at_period_end, "created_at": s.created_at.isoformat(),
    }  # fmt: skip


def invoice_json(i: Invoice) -> dict:
    return {
        "public_id": str(i.public_id), "number": i.number, "plan_name": i.plan_name, "period": i.period,
        "issued_at": i.issued_at.isoformat(), "total": str(i.total), "taxable_amount": str(i.taxable_amount),
        "cgst": str(i.cgst), "sgst": str(i.sgst), "igst": str(i.igst), "test_mode": i.test_mode,
        "tax_invoice": invoice_pdf.is_tax_invoice(i),
    }  # fmt: skip


def billing_json(b: BillingProfile | None) -> dict | None:
    if b is None:
        return None
    return {
        "legal_name": b.legal_name,
        "gstin": b.gstin,
        "address": b.address,
        "state": b.state,
        "email": b.email,
    }


class OverviewView(APIView):
    permission_classes = [IsAuthenticated, IsActiveChamberMember]

    @extend_schema(operation_id="subscription_overview", responses={200: None})
    def get(self, request):
        m = request.membership
        chamber = m.chamber
        open_subs = Subscription.objects.select_related("plan").filter(
            chamber=chamber, status__in=Subscription.OPEN
        )
        data = {
            "plans": [plan_json(p) for p in Plan.objects.filter(is_active=True)],
            "base": sub_json(limits.live(chamber, Plan.Kind.BASE)),
            "addon": sub_json(limits.live(chamber, Plan.Kind.ADDON)),
            "pending": [sub_json(s) for s in open_subs if s.status not in Subscription.LIVE],
            "limits": limits.limits_for(chamber),
            "usage": limits.usage_for(chamber),
            "enforced": limits.enforced(),
            "provider": providers.name(),
            "can_manage": m.is_owner,
        }
        if m.is_owner:
            data["billing"] = billing_json(BillingProfile.objects.filter(chamber=chamber).first())
            data["states"] = INDIAN_STATES
        return Response(data)


class BillingSerializer(serializers.Serializer):
    legal_name = serializers.CharField(min_length=2, max_length=200)
    gstin = serializers.CharField(max_length=15, required=False, allow_blank=True)
    address = serializers.CharField(max_length=500, required=False, allow_blank=True)
    state = serializers.ChoiceField(choices=INDIAN_STATES)
    email = serializers.EmailField(required=False, allow_blank=True)

    def validate_gstin(self, value: str) -> str:
        from .models import gstin_validator

        value = value.strip().upper()
        if value:
            try:
                gstin_validator(value)
            except Exception as exc:
                raise serializers.ValidationError("Enter a valid 15-character GSTIN.") from exc
        return value


class BillingView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(request=BillingSerializer, responses={200: None})
    def put(self, request):
        ser = BillingSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        chamber = request.membership.chamber
        b, _ = BillingProfile.objects.update_or_create(chamber=chamber, defaults=ser.validated_data)
        audit.record("billing.update", request=request, chamber=chamber, obj=chamber)
        return Response(billing_json(b))


class CheckoutSerializer(serializers.Serializer):
    plan = serializers.SlugField()
    period = serializers.ChoiceField(choices=Subscription.Period.values)


def checkout_json(s: Subscription) -> dict:
    return {
        "subscription": sub_json(s),
        "checkout": {"provider": s.provider, "key_id": getattr(settings, "RAZORPAY_KEY_ID", "") if s.provider == "razorpay" else "",
                     "subscription_id": s.provider_subscription_id, "url": s.checkout_url},
    }  # fmt: skip


class CheckoutView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(request=CheckoutSerializer, responses={201: None})
    def post(self, request):
        ser = CheckoutSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        plan = Plan.objects.filter(code=ser.validated_data["plan"], is_active=True).first()
        if plan is None:
            raise ValidationError({"plan": ["Choose a plan."]})
        try:
            sub = billing.start_checkout(
                chamber=request.membership.chamber, user=request.user, plan=plan,
                period=ser.validated_data["period"], request=request,
            )  # fmt: skip
        except providers.ProviderError as exc:
            raise ValidationError({"non_field_errors": [str(exc)]}, code="provider_error") from exc
        return Response(checkout_json(sub), status=status.HTTP_201_CREATED)


def own_subscription(request, public_id) -> Subscription:
    return get_object_or_404(
        Subscription.objects.select_related("plan", "chamber"),
        public_id=public_id,
        chamber=request.membership.chamber,
    )


class SubscriptionDetailView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        return Response(checkout_json(own_subscription(request, public_id)))


class CancelView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(request=None, responses={200: None})
    def post(self, request, public_id):
        sub = own_subscription(request, public_id)
        try:
            sub = billing.cancel(sub, user=request.user, request=request)
        except providers.ProviderError as exc:
            raise ValidationError({"non_field_errors": [str(exc)]}, code="provider_error") from exc
        return Response(sub_json(sub))


class SimulatedPayView(APIView):
    """Local demo / tests only: the simulated checkout's Pay and Fail buttons."""

    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(request=None, responses={200: None})
    def post(self, request, public_id):
        if providers.name() != "simulated" or not settings.PAYMENTS_SIMULATED_ALLOWED:
            raise NotFound()
        sub = own_subscription(request, public_id)
        if sub.provider != "simulated" or sub.status != Subscription.Status.CREATED:
            raise ValidationError({"non_field_errors": ["This checkout is no longer open."]}, code="not_open")
        outcome = "failure" if request.data.get("outcome") == "failure" else "success"
        billing.send_simulated(sub, outcome)
        sub.refresh_from_db()
        return Response(checkout_json(sub))


class InvoicesView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(operation_id="subscription_invoices", responses={200: None})
    def get(self, request):
        chamber = request.membership.chamber
        payments = PaymentEvent.objects.filter(
            subscription__chamber=chamber, event_type__in=["subscription.charged", "payment.failed"]
        ).select_related("subscription__plan")[:100]
        return Response({
            "invoices": [invoice_json(i) for i in Invoice.objects.filter(chamber=chamber)[:200]],
            "payments": [{
                "at": (e.occurred_at or e.received_at).isoformat(), "plan": e.subscription.plan.name_en,
                "outcome": "paid" if e.event_type == "subscription.charged" else "failed",
                "amount": str((e.payload.get("payment") or {}).get("amount", 0) / 100),
            } for e in payments],
        })  # fmt: skip


class InvoicePdfView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(responses={(200, "application/pdf"): bytes})
    def get(self, request, public_id):
        inv = get_object_or_404(Invoice, public_id=public_id, chamber=request.membership.chamber)
        audit.record("invoice.download", request=request, chamber=inv.chamber, obj=inv)
        resp = HttpResponse(invoice_pdf.render(inv), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="invoice-{inv.number.replace("/", "-")}.pdf"'
        return resp


class RazorpayWebhookView(APIView):
    """Razorpay calls this. No login; only a valid X-Razorpay-Signature is accepted."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    @extend_schema(request=None, responses={200: None, 400: None})
    def post(self, request):
        body = request.body
        if len(body) > 1_000_000:
            return Response({"detail": "Too large."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            ev = billing.handle_webhook(
                body,
                request.headers.get("X-Razorpay-Signature", ""),
                request.headers.get("X-Razorpay-Event-Id", ""),
            )
        except billing.WebhookRejected:
            return Response({"detail": "Invalid signature."}, status=status.HTTP_400_BAD_REQUEST)
        if ev.result_for_caller == PaymentEvent.Result.ERROR:
            # not applied: let the provider retry
            return Response({"detail": "Not processed."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"result": ev.result_for_caller})
