from django.apps import AppConfig


class ClientsConfig(AppConfig):
    """Chamber clients and the fees ledger (records only, no money flows)."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.clients"
    verbose_name = "Clients"
