from django.apps import AppConfig


class UtilitiesConfig(AppConfig):
    """Dictation adapter, transliteration, PDF tools and OCR jobs."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.utilities"
    verbose_name = "Utilities"
