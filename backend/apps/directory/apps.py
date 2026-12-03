from django.apps import AppConfig


class DirectoryConfig(AppConfig):
    """Public advocate directory (feature-flagged), problem description triage."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.directory"
    verbose_name = "Directory"
