from django.apps import AppConfig


class ChatConfig(AppConfig):
    """Conversation threads per appointment/matter."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.chat"
    verbose_name = "Chat"
