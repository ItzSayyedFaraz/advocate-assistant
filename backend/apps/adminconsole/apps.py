from django.apps import AppConfig


class AdminconsoleConfig(AppConfig):
    """Advocate verification, support access grants, moderation tools."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.adminconsole"
    verbose_name = "Admin console"
