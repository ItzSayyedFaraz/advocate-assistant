from django.apps import AppConfig


class DocumentsConfig(AppConfig):
    """Case document workspace: uploads, folders, versions, signed downloads."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.documents"
    verbose_name = "Documents"
