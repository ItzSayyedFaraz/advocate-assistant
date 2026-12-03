from django.apps import AppConfig


class HearingsConfig(AppConfig):
    """Date-wise hearing diary (versioned, never silently overwritten)."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.hearings"
    verbose_name = "Hearings"
