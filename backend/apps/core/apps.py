from django.apps import AppConfig


class CoreConfig(AppConfig):
    """Shared building blocks: health check, base models, adapter interfaces."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    verbose_name = "Core"
