"""Clients and the fees ledger (records only — no money passes through the platform)."""

from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.html import escape
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.cases.access import require, visible_cases
from apps.cases.models import Case
from apps.cases.timeline import add_event
from apps.chambers.permissions import IsActiveChamberMember
from apps.core.adapters import pdf
from apps.core.formatting import format_date, format_inr
from apps.reviews.actions import run

from . import ledger
from . import serializers as s
from .models import Client, Expense, Payment, PaymentMode

MEMBER = [IsAuthenticated, IsActiveChamberMember]


def chamber_client(request, public_id) -> Client:
    return get_object_or_404(Client, public_id=public_id, chamber=request.membership.chamber)


class ClientListCreateView(APIView):
    permission_classes = MEMBER

    @extend_schema(
        parameters=[OpenApiParameter("q", str), OpenApiParameter("archived", bool)],
        responses=s.ClientSerializer(many=True),
    )
    def get(self, request):
        require(request.membership, "clients.view")
        qs = Client.objects.filter(chamber=request.membership.chamber).annotate(case_count=Count("cases"))
        q = request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(
                Q(name__icontains=q) | Q(phone__icontains=q) | Q(email__icontains=q) | Q(city__icontains=q)
            )
        qs = qs.filter(is_archived=request.query_params.get("archived") == "true")
        paginator = generics.ListAPIView.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(s.ClientSerializer(page, many=True).data)

    @extend_schema(request=s.ClientSerializer, responses={201: s.ClientSerializer})
    def post(self, request):
        require(request.membership, "clients.edit")
        serializer = s.ClientSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = serializer.save(chamber=request.membership.chamber, created_by=request.user)
        audit.record("client.create", request=request, chamber=client.chamber, obj=client)
        return Response(s.ClientSerializer(client).data, status=status.HTTP_201_CREATED)


class ClientDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=s.ClientSerializer)
    def get(self, request, public_id):
        require(request.membership, "clients.view")
        client = chamber_client(request, public_id)
        data = s.ClientSerializer(client).data
        cases = visible_cases(request.membership).filter(clients=client).distinct()
        data["cases"] = [
            {
                "public_id": str(c.public_id),
                "title": c.title,
                "internal_ref": c.internal_ref,
                "status": c.status,
                "next_hearing_date": c.next_hearing_date,
            }
            for c in cases
        ]
        return Response(data)

    @extend_schema(request=s.ClientSerializer, responses=s.ClientSerializer)
    def patch(self, request, public_id):
        require(request.membership, "clients.edit")
        client = chamber_client(request, public_id)
        serializer = s.ClientSerializer(client, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        audit.record(
            "client.update",
            request=request,
            chamber=client.chamber,
            obj=client,
            metadata={"fields": sorted(serializer.validated_data.keys())},
        )
        return Response(serializer.data)


def _money(d: dict) -> dict:
    return {k: str(v) for k, v in d.items()}


class ClientLedgerView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        require(request.membership, "fees.view")
        client = chamber_client(request, public_id)
        payments = Payment.objects.filter(client=client).select_related("case", "recorded_by")
        expenses = Expense.objects.filter(client=client).select_related("case", "recorded_by")
        per_case = [
            {"public_id": str(c.public_id), "title": c.title, **_money(ledger.case_balance(c))}
            for c in Case.objects.filter(billing_client=client)
        ]
        return Response(
            {
                "balance": _money(ledger.client_balance(client)),
                "cases": per_case,
                "payments": s.PaymentSerializer(payments, many=True).data,
                "expenses": s.ExpenseSerializer(expenses, many=True).data,
            }
        )


def _ledger_case(request, client, case_id):
    if not case_id:
        return None
    return get_object_or_404(Case, public_id=case_id, chamber=request.membership.chamber, clients=client)


class PaymentCreateView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=s.PaymentSerializer, responses={201: s.PaymentSerializer, 202: None})
    def post(self, request, public_id):
        return run(request, "payment.create", public_id, request.data)


class ExpenseCreateView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=s.ExpenseSerializer, responses={201: s.ExpenseSerializer, 202: None})
    def post(self, request, public_id):
        return run(request, "expense.create", public_id, request.data)


class VoidEntryView(APIView):
    """Wrong entry? Void it with a reason (owner only). It stays visible, struck through."""

    permission_classes = MEMBER
    model = Payment

    @extend_schema(request=s.VoidSerializer, responses={204: None})
    @transaction.atomic
    def post(self, request, public_id):
        if not request.membership.is_owner:
            raise PermissionDenied("Only the senior advocate can void ledger entries.")
        entry = get_object_or_404(
            self.model.objects.select_for_update(),
            public_id=public_id,
            chamber=request.membership.chamber,
            voided_at__isnull=True,
        )
        serializer = s.VoidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry.voided_at, entry.voided_by = timezone.now(), request.user
        entry.void_reason = serializer.validated_data["reason"]
        entry.save(update_fields=["voided_at", "voided_by", "void_reason", "updated_at"])
        kind = "payment" if self.model is Payment else "expense"
        if entry.case:
            add_event(
                entry.case,
                f"{kind}_voided",
                actor=request.user,
                amount=str(entry.amount),
                reason=entry.void_reason,
            )
        audit.record(
            f"{kind}.void",
            request=request,
            chamber=entry.chamber,
            obj=entry,
            metadata={"reason": entry.void_reason},
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ExpenseVoidView(VoidEntryView):
    model = Expense


MODE_LABELS = {
    "en": dict(PaymentMode.choices),
    "mr": {"cash": "रोख", "upi": "UPI", "bank": "बँक हस्तांतरण", "cheque": "धनादेश"},
}
RECEIPT_TEXT = {
    "en": {
        "title": "Receipt",
        "no": "Receipt No.",
        "date": "Date",
        "received": "Received with thanks from",
        "sum": "the sum of",
        "mode": "Payment mode",
        "ref": "Reference",
        "towards": "Towards professional fees for",
        "note": "Note",
        "void": "VOID",
        "footer": "This receipt records a fee paid directly to the advocate.",
    },
    "mr": {
        "title": "पावती",
        "no": "पावती क्र.",
        "date": "दिनांक",
        "received": "यांच्याकडून आभारपूर्वक मिळाले",
        "sum": "रक्कम",
        "mode": "भरणा पद्धत",
        "ref": "संदर्भ",
        "towards": "व्यावसायिक फी — प्रकरण",
        "note": "टीप",
        "void": "रद्द",
        "footer": "ही पावती वकिलांना थेट दिलेल्या फीची नोंद आहे.",
    },
}


def render_receipt_html(payment: Payment, language: str) -> str:
    t = RECEIPT_TEXT[language]
    chamber = payment.chamber
    rows = [
        (t["received"], escape(payment.client.name)),
        (t["sum"], format_inr(payment.amount)),
        (t["mode"], escape(MODE_LABELS[language].get(payment.mode, payment.mode))),
    ]
    if payment.reference:
        rows.append((t["ref"], escape(payment.reference)))
    if payment.case:
        rows.append((t["towards"], escape(payment.case.title)))
    if payment.note:
        rows.append((t["note"], escape(payment.note)))
    table = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)
    void = f'<p class="void">{t["void"]}: {escape(payment.void_reason)}</p>' if payment.voided_at else ""
    return f"""
<header><h1>{escape(chamber.name)}</h1><p>{escape(chamber.address)} {escape(chamber.city)}</p>
<p>Adv. {escape(chamber.owner.full_name)}</p></header>
<h2>{t["title"]}</h2>
<p class="meta">{t["no"]} {payment.receipt_number} &nbsp;·&nbsp; {t["date"]} {format_date(payment.date)}</p>
{void}<table>{table}</table>
<p class="sign">Adv. {escape(chamber.owner.full_name)}</p>
<footer>{t["footer"]}</footer>"""


RECEIPT_CSS = """
header{border-bottom:2px solid #1e3a5f;padding-bottom:6px;margin-bottom:12px} h1{font-size:18pt;margin:0}
header p{margin:2px 0;color:#444} h2{text-align:center;letter-spacing:1px} .meta{text-align:center}
table{width:100%;border-collapse:collapse;margin-top:12px} th,td{border:1px solid #bbb;padding:8px;text-align:left}
th{width:38%;background:#f3f3f0;font-weight:700} .sign{margin-top:48px;text-align:right}
.void{color:#b3261e;font-weight:700;font-size:16pt;text-align:center} footer{margin-top:24px;font-size:9pt;color:#555}
"""


class ReceiptPdfView(APIView):
    permission_classes = MEMBER

    @extend_schema(
        parameters=[OpenApiParameter("lang", str, enum=["en", "mr"])],
        responses={(200, "application/pdf"): bytes},
    )
    def get(self, request, public_id):
        require(request.membership, "fees.view")
        payment = get_object_or_404(
            Payment.objects.select_related("client", "case", "chamber__owner"),
            public_id=public_id,
            chamber=request.membership.chamber,
        )
        language = request.query_params.get("lang") or payment.client.preferred_language
        language = language if language in RECEIPT_TEXT else "en"
        data = pdf.html_to_pdf(
            render_receipt_html(payment, language),
            title=f"Receipt {payment.receipt_number}",
            extra_css=RECEIPT_CSS,
        )
        audit.record(
            "file.download",
            request=request,
            chamber=payment.chamber,
            obj=payment,
            metadata={"kind": "receipt"},
        )
        response = HttpResponse(data, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="receipt-{payment.receipt_number}.pdf"'
        response["Cache-Control"] = "private, no-store"
        return response


class PaymentReminderView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=s.PaymentReminderSerializer, responses={200: None, 202: None})
    def post(self, request, public_id):
        return run(request, "message.payment", public_id, request.data)
