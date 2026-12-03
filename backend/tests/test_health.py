import json

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.core import health


@pytest.fixture
def client() -> APIClient:
    return APIClient()


@pytest.mark.django_db
def test_health_ok_when_all_dependencies_up(client, monkeypatch):
    monkeypatch.setattr(health, "check_redis", lambda: "ok")
    response = client.get(reverse("health"))
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["checks"]["database"] == "ok"
    assert body["checks"]["redis"] == "ok"
    assert body["version"]


@pytest.mark.django_db
def test_health_degraded_when_redis_down(client, monkeypatch):
    monkeypatch.setattr(health, "check_redis", lambda: "error")
    response = client.get(reverse("health"))
    assert response.status_code == 503
    assert response.json()["status"] == "degraded"


@pytest.mark.django_db
def test_health_reveals_no_connection_details(client, monkeypatch, settings):
    monkeypatch.setattr(health, "check_redis", lambda: "error")
    text = json.dumps(client.get(reverse("health")).json())
    assert settings.CELERY_BROKER_URL not in text
    assert settings.SECRET_KEY not in text
