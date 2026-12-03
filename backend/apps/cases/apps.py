from django.apps import AppConfig


class CasesConfig(AppConfig):
    """Case register, tags, source tag, configurable stages, saved filters."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.cases"
    verbose_name = "Cases"
