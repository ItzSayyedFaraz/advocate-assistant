"""Chamber permission catalogue and server-side checks.

The owner always has every permission. Juniors and staff have only the flags set on
their membership (defaults below). Unknown keys are rejected on write.
Later phases enforce these flags in their own views (e.g. Phase 2 cases).
"""

from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import BasePermission

from .models import Membership, Role

# code -> (English label, Marathi label). Labels are also in the frontend translations.
CATALOG: dict[str, str] = {
    "cases.view_all": "See all chamber cases (not only assigned ones)",
    "cases.create": "Create cases",
    "cases.edit": "Edit case details",
    "hearings.record": "Record hearing outcomes and next dates",
    "clients.view": "See clients",
    "clients.edit": "Add and edit clients",
    "fees.view": "See fees ledger",
    "fees.record": "Record payments and expenses",
    "documents.upload": "Upload documents",
    "tasks.assign": "Assign tasks to others",
    "reviews.approve": "Review and approve others' work (never their own)",
    "messages.send_client": "Send messages to clients",
    "calendar.view_all": "See the whole chamber calendar",
    "dashboard.view_finance": "See fee figures on the dashboard",
    "ai.use": "Use the AI legal assistant",
}

DEFAULTS: dict[str, dict[str, bool]] = {
    Role.JUNIOR: {
        "cases.view_all": False,
        "cases.create": True,
        "cases.edit": True,
        "hearings.record": True,
        "clients.view": True,
        "clients.edit": False,
        "fees.view": False,
        "fees.record": False,
        "documents.upload": True,
        "tasks.assign": False,
        "reviews.approve": False,
        "messages.send_client": False,
        "calendar.view_all": True,
        "dashboard.view_finance": False,
        "ai.use": True,
    },
    Role.STAFF: {
        "cases.view_all": True,
        "cases.create": False,
        "cases.edit": False,
        "hearings.record": False,
        "clients.view": True,
        "clients.edit": True,
        "fees.view": True,
        "fees.record": True,
        "documents.upload": True,
        "tasks.assign": False,
        "reviews.approve": False,
        "messages.send_client": False,
        "calendar.view_all": True,
        "dashboard.view_finance": True,
        "ai.use": False,
    },
}


def normalise(role: str, flags: dict | None) -> dict[str, bool]:
    """Fill defaults for the role, keep only known codes, coerce to bool."""
    result = dict(DEFAULTS.get(role, {}))
    for code, value in (flags or {}).items():
        if code in CATALOG:
            result[code] = bool(value)
    return result


def unknown_codes(flags: dict) -> list[str]:
    return [code for code in flags if code not in CATALOG]


def current_membership(user) -> Membership | None:
    """The user's current (active or suspended) membership, or None."""
    if not user or not user.is_authenticated:
        return None
    return (
        Membership.objects.select_related("chamber")
        .filter(user=user)
        .exclude(status=Membership.Status.REMOVED)
        .first()
    )


def active_membership_or_404(user) -> Membership:
    m = current_membership(user)
    if m is None:
        raise NotFound("You are not a member of any chamber.", code="no_chamber")
    if m.status != Membership.Status.ACTIVE:
        raise PermissionDenied("Your access to this chamber is suspended.", code="membership_suspended")
    if m.chamber.closing_due_at is not None:  # the owner asked to delete their account (D-136)
        raise PermissionDenied("This chamber is closing; its records will be erased.", code="chamber_closing")
    return m


def has_perm(membership: Membership | None, code: str) -> bool:
    if membership is None or membership.status != Membership.Status.ACTIVE:
        return False
    if membership.chamber.closing_due_at is not None:
        return False
    if membership.is_owner:
        return True
    return bool(normalise(membership.role, membership.permissions).get(code, False))


class IsActiveChamberMember(BasePermission):
    def has_permission(self, request, view) -> bool:
        request.membership = active_membership_or_404(request.user)
        return True


class IsChamberOwner(BasePermission):
    message = "Only the senior advocate (chamber owner) can do this."

    def has_permission(self, request, view) -> bool:
        membership = active_membership_or_404(request.user)
        request.membership = membership
        return membership.is_owner
