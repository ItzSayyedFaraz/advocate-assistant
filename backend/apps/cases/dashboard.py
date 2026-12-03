"""Dashboard numbers — every figure is calculated from stored records (see docs/METRICS.md)."""

import datetime as dt
from decimal import Decimal

from django.db.models import Count, Sum

from apps.chambers.permissions import has_perm
from apps.clients.ledger import ZERO
from apps.clients.models import ACTIVE, Expense, Payment
from apps.hearings.models import Hearing

from .models import Case, TimelineEvent


def _hearing_row(h: Hearing) -> dict:
    c = h.case
    return {
        "hearing": str(h.public_id),
        "hearing_date": h.hearing_date.isoformat(),
        "purpose": h.purpose,
        "is_recorded": h.is_recorded,
        "case": {
            "public_id": str(c.public_id),
            "title": c.title,
            "internal_ref": c.internal_ref,
            "court_case_number": c.court_case_number,
            "court_name_en": c.court.name_en if c.court else c.court_other,
            "court_name_mr": c.court.name_mr if c.court else c.court_other,
        },
    }


def _tasks_today(membership, today: dt.date, member: str | None) -> dict:
    """Open tasks due today or earlier: mine, or a chosen member's for task managers."""
    from apps.tasks.models import OPEN_STATUSES
    from apps.tasks.services import manages_tasks, visible_tasks

    tasks = visible_tasks(membership).filter(status__in=OPEN_STATUSES, deadline__lte=today)
    if member and manages_tasks(membership):
        tasks = tasks.filter(assignee__public_id=member)
    else:
        tasks = tasks.filter(assignee=membership)
    tasks = tasks.order_by("deadline", "created_at")
    return {
        "due_today": tasks.filter(deadline=today).count(),
        "overdue": tasks.filter(deadline__lt=today).count(),
        "items": [
            {
                "public_id": str(t.public_id),
                "title": t.title,
                "deadline": t.deadline.isoformat(),
                "priority": t.priority,
                "status": t.status,
                "assignee_name": t.assignee.user.full_name if t.assignee else "",
                "case": {"public_id": str(t.case.public_id), "title": t.case.title} if t.case_id else None,
            }
            for t in tasks[:10]
        ],
    }


def _pending_reviews(membership) -> dict:
    """Submissions waiting for this member's decision (never their own)."""
    from apps.reviews.services import describe
    from apps.reviews.views import visible_reviews

    reviews = (
        visible_reviews(membership)
        .filter(status="open")
        .exclude(author=membership.user)
        .order_by("created_at")
    )
    from apps.reviews.services import may_decide

    mine = [r for r in reviews[:100] if may_decide(membership, r)]
    return {
        "count": len(mine),
        "items": [
            {
                "public_id": str(r.public_id),
                "kind": r.kind,
                "action": r.action,
                "title": describe(r),
                "author_name": r.author.full_name,
                "created_at": r.created_at.isoformat(),
            }
            for r in mine[:10]
        ],
    }


def build(membership, cases, start: dt.date, end: dt.date, today: dt.date, member: str | None = None) -> dict:
    status_counts = dict(
        cases.order_by().values_list("status").annotate(n=Count("id")).values_list("status", "n")
    )
    outcome_counts = dict(
        cases.filter(status=Case.Status.DISPOSED)
        .values_list("outcome")
        .annotate(n=Count("id"))
        .values_list("outcome", "n")
    )
    hearings = Hearing.objects.filter(case__in=cases).select_related("case", "case__court")
    today_hearings = hearings.filter(hearing_date=today).order_by("case__title")
    # A past hearing whose outcome was never written = the diary is behind.
    overdue = hearings.filter(
        hearing_date__lt=today, what_happened="", order_outcome="", next_date__isnull=True
    )
    overdue = overdue.exclude(case__status=Case.Status.DISPOSED).order_by("-hearing_date")
    upcoming = hearings.filter(
        hearing_date__gt=today, hearing_date__lte=today + dt.timedelta(days=7)
    ).order_by("hearing_date")
    recent = (
        TimelineEvent.objects.filter(case__in=cases)
        .select_related("case", "actor")
        .exclude(kind__in=["payment_recorded", "payment_voided", "expense_recorded", "expense_voided"])
        .order_by("-created_at")[:10]
    )

    data = {
        "period": {"from": start.isoformat(), "to": end.isoformat()},
        "counts": {
            "total": sum(status_counts.values()),
            "active": status_counts.get(Case.Status.ACTIVE, 0),
            "pending": status_counts.get(Case.Status.PENDING, 0),
            "disposed": status_counts.get(Case.Status.DISPOSED, 0),
            "disposed_in_period": cases.filter(
                status=Case.Status.DISPOSED, disposal_date__gte=start, disposal_date__lte=end
            ).count(),
        },
        "outcomes": {k: outcome_counts.get(k, 0) for k in Case.Outcome.values},
        "hearings_today": [_hearing_row(h) for h in today_hearings],
        "hearings_next_7_days": [_hearing_row(h) for h in upcoming[:20]],
        "overdue_diary": {"count": overdue.count(), "items": [_hearing_row(h) for h in overdue[:10]]},
        "recent_activity": [
            {
                "kind": e.kind,
                "created_at": e.created_at.isoformat(),
                "occurred_on": e.occurred_on.isoformat(),
                "actor_name": e.actor.full_name if e.actor else "",
                "data": e.data,
                "case": {"public_id": str(e.case.public_id), "title": e.case.title},
            }
            for e in recent
        ],
        # Built in later phases; shown as "not available yet", never as zero.
        "appointments_today": None,
        "tasks_today": _tasks_today(membership, today, member),
        "pending_reviews": _pending_reviews(membership),
        "finance": None,
    }
    if has_perm(membership, "dashboard.view_finance") and has_perm(membership, "fees.view"):
        received = (
            Payment.objects.filter(ACTIVE, case__in=cases, date__gte=start, date__lte=end).aggregate(
                t=Sum("amount")
            )["t"]
            or ZERO
        )
        agreed = cases.aggregate(t=Sum("fee_agreed"))["t"] or ZERO
        all_received = Payment.objects.filter(ACTIVE, case__in=cases).aggregate(t=Sum("amount"))["t"] or ZERO
        expenses = Expense.objects.filter(ACTIVE, case__in=cases).aggregate(t=Sum("amount"))["t"] or ZERO
        data["finance"] = {
            "received_in_period": f"{received:.2f}",
            "outstanding": f"{max(agreed + expenses - all_received, Decimal('0.00')):.2f}",
            "agreed_total": f"{agreed:.2f}",
        }
    return data
