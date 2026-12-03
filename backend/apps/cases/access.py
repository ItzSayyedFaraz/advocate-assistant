"""Who can see which case. Every case query goes through `visible_cases`.

- Owner, or a member with `cases.view_all`: all cases of the chamber.
- Other members: only cases assigned to them.
Another chamber's case is never found (404).
"""

from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied

from apps.chambers.models import Membership
from apps.chambers.permissions import has_perm

from .models import Case


def sees_all_cases(membership: Membership) -> bool:
    return has_perm(membership, "cases.view_all")


def visible_cases(membership: Membership) -> QuerySet[Case]:
    qs = Case.objects.filter(chamber=membership.chamber)
    if not sees_all_cases(membership):
        qs = qs.filter(assigned_members=membership)
    return qs


def get_visible_case(membership: Membership, public_id) -> Case:
    return get_object_or_404(
        visible_cases(membership).select_related("case_type", "stage", "court"), public_id=public_id
    )


def require(membership: Membership, code: str) -> None:
    if not has_perm(membership, code):
        raise PermissionDenied("You do not have permission to do this.", code="permission_denied")
