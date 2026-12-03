from django.apps import AppConfig


class RemindersConfig(AppConfig):
    """Reminder schedules and click-to-send client reminder log."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.reminders"
    verbose_name = "Reminders"
