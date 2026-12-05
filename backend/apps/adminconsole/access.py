"""Who may use the admin console: platform admins only (account type "admin" and staff flag),
with two-factor authentication turned on unless ADMIN_CONSOLE_REQUIRE_2FA is off (local demo)."""

from django.conf import settings
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from apps.accounts.models import AccountType


def is_platform_admin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and user.is_staff
        and user.account_type == AccountType.ADMIN
    )


class IsPlatformAdmin(BasePermission):
    message = "Only platform admins can open the admin console."

    def has_permission(self, request, view) -> bool:
        if not is_platform_admin(request.user):
            return False
        if settings.ADMIN_CONSOLE_REQUIRE_2FA and not request.user.totp_enabled:
            raise PermissionDenied(
                "Turn on two-factor authentication (Account page) before using the admin console.",
                code="admin_2fa_required",
            )
        return True
