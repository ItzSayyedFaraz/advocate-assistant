"""Actions that may need a senior's approval (WORKFLOW.md §5).

Each action has two steps:
- ``validate(membership, target, data)`` checks permissions and input and returns a context;
- ``perform(ctx, request, actor, approved_by)`` does the work.

``run()`` is what the API views call: if the member's approval rule is on, the validated
input is stored as a review request (HTTP 202) instead of being applied. When a reviewer
approves, the input is validated again *as the original member* (their permissions may have
changed) and then performed, recorded as done by the member and approved by the reviewer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response

from apps.audit import service as audit
from apps.cases.access import get_visible_case, require, visible_cases
from apps.cases.timeline import add_event
from apps.chambers.models import Membership

from .models import ApprovalAction, ReviewRequest
from .rules import needs_approval


@dataclass
class Ctx:
    membership: Membership
    case: Any = None
    data: dict = field(default_factory=dict)
    extra: dict = field(default_factory=dict)


def _meta(approved_by) -> dict:
    return {"approved_by": approved_by.pk} if approved_by is not None else {}


# --- hearings -----------------------------------------------------------------------------
OUTCOME_FIELDS = ("what_happened", "order_outcome", "next_date", "next_purpose")


def _hearing_gated(ctx: Ctx) -> bool:
    hearing = ctx.extra.get("hearing")
    if hearing is not None and hearing.is_recorded:
        return True
    return any(ctx.data.get(f) for f in OUTCOME_FIELDS)


class HearingCreate:
    rule = ApprovalAction.HEARING_OUTCOME
    permission = "hearings.record"
    success = status.HTTP_201_CREATED

    def validate(self, membership, target, data) -> Ctx:
        from apps.hearings.serializers import HearingSerializer

        case = get_visible_case(membership, target)
        require(membership, self.permission)
        serializer = HearingSerializer(data=data, context={"case": case})
        serializer.is_valid(raise_exception=True)
        clean = {k: v for k, v in serializer.validated_data.items() if k != "change_reason"}
        return Ctx(membership, case, clean)

    gated = staticmethod(_hearing_gated)

    def summary(self, ctx: Ctx) -> dict:
        return {"case": ctx.case.title, "fields": _plain(ctx.data)}

    def perform(self, ctx: Ctx, request, actor, approved_by=None) -> dict:
        from apps.hearings import services
        from apps.hearings.serializers import HearingSerializer

        hearing = services.create_hearing(ctx.case, ctx.data, actor)
        audit.record(
            "hearing.create",
            request=request,
            actor=actor,
            chamber=ctx.case.chamber,
            obj=hearing,
            metadata=_meta(approved_by),
        )
        return HearingSerializer(hearing, context={"case": ctx.case}).data


class HearingUpdate(HearingCreate):
    success = status.HTTP_200_OK

    def validate(self, membership, target, data) -> Ctx:
        from apps.hearings.models import Hearing
        from apps.hearings.serializers import HearingSerializer

        hearing = get_object_or_404(
            Hearing.objects.filter(case__in=visible_cases(membership)).select_related("case"),
            public_id=target,
        )
        require(membership, self.permission)
        serializer = HearingSerializer(hearing, data=data, partial=True, context={"case": hearing.case})
        serializer.is_valid(raise_exception=True)
        clean = dict(serializer.validated_data)
        reason = clean.pop("change_reason", "").strip()
        return Ctx(membership, hearing.case, clean, {"hearing": hearing, "reason": reason})

    def summary(self, ctx: Ctx) -> dict:
        h = ctx.extra["hearing"]
        return {
            "case": ctx.case.title,
            "hearing_date": h.hearing_date.isoformat(),
            "fields": _plain(ctx.data),
            "reason": ctx.extra["reason"],
        }

    def perform(self, ctx: Ctx, request, actor, approved_by=None) -> dict:
        from apps.hearings import services
        from apps.hearings.serializers import HearingSerializer

        hearing = services.update_hearing(ctx.extra["hearing"], ctx.data, actor, ctx.extra["reason"])
        audit.record(
            "hearing.update",
            request=request,
            actor=actor,
            chamber=hearing.chamber,
            obj=hearing,
            metadata={"version": hearing.version, **_meta(approved_by)},
        )
        return HearingSerializer(hearing, context={"case": hearing.case}).data


# --- fees ---------------------------------------------------------------------------------
class _LedgerEntry:
    rule = ApprovalAction.FEE_RECORD
    permission = "fees.record"
    success = status.HTTP_201_CREATED
    kind = ""

    def serializer_class(self):
        raise NotImplementedError

    def validate(self, membership, target, data) -> Ctx:
        from apps.cases.models import Case
        from apps.clients.models import Client

        require(membership, self.permission)
        client = get_object_or_404(Client, public_id=target, chamber=membership.chamber)
        serializer = self.serializer_class()(data=data)
        serializer.is_valid(raise_exception=True)
        clean = dict(serializer.validated_data)
        case_id = clean.pop("case", None)
        case = (
            get_object_or_404(Case, public_id=case_id, chamber=membership.chamber, clients=client)
            if case_id
            else None
        )
        return Ctx(membership, case, clean, {"client": client})

    def gated(self, ctx: Ctx) -> bool:
        return True

    def summary(self, ctx: Ctx) -> dict:
        return {
            "client": ctx.extra["client"].name,
            "case": ctx.case.title if ctx.case else "",
            "fields": _plain(ctx.data),
        }


class PaymentCreate(_LedgerEntry):
    kind = "payment"

    def serializer_class(self):
        from apps.clients.serializers import PaymentSerializer

        return PaymentSerializer

    def perform(self, ctx: Ctx, request, actor, approved_by=None) -> dict:
        from apps.clients import ledger
        from apps.clients.models import Payment

        client = ctx.extra["client"]
        payment = Payment.objects.create(
            chamber=client.chamber,
            client=client,
            case=ctx.case,
            recorded_by=actor,
            receipt_number=ledger.next_receipt_number(client.chamber),
            **ctx.data,
        )
        if ctx.case:
            add_event(
                ctx.case,
                "payment_recorded",
                actor=actor,
                occurred_on=payment.date,
                amount=str(payment.amount),
                mode=payment.mode,
                receipt=payment.receipt_number,
            )
        audit.record(
            "payment.record",
            request=request,
            actor=actor,
            chamber=client.chamber,
            obj=payment,
            metadata={"amount": str(payment.amount), "receipt": payment.receipt_number, **_meta(approved_by)},
        )
        return self.serializer_class()(payment).data


class ExpenseCreate(_LedgerEntry):
    kind = "expense"

    def serializer_class(self):
        from apps.clients.serializers import ExpenseSerializer

        return ExpenseSerializer

    def perform(self, ctx: Ctx, request, actor, approved_by=None) -> dict:
        from apps.clients.models import Expense

        client = ctx.extra["client"]
        expense = Expense.objects.create(
            chamber=client.chamber, client=client, case=ctx.case, recorded_by=actor, **ctx.data
        )
        if ctx.case:
            add_event(
                ctx.case,
                "expense_recorded",
                actor=actor,
                occurred_on=expense.date,
                amount=str(expense.amount),
                note=expense.note,
            )
        audit.record(
            "expense.record",
            request=request,
            actor=actor,
            chamber=client.chamber,
            obj=expense,
            metadata={"amount": str(expense.amount), **_meta(approved_by)},
        )
        return self.serializer_class()(expense).data


# --- client messages ----------------------------------------------------------------------
class _Message:
    rule = ApprovalAction.CLIENT_MESSAGE
    permission = "messages.send_client"
    success = status.HTTP_200_OK

    def gated(self, ctx: Ctx) -> bool:
        return True

    def summary(self, ctx: Ctx) -> dict:
        return {
            "client": ctx.extra["client"].name,
            "case": ctx.case.title if ctx.case else "",
            "channel": ctx.data["channel"],
            "language": ctx.extra["language"],
            "text": ctx.extra["text"],
        }

    def perform(self, ctx: Ctx, request, actor, approved_by=None) -> dict:
        from apps.reminders.messaging import log_and_link

        return log_and_link(
            request,
            case=ctx.case,
            hearing=ctx.extra.get("hearing"),
            client=ctx.extra["client"],
            text=ctx.extra["text"],
            kind=ctx.extra["kind"],
            channel=ctx.data["channel"],
            language=ctx.extra["language"],
            actor=actor,
            approved_by=approved_by,
        )


class HearingMessage(_Message):
    def validate(self, membership, target, data) -> Ctx:
        from apps.hearings.models import Hearing
        from apps.hearings.serializers import ClientMessageRequestSerializer
        from apps.reminders import templates
        from apps.reminders.models import TemplateKind

        hearing = get_object_or_404(
            Hearing.objects.filter(case__in=visible_cases(membership)).select_related(
                "case", "case__chamber", "case__court"
            ),
            public_id=target,
        )
        require(membership, self.permission)
        serializer = ClientMessageRequestSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        clean = dict(serializer.validated_data)
        case = hearing.case
        client = get_object_or_404(case.clients.all(), public_id=clean["client"])
        language = clean.get("language") or client.preferred_language
        body = templates.template_body(case.chamber, TemplateKind.HEARING_DATE, language)
        text = templates.render(
            body,
            **templates.hearing_context(hearing, client, language, f"Adv. {case.chamber.owner.full_name}"),
        )
        extra = {
            "hearing": hearing,
            "client": client,
            "language": language,
            "text": text,
            "kind": TemplateKind.HEARING_DATE,
        }
        return Ctx(membership, case, clean, extra)


class PaymentMessage(_Message):
    def validate(self, membership, target, data) -> Ctx:
        from rest_framework.exceptions import ValidationError

        from apps.cases.models import Case
        from apps.clients import ledger
        from apps.clients.models import Client
        from apps.clients.serializers import PaymentReminderSerializer
        from apps.reminders import templates
        from apps.reminders.models import TemplateKind

        require(membership, self.permission)
        require(membership, "fees.view")
        client = get_object_or_404(Client, public_id=target, chamber=membership.chamber)
        serializer = PaymentReminderSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        clean = dict(serializer.validated_data)
        case = (
            get_object_or_404(Case, public_id=clean["case"], chamber=membership.chamber, clients=client)
            if clean.get("case")
            else None
        )
        amount = (ledger.case_balance(case) if case else ledger.client_balance(client))["outstanding"]
        if amount <= 0:
            raise ValidationError(
                {"non_field_errors": ["Nothing is outstanding."]}, code="nothing_outstanding"
            )
        language = clean.get("language") or client.preferred_language
        body = templates.template_body(client.chamber, TemplateKind.PAYMENT_DUE, language)
        text = templates.render(
            body,
            **templates.payment_context(
                client, amount, case, language, f"Adv. {client.chamber.owner.full_name}"
            ),
        )
        extra = {"client": client, "language": language, "text": text, "kind": TemplateKind.PAYMENT_DUE}
        return Ctx(membership, case, clean, extra)


# --- notes --------------------------------------------------------------------------------
class NoteCreate:
    rule = ApprovalAction.NOTE_CREATE
    permission = None
    success = status.HTTP_201_CREATED

    def validate(self, membership, target, data) -> Ctx:
        from apps.cases.serializers import CaseNoteSerializer

        case = get_visible_case(membership, target)
        serializer = CaseNoteSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        hearing = None
        if data.get("hearing"):
            hearing = get_object_or_404(case.hearings, public_id=data["hearing"])
        return Ctx(membership, case, dict(serializer.validated_data), {"hearing": hearing})

    def gated(self, ctx: Ctx) -> bool:
        return True

    def summary(self, ctx: Ctx) -> dict:
        return {"case": ctx.case.title, "fields": _plain(ctx.data)}

    def perform(self, ctx: Ctx, request, actor, approved_by=None) -> dict:
        from apps.cases.models import CaseNote
        from apps.cases.serializers import CaseNoteSerializer

        case = ctx.case
        note = CaseNote.objects.create(
            case=case, chamber=case.chamber, author=actor, hearing=ctx.extra["hearing"], **ctx.data
        )
        add_event(case, "note_added", actor=actor, note=str(note.public_id), excerpt=note.body[:200])
        audit.record(
            "case_note.create",
            request=request,
            actor=actor,
            chamber=case.chamber,
            obj=note,
            metadata=_meta(approved_by),
        )
        return CaseNoteSerializer(note).data


HANDLERS: dict[str, Any] = {
    "hearing.create": HearingCreate(),
    "hearing.update": HearingUpdate(),
    "payment.create": PaymentCreate(),
    "expense.create": ExpenseCreate(),
    "message.hearing": HearingMessage(),
    "message.payment": PaymentMessage(),
    "note.create": NoteCreate(),
}


def _plain(data: dict) -> dict:
    """JSON-safe copy of validated data for display."""
    out = {}
    for key, value in data.items():
        if hasattr(value, "isoformat"):
            out[key] = value.isoformat()
        elif hasattr(value, "pk"):
            out[key] = getattr(value, "name_en", None) or str(value)
        else:
            out[key] = value if isinstance(value, (str, int, bool, type(None))) else str(value)
    return out


def _payload(data) -> dict:
    """The raw input, JSON-safe, to validate again at approval time."""
    if hasattr(data, "dict"):
        data = data.dict()
    return {k: v for k, v in dict(data).items() if isinstance(v, (str, int, float, bool, type(None), list))}


def run(request, name: str, target, data) -> Response:
    from . import services

    handler = HANDLERS[name]
    membership = request.membership
    ctx = handler.validate(membership, target, data)
    if handler.gated(ctx) and needs_approval(membership, handler.rule):
        review = services.submit_action(
            request,
            name=name,
            target=str(target),
            payload=_payload(data),
            case=ctx.case,
            summary=handler.summary(ctx),
        )
        from .serializers import ReviewListSerializer

        return Response(
            {"approval_required": True, "review": ReviewListSerializer(review).data},
            status=status.HTTP_202_ACCEPTED,
        )
    return Response(handler.perform(ctx, request, request.user), status=handler.success)


def apply_approved(review: ReviewRequest, request) -> dict:
    """Re-validate as the original member and perform. Raises if no longer valid."""
    from rest_framework.exceptions import ValidationError

    handler = HANDLERS[review.action]
    member = review.author_membership
    if member.status != Membership.Status.ACTIVE:
        raise ValidationError(
            {"non_field_errors": ["The member who asked is no longer active in this chamber."]},
            code="author_inactive",
        )
    ctx = handler.validate(member, review.target, review.payload)
    return handler.perform(ctx, request, review.author, approved_by=request.user)
