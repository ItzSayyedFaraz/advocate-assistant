from django.apps import AppConfig


class ForumConfig(AppConfig):
    """Advocate forum: headlines, discussions, reasoned votes, pins, moderation."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.forum"
    verbose_name = "Forum"
