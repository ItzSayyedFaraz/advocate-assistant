from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    """In-app/email/push notifications, preferences, delivery log."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.notifications"
    verbose_name = "Notifications"
