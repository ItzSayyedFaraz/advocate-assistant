"""Fees ledger maths and receipt numbering. Amounts are Decimal rupees."""

from decimal import Decimal

from django.db.models import Sum

from apps.chambers.models import Chamber

from .models import ACTIVE, Client, Expense, Payment

ZERO = Decimal("0.00")


def _q(value) -> Decimal:
    return Decimal(value or 0).quantize(Decimal("0.01"))


def _sum(qs) -> Decimal:
    return _q(qs.aggregate(total=Sum("amount"))["total"])


def case_balance(case) -> dict:
    agreed = _q(case.fee_agreed)
    received = _sum(Payment.objects.filter(ACTIVE, case=case))
    expenses = _sum(Expense.objects.filter(ACTIVE, case=case))
    return {
        "fee_agreed": agreed,
        "expenses": expenses,
        "received": received,
        "outstanding": agreed + expenses - received,
    }


def client_balance(client: Client) -> dict:
    agreed = _q(client.billed_cases.aggregate(total=Sum("fee_agreed"))["total"])
    received = _sum(Payment.objects.filter(ACTIVE, client=client))
    expenses = _sum(Expense.objects.filter(ACTIVE, client=client))
    return {
        "fee_agreed": agreed,
        "expenses": expenses,
        "received": received,
        "outstanding": agreed + expenses - received,
    }


def next_receipt_number(chamber: Chamber) -> int:
    """Call inside a transaction. Locks the chamber row so two payments never share a number."""
    Chamber.objects.select_for_update().filter(pk=chamber.pk).first()
    last = (
        Payment.objects.filter(chamber=chamber)
        .order_by("-receipt_number")
        .values_list("receipt_number", flat=True)
        .first()
    )
    return (last or 0) + 1
