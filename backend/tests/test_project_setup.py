from io import StringIO

import pytest
from django.apps import apps
from django.conf import settings
from django.core.management import call_command

EXPECTED_MODULES = {
    "core",
    "privacy",
    "accounts",
    "chambers",
    "audit",
    "clients",
    "cases",
    "hearings",
    "reminders",
    "notifications",
    "tasks",
    "reviews",
    "documents",
    "drafting",
    "utilities",
    "directory",
    "appointments",
    "chat",
    "library",
    "ai_assistant",
    "forum",
    "subscriptions",
    "adminconsole",
}


def test_every_product_module_is_installed():
    installed = {c.name.removeprefix("apps.") for c in apps.get_app_configs() if c.name.startswith("apps.")}
    assert installed == EXPECTED_MODULES


def test_api_is_login_required_by_default():
    assert settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"] == [
        "rest_framework.permissions.IsAuthenticated"
    ]


def test_public_directory_feature_flag_is_off_by_default():
    assert settings.FEATURE_PUBLIC_DIRECTORY is False


def test_india_locale_settings():
    assert settings.TIME_ZONE == "Asia/Kolkata"
    assert {code for code, _ in settings.LANGUAGES} >= {"en", "mr", "hi"}


@pytest.mark.django_db
def test_no_missing_migrations():
    out = StringIO()
    call_command("makemigrations", "--check", "--dry-run", stdout=out)


@pytest.mark.django_db
def test_openapi_schema_generates(client):
    response = client.get("/api/schema/")
    assert response.status_code == 200
    assert b"/api/v1/health/" in response.content


def test_custom_user_model_is_active():
    from django.contrib.auth import get_user_model

    assert get_user_model()._meta.label == "accounts.User"
    assert get_user_model()._meta.get_field("email").unique
