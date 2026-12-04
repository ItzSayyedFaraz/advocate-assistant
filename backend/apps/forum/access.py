"""Who may read, post and moderate in the forum. Every forum view checks these on the server.

* Read: advocates and juniors (any verification) by default; the platform can narrow it to
  verified advocates only (ForumSettings.read_access). Moderators and platform admins always.
  Clients and chamber staff have no access.
* Post (discussions, comments, agree/disagree, poll votes, pins): verified advocates only - an
  advocate or junior whose advocate profile the platform has verified.
* Report: anyone who may read.
* Moderate: moderators and platform admins.
"""

from __future__ import annotations

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from apps.accounts.models import AccountType, VerificationStatus

from .models import ForumSettings

LAWYERS = {AccountType.ADVOCATE, AccountType.JUNIOR}
MODERATORS = {AccountType.MODERATOR, AccountType.ADMIN}


def is_verified(user) -> bool:
    profile = getattr(user, "advocate_profile", None) if user.account_type in LAWYERS else None
    return bool(profile and profile.verification_status == VerificationStatus.VERIFIED)


def is_moderator(user) -> bool:
    return bool(user and user.is_authenticated and user.account_type in MODERATORS)


def can_read(user) -> bool:
    if not (user and user.is_authenticated and user.is_active):
        return False
    if user.account_type in MODERATORS:
        return True
    if user.account_type not in LAWYERS:
        return False
    if ForumSettings.current().read_access == ForumSettings.ReadAccess.VERIFIED:
        return is_verified(user)
    return True


def can_post(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active and is_verified(user))


def require_post(user) -> None:
    if not can_post(user):
        raise PermissionDenied(
            "Only advocates verified by the platform can post in the forum.", code="forum_not_verified"
        )


def require_moderator(user) -> None:
    if not is_moderator(user):
        raise PermissionDenied("Only moderators can do this.", code="not_moderator")


class CanReadForum(BasePermission):
    message = "The forum is open to advocates only."

    def has_permission(self, request, view) -> bool:
        return can_read(request.user)


class IsModerator(BasePermission):
    message = "Only moderators can do this."

    def has_permission(self, request, view) -> bool:
        return is_moderator(request.user)
