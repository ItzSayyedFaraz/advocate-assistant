"""Test settings.

Uses DATABASE_URL when given (CI uses Postgres+pgvector). Without it, falls back to
SQLite so the skeleton tests can run on a laptop without Docker (see DECISIONS.md D-006).
"""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///test.sqlite3")

from .base import *  # noqa: E402,F401,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # fast tests only
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
CELERY_TASK_ALWAYS_EAGER = True
PRIVATE_MEDIA_ROOT = BASE_DIR / ".test_private_media"  # noqa: F405
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {
        "auth": "1000/min",
        "triage": "1000/min",
        "library_search": "1000/min",
        "ai_ask": "1000/min",
        "forum_write": "1000/min",
    },
}  # noqa: F405
TOOL_JOB_RUNNER = "inline"
LIBRARY_INGEST_RUNNER = "inline"
AI_RUNNER = "inline"
PAYMENTS_PROVIDER = "simulated"
PAYMENTS_SIMULATED_ALLOWED = True
SUBSCRIPTIONS_ENFORCE_LIMITS = False  # earlier phases' tests; tests/test_subscriptions.py turns it on
ADMIN_CONSOLE_REQUIRE_2FA = False
