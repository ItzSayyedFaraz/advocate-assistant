from django.apps import AppConfig


class LibraryConfig(AppConfig):
    """Research library: judgments, bare acts, code mappings, bookmarks, digests."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.library"
    verbose_name = "Library"
