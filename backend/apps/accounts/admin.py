from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import AdvocateProfile, User, VerificationRequest
from .verification import decide_verification


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ("email",)
    list_display = ("email", "full_name", "account_type", "email_verified_at", "is_active", "totp_enabled")
    list_filter = ("account_type", "is_active", "totp_enabled")
    search_fields = ("email", "full_name")
    readonly_fields = ("public_id", "last_login", "date_joined", "totp_enabled", "session_epoch")
    fieldsets = (
        (None, {"fields": ("public_id", "email", "password")}),
        ("Profile", {"fields": ("full_name", "account_type", "preferred_language", "email_verified_at")}),
        ("Security", {"fields": ("is_active", "totp_enabled", "session_epoch", "last_login", "date_joined")}),
        ("Django admin access", {"fields": ("is_staff", "is_superuser", "groups", "user_permissions")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "full_name", "account_type", "password1", "password2"),
            },
        ),
    )


@admin.register(AdvocateProfile)
class AdvocateProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "enrolment_number", "enrolment_date", "state_bar_council", "verification_status")
    list_filter = ("verification_status",)
    search_fields = ("user__email", "user__full_name", "enrolment_number")
    readonly_fields = ("verification_status", "verified_at")


@admin.register(VerificationRequest)
class VerificationRequestAdmin(admin.ModelAdmin):
    """Interim verification tool until the admin console (Phase 10)."""

    list_display = ("profile", "enrolment_number", "enrolment_date", "status", "created_at", "reviewed_by")
    list_filter = ("status",)
    readonly_fields = [f.name for f in VerificationRequest._meta.fields]
    actions = ["mark_verified", "mark_rejected"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Mark selected as verified")
    def mark_verified(self, request, queryset):
        for vr in queryset.filter(status=VerificationRequest.Status.PENDING):
            decide_verification(vr, approve=True, reviewer=request.user, reason="", request=request)
        self.message_user(request, "Selected pending requests were verified.", messages.SUCCESS)

    @admin.action(description="Reject selected (reason: documents could not be verified)")
    def mark_rejected(self, request, queryset):
        for vr in queryset.filter(status=VerificationRequest.Status.PENDING):
            decide_verification(
                vr,
                approve=False,
                reviewer=request.user,
                reason="Documents could not be verified.",
                request=request,
            )
        self.message_user(request, "Selected pending requests were rejected.", messages.WARNING)
