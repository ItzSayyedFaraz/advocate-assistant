from django.apps import AppConfig


class SubscriptionsConfig(AppConfig):
    """Plans, limits, usage counters, Razorpay test-mode subscriptions, invoices."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.subscriptions"
    verbose_name = "Subscriptions"
