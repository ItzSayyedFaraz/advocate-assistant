from django.contrib import admin

from .models import Chamber, Invite, Membership


@admin.register(Chamber)
class ChamberAdmin(admin.ModelAdmin):
    """Chamber metadata only. Admins have no access to case files (PROMPT.md B9)."""

    list_display = ("name", "owner", "city", "created_at")
    search_fields = ("name", "owner__email")


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "chamber", "role", "status")
    list_filter = ("role", "status")


@admin.register(Invite)
class InviteAdmin(admin.ModelAdmin):
    list_display = ("email", "chamber", "role", "status", "expires_at")
    list_filter = ("status",)
    exclude = ("token_hash",)
