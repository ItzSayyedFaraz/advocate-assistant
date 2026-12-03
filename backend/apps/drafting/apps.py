from django.apps import AppConfig


class DraftingConfig(AppConfig):
    """Editor drafts, court-format presets, templates (incl. vakalatnama), downloads area."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.drafting"
    verbose_name = "Drafting"
