"""Dependency checks for the health endpoint. Returns only ok/error — never connection details."""

from django.conf import settings
from django.db import connection


def check_database() -> str:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return "ok"
    except Exception:
        return "error"


def check_pgvector() -> str:
    if connection.vendor != "postgresql":
        return "not_applicable"
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
            return "ok" if cursor.fetchone() else "missing"
    except Exception:
        return "error"


def check_redis() -> str:
    try:
        import redis

        client = redis.Redis.from_url(settings.CELERY_BROKER_URL, socket_connect_timeout=1, socket_timeout=1)
        client.ping()
        return "ok"
    except Exception:
        return "error"
