from django.apps import AppConfig


class ReviewsConfig(AppConfig):
    """GitHub-style versioning: main version, working copies, commits, review & merge, approval rules."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.reviews"
    verbose_name = "Reviews"
