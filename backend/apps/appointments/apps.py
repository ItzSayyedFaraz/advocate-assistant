from django.apps import AppConfig


class AppointmentsConfig(AppConfig):
    """Advocate availability, appointment requests, slot holds."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.appointments"
    verbose_name = "Appointments"
