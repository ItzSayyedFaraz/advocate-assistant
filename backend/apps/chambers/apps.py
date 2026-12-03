from django.apps import AppConfig


class ChambersConfig(AppConfig):
    """Chambers, members (juniors/staff), per-member permissions."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.chambers"
    verbose_name = "Chambers"
