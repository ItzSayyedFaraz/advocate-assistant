"""Plan limits, enforced on the server.

* ``limits_for(chamber)`` - the base plan in force (Free when none is live) plus a live add-on.
* ``usage_for(chamber)`` - what the chamber uses now.
* ``check(chamber, key, adding)`` - raises ``PlanLimitReached`` if adding would pass the limit.
* ``consume(chamber, key, n)`` - check and count monthly usage in one locked step (AI questions).
* ``record(chamber, key, n)`` - count usage measured afterwards (OCR pages of a finished job).

Going over a limit never deletes or hides anything: it only stops adding more (D-129).
Limits never affect the client directory.
"""

from __future__ import annotations

from django.conf import settings
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from .models import LIMIT_KEYS, MONTHLY_KEYS, Plan, Subscription, UsageCounter

# Used only if the "free" plan row is missing (it is created by a migration).
FALLBACK_FREE = {
    "active_cases": 20,
    "juniors": 0,
    "storage_mb": 500,
    "ai_queries_month": 20,
    "ocr_pages_month": 50,
}

MESSAGES = {
    "active_cases": "Your plan allows {limit} open cases (active or pending). Mark finished cases as disposed, or upgrade the plan.",
    "juniors": "Your plan allows {limit} junior advocates. Remove one or upgrade the plan.",
    "storage_mb": "Your plan allows {limit} MB of case files. Upgrade the plan to upload more.",
    "ai_queries_month": "Your plan allows {limit} AI assistant questions a month. The count starts again on the 1st, or upgrade the plan.",
    "ocr_pages_month": "Your plan allows {limit} OCR pages a month. The count starts again on the 1st, or upgrade the plan.",
}


class PlanLimitReached(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "plan_limit"

    def __init__(self, key: str, limit: int, used: int):
        self.key, self.limit, self.used = key, limit, used
        super().__init__(MESSAGES[key].format(limit=limit), code="plan_limit")


def month(now=None) -> str:
    return timezone.localtime(now or timezone.now()).strftime("%Y-%m")


def enforced() -> bool:
    return bool(getattr(settings, "SUBSCRIPTIONS_ENFORCE_LIMITS", True))


def free_plan() -> Plan | None:
    return Plan.objects.filter(code="free").first()


def live(chamber, kind: str) -> Subscription | None:
    return (
        Subscription.objects.select_related("plan")
        .filter(chamber=chamber, kind=kind, status__in=Subscription.LIVE)
        .first()
    )


def limits_for(chamber) -> dict[str, int | None]:
    base = live(chamber, Plan.Kind.BASE)
    plan = base.plan if base else free_plan()
    result: dict[str, int | None] = {k: (plan.limits if plan else FALLBACK_FREE).get(k) for k in LIMIT_KEYS}
    addon = live(chamber, Plan.Kind.ADDON)
    if addon:
        for k, extra in (addon.plan.limits or {}).items():
            if k in result and result[k] is not None and extra:
                result[k] = int(result[k]) + int(extra)
    return result


def _storage_mb(chamber) -> int:
    from apps.documents.models import DocumentVersion

    total = DocumentVersion.objects.filter(document__chamber=chamber).aggregate(s=Sum("size"))["s"] or 0
    return int(total)


def current(chamber, key: str) -> int:
    """Usage now; storage is in bytes (the limit is in MB)."""
    if key == "active_cases":
        from apps.cases.models import Case

        return Case.objects.filter(
            chamber=chamber, status__in=[Case.Status.ACTIVE, Case.Status.PENDING]
        ).count()
    if key == "juniors":
        from apps.chambers.models import Membership, Role

        return (
            Membership.objects.filter(chamber=chamber, role=Role.JUNIOR)
            .exclude(status=Membership.Status.REMOVED)
            .count()
        )
    if key == "storage_mb":
        return _storage_mb(chamber)
    row = UsageCounter.objects.filter(chamber=chamber, metric=key, period=month()).first()
    return row.count if row else 0


def usage_for(chamber) -> dict[str, int]:
    out = {k: current(chamber, k) for k in LIMIT_KEYS}
    out["storage_mb"] = round(out["storage_mb"] / (1024 * 1024), 1)
    return out


def check(chamber, key: str, adding: int = 1) -> None:
    """Raise PlanLimitReached if adding ``adding`` (bytes for storage) would pass the limit."""
    if not enforced() or chamber is None:
        return
    limit = limits_for(chamber).get(key)
    if limit is None:
        return
    used = current(chamber, key)
    if key == "storage_mb":
        if used + adding > int(limit) * 1024 * 1024:
            raise PlanLimitReached(key, int(limit), round(used / (1024 * 1024)))
        return
    if used + adding > int(limit):
        raise PlanLimitReached(key, int(limit), used)


def remaining(chamber, key: str) -> int | None:
    """Monthly allowance left, or None when unlimited / not enforced."""
    if not enforced() or chamber is None:
        return None
    limit = limits_for(chamber).get(key)
    if limit is None:
        return None
    return max(int(limit) - current(chamber, key), 0)


@transaction.atomic
def consume(chamber, key: str, n: int = 1) -> None:
    """Check and count monthly usage under a row lock, so two requests cannot both pass."""
    assert key in MONTHLY_KEYS
    row, _ = UsageCounter.objects.get_or_create(chamber=chamber, metric=key, period=month())
    row = UsageCounter.objects.select_for_update().get(pk=row.pk)
    if enforced():
        limit = limits_for(chamber).get(key)
        if limit is not None and row.count + n > int(limit):
            raise PlanLimitReached(key, int(limit), row.count)
    UsageCounter.objects.filter(pk=row.pk).update(count=F("count") + n)


def record(chamber, key: str, n: int) -> None:
    """Count usage measured after the work was done (e.g. OCR pages of a finished job)."""
    if n <= 0 or chamber is None:
        return
    assert key in MONTHLY_KEYS
    row, _ = UsageCounter.objects.get_or_create(chamber=chamber, metric=key, period=month())
    UsageCounter.objects.filter(pk=row.pk).update(count=F("count") + n)
