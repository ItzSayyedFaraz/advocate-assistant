from django.apps import AppConfig


class AccountsConfig(AppConfig):
    """Users, login, email verification, 2FA, account types, advocate profiles."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"
    verbose_name = "Accounts"
